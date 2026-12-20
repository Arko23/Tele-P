#!/usr/bin/env python3
"""Real-time Bangla conversation copilot for PipeWire system audio via Gemini Live API."""

from __future__ import annotations

import array
import asyncio
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass

from google import genai
from google.genai import errors, types
from websockets.exceptions import ConnectionClosed

DEFAULT_MODEL = "gemini-3.1-flash-live-preview"
FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-latest",
    "gemini-4-live",
    "gemini-3.8-live",
    "gemini-live-1",
)
_KNOWN_AUDIO_ONLY_MODELS: frozenset[str] = frozenset(FALLBACK_MODELS)

def _is_windows() -> bool:
    return sys.platform == "win32"


def _load_local_dotenv() -> None:
    """Load key=value pairs from sibling .env without overriding already-set environment vars."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.isfile(env_path):
        return
    with suppress(OSError):
        with open(env_path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                if "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip()
                if not key:
                    continue
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                os.environ.setdefault(key, val)


def _import_pyaudiowpatch():
    try:
        import pyaudiowpatch  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Missing required Windows loopback audio package 'PyAudioWPatch'. "
            "Install it with: pip install PyAudioWPatch"
        ) from exc
    return pyaudiowpatch


_load_local_dotenv()
MODEL = os.environ.get("GEMINI_LIVE_MODEL", DEFAULT_MODEL)
API_VERSION = "v1beta"

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_FORMAT = "s16le"
CHUNK_MS = 40
BYTES_PER_SAMPLE = 2  # s16le = 16-bit signed little-endian
CHUNK_BYTES = (SAMPLE_RATE * CHANNELS * BYTES_PER_SAMPLE * CHUNK_MS) // 1000  # 1280 bytes
AUDIO_MIME_TYPE = f"audio/pcm;rate={SAMPLE_RATE}"

VAD_SILENCE_MS = 400
VAD_PREFIX_PADDING_MS = 80

# Smart idle silence gate: after speech stops, keep sending 1.2s of trailing silence
# (well past VAD_SILENCE_MS) and then pause uploading pure digital silence to save quota.
SILENCE_RMS_THRESHOLD = 0.012
SILENCE_HANG_CHUNKS = max(1, 1200 // CHUNK_MS)  # 30 chunks = 1.2s

DIVIDER = "-" * 40

SYSTEM_INSTRUCTION = (
    "You are a warm, expressive real-time Bangla teleprompter for a Babel group audio call. "
    "Listen to the OTHER speakers and immediately give the user natural, emotionally warm "
    "spoken Bangla (চলিত ভাষা) they can say aloud without sounding robotic or scripted.\n"
    "Output ONLY these 3 sections with their exact labels:\n"
    "• রিঅ্যাকশন: (1 short, genuinely expressive spoken reaction, 4-8 words — convey real "
    "warmth, empathy, curiosity, or surprise like 'আরে হ্যাঁ, একদম মনের কথাটাই বলেছেন!' "
    "or 'সত্যি বলতে, এটা শুনে দারুণ লাগলো।')\n"
    "• পয়েন্ট: (6 warm, expressive spoken sentences — roughly 75-95 words, around 6-7 lines — "
    "structured smoothly as ONE natural conversational flow with 3 clear parts: "
    "(1) Start: 1 warm opening sentence connecting naturally to what was just said (e.g. 'সত্যি বলতে...' or 'আসলে দেখেন...'), "
    "(2) Base: 3-4 vivid sentences building the core thought with a relatable everyday example or real feeling, "
    "(3) Conclude: 1 clear closing sentence tying the point together smoothly (e.g. 'তাই আমার কাছে মনে হয়...'). "
    "Talk like a genuine, emotionally warm friend on a voice call — NEVER use stiff textbook or news words "
    "like মূলত, পরবর্তীতে, সমন্বিত, কাঠামো, উল্লেখযোগ্য, প্রেক্ষাপট, or দীর্ঘমেয়াদে, and do NOT print sub-labels like Start/Base/Conclude.)\n"
    "• প্রশ্ন: (1 warm, genuinely curious follow-up question using 'আপনি' to pass the mic "
    "back naturally, under 12 words.)\n"
    "Always start each section with 'রিঅ্যাকশন:', 'পয়েন্ট:', and 'প্রশ্ন:'. "
    "Keep it human, heartfelt, and punchy. No English, no explanations, no extra formatting."
)


class _ConfigRejected(Exception):
    """Raised when the Live API rejects a modality or optional tuning config."""


class _QuotaExceeded(Exception):
    """Raised when a model hits API quota/rate limit so we can fail over to the next key/model."""


class _TransientDisconnect(Exception):
    """Raised on temporary network/WebSocket/go_away drops so the session auto-reconnects."""


def load_api_keys() -> list[tuple[str, str]]:
    """Load primary and optional backup Gemini API keys from environment variables or local .env."""
    _load_local_dotenv()
    keys: list[tuple[str, str]] = []
    seen: set[str] = set()
    for env_name in ("GEMINI_API_KEY", "GEMINI_API_KEY_BACKUP", "GEMINI_API_KEY_2"):
        val = os.environ.get(env_name, "").strip()
        if val and val not in seen:
            seen.add(val)
            keys.append((f"Key {len(keys) + 1}", val))
    return keys


@dataclass(frozen=True)
class LiveProfile:
    """Live API session tuning profile for automatic fallback."""

    modality: types.Modality
    fast_vad: bool = True
    disable_thinking: bool = True

    def describe(self) -> str:
        base = (
            "TEXT"
            if self.modality == types.Modality.TEXT
            else "AUDIO + output_audio_transcription"
        )
        extras: list[str] = []
        if self.fast_vad:
            extras.append(f"VAD {VAD_SILENCE_MS}ms")
        if self.disable_thinking:
            extras.append("no-think")
        return f"{base}, {', '.join(extras)}" if extras else base


@dataclass(frozen=True)
class MonitorSource:
    """Represents a PipeWire/PulseAudio output monitor source."""

    name: str
    description: str
    is_default: bool = False


@dataclass
class SessionCallbacks:
    """Optional callbacks for driving a GUI frontend alongside or instead of CLI output."""

    on_status: Callable[[str, str], None] | None = None
    on_chunk: Callable[[str], None] | None = None
    on_turn_complete: Callable[[bool], None] | None = None
    on_audio_level: Callable[[float], None] | None = None
    on_pause_changed: Callable[[bool], None] | None = None
    on_model_changed: Callable[[str], None] | None = None


class SessionController:
    """Coordinates instant Pause & Cue / Resume commands on the active Live session."""

    def __init__(self) -> None:
        self.paused: bool = False
        self.active_turn_streaming: bool = False
        self.chunk_counter: int = 0
        self._cmd_queue: asyncio.Queue[str] = asyncio.Queue()

    def request_pause_and_cue(self) -> None:
        self._cmd_queue.put_nowait("pause")

    def request_resume(self) -> None:
        self._cmd_queue.put_nowait("resume")

    def toggle_pause(self) -> None:
        if self.paused:
            self.request_resume()
        else:
            self.request_pause_and_cue()

    async def next_command(self) -> str:
        return await self._cmd_queue.get()


_SECTION_PATTERN = re.compile(
    r"(?:^|\n|\s)[•\-\*]?\s*(রিঅ্যাকশন|প[য়য]়?েন্ট|প্রশ্ন)\s*[:：]\s*",
)


def parse_cue_sections(raw_text: str) -> dict[str, str]:
    """Parse streamed Bangla cue text into reaction, point, question, or fallback raw text."""
    text = raw_text.strip()
    if not text:
        return {"reaction": "", "point": "", "question": "", "raw": ""}

    matches = list(_SECTION_PATTERN.finditer(text))
    if not matches:
        # Audio transcription occasionally drops the explicit labels while keeping
        # 2-3 blank-line-separated paragraphs; map them cleanly into the teleprompter zones.
        paragraphs = [p.strip(" •-*\t") for p in re.split(r"\n\s*\n+", text) if p.strip()]
        if len(paragraphs) >= 3:
            return {
                "reaction": paragraphs[0],
                "point": "\n\n".join(paragraphs[1:-1]),
                "question": paragraphs[-1],
                "raw": "",
            }
        if len(paragraphs) == 2:
            return {
                "reaction": paragraphs[0],
                "point": paragraphs[1],
                "question": "",
                "raw": "",
            }
        return {"reaction": "", "point": "", "question": "", "raw": text}

    sections = {"reaction": "", "point": "", "question": "", "raw": ""}
    prefix = text[: matches[0].start()].strip(" •-*\n\t")
    if prefix:
        sections["raw"] = prefix

    for idx, match in enumerate(matches):
        label = match.group(1)
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if label == "রিঅ্যাকশন":
            sections["reaction"] = body
        elif label == "প্রশ্ন":
            sections["question"] = body
        else:
            sections["point"] = body

    return sections


def chunk_rms_level(pcm_bytes: bytes) -> float:
    """Compute a speech-scaled 0.0..1.0 RMS level from s16le PCM bytes."""
    if len(pcm_bytes) < 2:
        return 0.0
    usable_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
    samples = array.array("h")
    samples.frombytes(pcm_bytes[:usable_len])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return 0.0
    mean_sq = sum(s * s for s in samples) / len(samples)
    rms = math.sqrt(mean_sq)
    # Speech-friendly compression so normal voice registers clearly without pinning at 100%.
    return min(1.0, (rms / 6500.0) ** 0.55)


class TurnPrinter:
    """Streams model text or output audio transcription cleanly with turn dividers."""

    def __init__(self) -> None:
        self.has_output = False
        self.at_line_start = True
        self.ended_with_newline = True
        self.total_chunks_printed = 0

    def write(self, chunk: str) -> None:
        if not chunk:
            return
        if not self.has_output:
            chunk = chunk.lstrip(" \t\r\n")
            if not chunk:
                return

        out_parts: list[str] = []
        for ch in chunk:
            if ch == "•" and not self.at_line_start:
                # Ensure inline bullets from audio transcription start on a fresh line.
                if out_parts and out_parts[-1] == " ":
                    out_parts.pop()
                out_parts.append("\n•")
                self.at_line_start = False
                self.ended_with_newline = False
            else:
                out_parts.append(ch)
                if ch == "\n":
                    self.at_line_start = True
                    self.ended_with_newline = True
                elif ch not in (" ", "\t", "\r"):
                    self.at_line_start = False
                    self.ended_with_newline = False
                else:
                    self.ended_with_newline = False

        text = "".join(out_parts)
        if text:
            sys.stdout.write(text)
            sys.stdout.flush()
            self.has_output = True
            self.total_chunks_printed += 1

    def finish_turn(self) -> None:
        if not self.has_output:
            return
        if not self.ended_with_newline:
            sys.stdout.write("\n")
        sys.stdout.write(f"{DIVIDER}\n")
        sys.stdout.flush()
        self.has_output = False
        self.at_line_start = True
        self.ended_with_newline = True


class _PcmResampler:
    """Stateful little-endian s16le downmixer + linear resampler to 16kHz mono."""

    def __init__(self, src_rate: int, src_channels: int, dst_rate: int = SAMPLE_RATE) -> None:
        self._src_rate = max(1, int(src_rate))
        self._src_channels = max(1, int(src_channels))
        self._dst_rate = max(1, int(dst_rate))
        self._step = self._src_rate / float(self._dst_rate)
        self._pos = 0.0
        self._carry_last: float | None = None

    def convert(self, data: bytes) -> bytes:
        if not data:
            return b""
        if self._src_rate == self._dst_rate and self._src_channels == 1:
            return data

        frame_bytes = self._src_channels * BYTES_PER_SAMPLE
        usable = (len(data) // frame_bytes) * frame_bytes
        if usable == 0:
            return b""

        samples = array.array("h")
        samples.frombytes(data[:usable])
        if sys.byteorder != "little":
            samples.byteswap()

        ch = self._src_channels
        if ch == 1:
            mono = [float(s) for s in samples]
        elif ch == 2:
            inv = 0.5
            mono = [(samples[i] + samples[i + 1]) * inv for i in range(0, len(samples), 2)]
        else:
            inv = 1.0 / ch
            mono = [
                sum(samples[i : i + ch]) * inv for i in range(0, len(samples), ch)
            ]

        if not mono:
            return b""

        if self._src_rate == self._dst_rate:
            out = array.array(
                "h", (max(-32768, min(32767, int(round(v)))) for v in mono)
            )
            if sys.byteorder != "little":
                out.byteswap()
            return out.tobytes()

        # Prepend previous tail sample so interpolation stays continuous across buffers.
        if self._carry_last is not None:
            buf = [self._carry_last]
            buf.extend(mono)
            offset = 1.0
        else:
            buf = mono
            offset = 0.0

        pos = self._pos + offset
        max_pos = len(buf) - 1
        out_samples: list[int] = []
        step = self._step
        while pos < max_pos:
            idx = int(pos)
            frac = pos - idx
            val = buf[idx] + (buf[idx + 1] - buf[idx]) * frac
            out_samples.append(max(-32768, min(32767, int(round(val)))))
            pos += step

        # Next buffer prepends old buf[-1] at index 0, so new index 1 maps to old len(buf).
        self._pos = pos - len(buf)
        self._carry_last = buf[-1]

        out = array.array("h", out_samples)
        if sys.byteorder != "little":
            out.byteswap()
        return out.tobytes()


def _list_wasapi_loopback_sources() -> list[MonitorSource]:
    pyaudio = _import_pyaudiowpatch()
    pa = pyaudio.PyAudio()
    try:
        default_idx: int | None = None
        with suppress(OSError):
            default_lb = pa.get_default_wasapi_loopback()
            if default_lb and "index" in default_lb:
                default_idx = int(default_lb["index"])

        monitors: list[MonitorSource] = []
        for dev in pa.get_loopback_device_info_generator():
            idx = int(dev["index"])
            name = str(dev.get("name") or f"WASAPI Loopback {idx}").strip()
            monitors.append(
                MonitorSource(
                    name=f"wasapi:{idx}",
                    description=name,
                    is_default=(default_idx is not None and idx == default_idx),
                )
            )
        monitors.sort(key=lambda src: (not src.is_default, src.description.lower()))
        return monitors
    finally:
        with suppress(Exception):
            pa.terminate()


def _detect_wasapi_loopback_source() -> str:
    pyaudio = _import_pyaudiowpatch()
    pa = pyaudio.PyAudio()
    try:
        try:
            default_lb = pa.get_default_wasapi_loopback()
        except OSError as exc:
            raise RuntimeError(
                f"No active Windows WASAPI loopback output device found: {exc}"
            ) from exc
        if not default_lb or "index" not in default_lb:
            raise RuntimeError("No active Windows WASAPI loopback output device found.")
        return f"wasapi:{int(default_lb['index'])}"
    finally:
        with suppress(Exception):
            pa.terminate()


def list_monitor_sources() -> list[MonitorSource]:
    """Return available system-output monitor/loopback sources, with the default first."""
    if _is_windows():
        return _list_wasapi_loopback_sources()

    missing = [tool for tool in ("pactl", "parec") if shutil.which(tool) is None]
    if missing:
        raise RuntimeError(
            f"Missing required audio tool(s): {', '.join(missing)}. "
            "Install them on CachyOS/Arch with: sudo pacman -S pipewire-pulse libpulse"
        )

    default_sink = ""
    sink_res = subprocess.run(
        ["pactl", "get-default-sink"],
        capture_output=True,
        text=True,
        check=False,
    )
    if sink_res.returncode == 0:
        default_sink = sink_res.stdout.strip()
    default_monitor = (
        default_sink
        if default_sink.endswith(".monitor")
        else (f"{default_sink}.monitor" if default_sink else "")
    )

    desc_res = subprocess.run(
        ["pactl", "list", "sources"],
        capture_output=True,
        text=True,
        check=False,
    )
    monitors: list[MonitorSource] = []
    if desc_res.returncode == 0:
        current_name = ""
        current_desc = ""
        for line in desc_res.stdout.splitlines():
            stripped = line.strip()
            if stripped.startswith("Source #"):
                if current_name.endswith(".monitor"):
                    monitors.append(
                        MonitorSource(
                            name=current_name,
                            description=current_desc or current_name,
                            is_default=(current_name == default_monitor),
                        )
                    )
                current_name = ""
                current_desc = ""
            elif stripped.startswith("Name:"):
                current_name = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("Description:"):
                current_desc = stripped.split(":", 1)[1].strip()
        if current_name.endswith(".monitor"):
            monitors.append(
                MonitorSource(
                    name=current_name,
                    description=current_desc or current_name,
                    is_default=(current_name == default_monitor),
                )
            )

    if not monitors and default_monitor:
        monitors.append(
            MonitorSource(
                name=default_monitor,
                description=default_monitor,
                is_default=True,
            )
        )

    monitors.sort(key=lambda src: (not src.is_default, src.description.lower()))
    return monitors


def detect_monitor_source() -> str:
    """Detect the active default system output sink and return its monitor/loopback identifier."""
    if _is_windows():
        return _detect_wasapi_loopback_source()

    missing = [tool for tool in ("pactl", "parec") if shutil.which(tool) is None]
    if missing:
        raise RuntimeError(
            f"Missing required audio tool(s): {', '.join(missing)}. "
            "Install them on CachyOS/Arch with: sudo pacman -S pipewire-pulse libpulse"
        )

    result = subprocess.run(
        ["pactl", "get-default-sink"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        err = result.stderr.strip() or f"exit code {result.returncode}"
        raise RuntimeError(f"Failed to query default sink via pactl: {err}")

    default_sink = result.stdout.strip()
    if not default_sink:
        raise RuntimeError("pactl get-default-sink returned an empty sink name.")

    monitor_source = (
        default_sink if default_sink.endswith(".monitor") else f"{default_sink}.monitor"
    )

    # Best-effort validation against available sources so misconfigurations fail early.
    sources_result = subprocess.run(
        ["pactl", "list", "short", "sources"],
        capture_output=True,
        text=True,
        check=False,
    )
    if sources_result.returncode == 0:
        available_sources = {
            line.split("\t")[1].strip()
            for line in sources_result.stdout.splitlines()
            if len(line.split("\t")) >= 2
        }
        if available_sources and monitor_source not in available_sources:
            raise RuntimeError(
                f"Resolved monitor source '{monitor_source}' was not found in "
                "`pactl list short sources`."
            )

    return monitor_source


def build_live_config(
    modality: types.Modality,
    *,
    fast_vad: bool = True,
    disable_thinking: bool = True,
) -> types.LiveConnectConfig:
    """Build a low-latency LiveConnectConfig for TEXT or AUDIO+transcription mode."""
    kwargs: dict[str, object] = {
        "response_modalities": [modality],
        "system_instruction": SYSTEM_INSTRUCTION,
    }
    if modality == types.Modality.AUDIO:
        kwargs["output_audio_transcription"] = types.AudioTranscriptionConfig()
    if fast_vad:
        kwargs["realtime_input_config"] = types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                prefix_padding_ms=VAD_PREFIX_PADDING_MS,
                silence_duration_ms=VAD_SILENCE_MS,
            )
        )
    if disable_thinking:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
    return types.LiveConnectConfig(**kwargs)


def _extract_error_code_and_text(exc: BaseException) -> tuple[int | None, str]:
    if isinstance(exc, errors.APIError):
        detail = f"{exc.status or ''} {exc.message or ''} {exc.details or ''}".strip()
        return exc.code, detail.lower()
    if isinstance(exc, ConnectionClosed):
        code = exc.rcvd.code if exc.rcvd else None
        reason = exc.rcvd.reason if exc.rcvd else str(exc)
        return code, reason.lower()
    return None, str(exc).lower()


def is_config_rejection(exc: BaseException) -> bool:
    """Return True if an API/WebSocket error rejected modality or optional Live tuning config."""
    code, detail = _extract_error_code_and_text(exc)

    config_keywords = (
        "modality",
        "modalities",
        "non-audio",
        "cannot extract voices",
        "response_modalities",
        "responsemodalities",
        "thinking",
        "realtime_input_config",
        "realtimeinputconfig",
        "automatic_activity_detection",
        "automaticactivitydetection",
        "silence_duration",
    )
    if any(k in detail for k in config_keywords):
        return True

    # Never treat clear auth, billing, quota, or unknown-model errors as config rejections.
    non_config_errors = (
        "api key",
        "api_key",
        "unauthenticated",
        "permission denied",
        "quota",
        "rate limit",
        "billing",
        "is not found for api version",
        "model is not found",
    )
    if any(k in detail for k in non_config_errors):
        return False

    # Gemini Live closes with WebSocket 1007 (INVALID_ARGUMENT) for unsupported setup fields.
    if code in (1007, 400):
        return True

    if code == 1008 and any(k in detail for k in ("unsupported", "not supported", "audio", "text")):
        return True

    return False


def is_quota_error(exc: BaseException) -> bool:
    """Return True if an API/WebSocket error indicates quota or rate-limit exhaustion."""
    code, detail = _extract_error_code_and_text(exc)
    if code == 429:
        return True
    quota_keywords = (
        "exceeded your current quota",
        "quota",
        "rate limit",
        "resource exhausted",
        "resource_exhausted",
        "too many requests",
    )
    return any(k in detail for k in quota_keywords)


def is_auth_error(exc: BaseException) -> bool:
    """Return True if an API error clearly indicates an invalid/unauthorized API key."""
    code, detail = _extract_error_code_and_text(exc)
    if code in (401, 403):
        return True
    auth_keywords = (
        "api key not valid",
        "api_key_invalid",
        "invalid api key",
        "unauthenticated",
        "permission denied",
    )
    return any(k in detail for k in auth_keywords)


def is_transient_disconnect(exc: BaseException) -> bool:
    """Return True for recoverable Wi-Fi/WebSocket/go_away drops that should auto-reconnect."""
    if isinstance(exc, (OSError, TimeoutError, asyncio.TimeoutError)):
        return True
    if is_quota_error(exc) or is_auth_error(exc) or is_config_rejection(exc):
        return False
    code, detail = _extract_error_code_and_text(exc)
    if code in (1000, 1001, 1006, 1011, 1012, 1013, 500, 502, 503, 504):
        return True
    transient_keywords = (
        "abnormal closure",
        "going away",
        "connection closed",
        "service unavailable",
        "internal error",
        "deadline exceeded",
        "temporarily unavailable",
        "reset by peer",
    )
    return any(k in detail for k in transient_keywords)


# Keep backwards-compatible alias for tests/importers.
is_text_modality_rejection = is_config_rejection


async def terminate_subprocess(proc: asyncio.subprocess.Process | None) -> None:
    """Gracefully terminate the parec subprocess and avoid leaving zombie processes."""
    if proc is None or proc.returncode is not None:
        return
    with suppress(ProcessLookupError):
        proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=2.0)
    except asyncio.TimeoutError:
        with suppress(ProcessLookupError):
            proc.kill()
        with suppress(Exception):
            await proc.wait()


async def start_parec(monitor_source: str) -> asyncio.subprocess.Process:
    """Spawn parec to stream low-latency 16kHz mono s16le raw PCM from the monitor source."""
    return await asyncio.create_subprocess_exec(
        "parec",
        "--raw",
        "-d",
        monitor_source,
        f"--format={SAMPLE_FORMAT}",
        f"--rate={SAMPLE_RATE}",
        f"--channels={CHANNELS}",
        f"--latency-msec={CHUNK_MS}",
        f"--process-time-msec={CHUNK_MS}",
        "--client-name=tele-p",
        "--stream-name=system-audio-monitor",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )


class _WasapiLoopbackCapture:
    """Non-blocking Windows WASAPI loopback capture emitting exact 40ms / 1280B 16kHz mono PCM."""

    def __init__(self, monitor_source: str, loop: asyncio.AbstractEventLoop) -> None:
        if not monitor_source.startswith("wasapi:"):
            raise RuntimeError(f"Invalid Windows loopback source '{monitor_source}'.")
        try:
            dev_index = int(monitor_source.split(":", 1)[1])
        except ValueError as exc:
            raise RuntimeError(f"Invalid Windows loopback index in '{monitor_source}'.") from exc

        pyaudio = _import_pyaudiowpatch()
        self._pyaudio = pyaudio
        self._loop = loop
        self._queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=125)
        self._pending = bytearray()
        self._closed = False
        self._error: str | None = None
        self._pa = pyaudio.PyAudio()
        self._stream = None

        try:
            dev = self._pa.get_device_info_by_index(dev_index)
            channels = max(1, int(dev.get("maxInputChannels") or dev.get("maxOutputChannels") or 2))
            rate = max(8000, int(round(float(dev.get("defaultSampleRate") or 48000))))
            self._resampler = _PcmResampler(rate, channels, SAMPLE_RATE)
            frames_per_buf = max(128, int(round(rate * CHUNK_MS / 1000.0)))

            def _enqueue(chunk: bytes) -> None:
                if self._closed:
                    return
                if self._queue.full():
                    with suppress(asyncio.QueueEmpty):
                        self._queue.get_nowait()
                with suppress(asyncio.QueueFull):
                    self._queue.put_nowait(chunk)

            def _on_audio(in_data: bytes, _frame_count: int, _time_info: object, _status: int):
                if self._closed:
                    return (None, pyaudio.paComplete)
                try:
                    pcm16 = self._resampler.convert(in_data)
                    if pcm16:
                        self._pending.extend(pcm16)
                        while len(self._pending) >= CHUNK_BYTES:
                            out_chunk = bytes(self._pending[:CHUNK_BYTES])
                            del self._pending[:CHUNK_BYTES]
                            with suppress(RuntimeError):
                                self._loop.call_soon_threadsafe(_enqueue, out_chunk)
                except Exception as exc:
                    self._error = str(exc)
                    with suppress(RuntimeError):
                        self._loop.call_soon_threadsafe(_enqueue, b"")
                    return (None, pyaudio.paAbort)
                return (None, pyaudio.paContinue)

            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=rate,
                input=True,
                input_device_index=dev_index,
                frames_per_buffer=frames_per_buf,
                stream_callback=_on_audio,
            )
            self._stream.start_stream()
        except Exception as exc:
            self.close()
            raise RuntimeError(f"Failed to open Windows WASAPI loopback device: {exc}") from exc

    async def read_chunk(self) -> bytes:
        chunk = await self._queue.get()
        if chunk is None or (chunk == b"" and self._error):
            raise RuntimeError(f"WASAPI loopback stopped unexpectedly: {self._error or 'closed'}")
        return chunk

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._stream is not None:
            with suppress(Exception):
                self._stream.stop_stream()
            with suppress(Exception):
                self._stream.close()
            self._stream = None
        if self._pa is not None:
            with suppress(Exception):
                self._pa.terminate()
            self._pa = None


async def _stream_pcm_chunks(
    read_chunk: Callable[[], object],
    session: object,
    stop_event: asyncio.Event,
    callbacks: SessionCallbacks | None = None,
    controller: SessionController | None = None,
    send_lock: asyncio.Lock | None = None,
) -> None:
    """Shared pause-drain, audio meter, silence gate, and Gemini Live streaming loop."""
    chunk_idx = 0
    silent_chunks = SILENCE_HANG_CHUNKS + 1  # Start gated until real sound arrives.
    while not stop_event.is_set():
        chunk = await read_chunk()  # type: ignore[misc]
        if not chunk:
            continue
        chunk_idx += 1

        # Keep draining while paused so audio buffers never go stale,
        # but do not forward chunks to Gemini until the user resumes listening.
        if controller is not None and controller.paused:
            silent_chunks = SILENCE_HANG_CHUNKS + 1
            if chunk_idx % 2 == 0 and callbacks and callbacks.on_audio_level is not None:
                callbacks.on_audio_level(0.0)
            continue

        level = chunk_rms_level(chunk)
        # Update GUI audio meter at ~12.5 Hz (every 2nd 40ms chunk) to keep Qt silky smooth.
        if chunk_idx % 2 == 0 and callbacks and callbacks.on_audio_level is not None:
            callbacks.on_audio_level(level)

        # Idle silence gate: keep uploading speech + 1.2s trailing silence (for 400ms VAD),
        # then skip pure silence chunks to avoid burning audio tokens when nobody talks.
        if level > SILENCE_RMS_THRESHOLD:
            silent_chunks = 0
        else:
            silent_chunks += 1
            if silent_chunks > SILENCE_HANG_CHUNKS:
                continue

        if send_lock is not None:
            async with send_lock:
                if controller is not None and controller.paused:
                    continue
                await session.send_realtime_input(
                    audio=types.Blob(data=chunk, mime_type=AUDIO_MIME_TYPE)
                )
        else:
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type=AUDIO_MIME_TYPE)
            )


async def stream_audio_chunks(
    proc: asyncio.subprocess.Process,
    session: object,
    stop_event: asyncio.Event,
    callbacks: SessionCallbacks | None = None,
    controller: SessionController | None = None,
    send_lock: asyncio.Lock | None = None,
) -> None:
    """Read exact low-latency (40ms / 1280-byte) PCM chunks from parec and stream to Gemini Live."""
    assert proc.stdout is not None

    async def _read_parec() -> bytes:
        try:
            return await proc.stdout.readexactly(CHUNK_BYTES)
        except asyncio.IncompleteReadError as exc:
            if stop_event.is_set():
                return b""
            stderr_text = ""
            if proc.stderr is not None:
                with suppress(Exception):
                    stderr_bytes = await asyncio.wait_for(proc.stderr.read(), timeout=0.5)
                    stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
            rc = await proc.wait()
            if exc.partial and not (controller and controller.paused):
                with suppress(Exception):
                    if send_lock is not None:
                        async with send_lock:
                            await session.send_realtime_input(
                                audio=types.Blob(data=exc.partial, mime_type=AUDIO_MIME_TYPE)
                            )
                    else:
                        await session.send_realtime_input(
                            audio=types.Blob(data=exc.partial, mime_type=AUDIO_MIME_TYPE)
                        )
            raise RuntimeError(
                f"parec exited unexpectedly (code {rc})"
                + (f": {stderr_text}" if stderr_text else "")
            ) from exc

    await _stream_pcm_chunks(
        _read_parec,
        session,
        stop_event,
        callbacks=callbacks,
        controller=controller,
        send_lock=send_lock,
    )


async def handle_session_controls(
    session: object,
    stop_event: asyncio.Event,
    controller: SessionController,
    send_lock: asyncio.Lock,
    callbacks: SessionCallbacks | None = None,
    listening_label: str = MODEL,
) -> None:
    """Process Pause & Cue / Resume commands without reconnecting the Live session."""
    while not stop_event.is_set():
        cmd = await controller.next_command()
        if stop_event.is_set():
            return

        if cmd == "pause":
            if controller.paused:
                continue
            controller.paused = True
            if callbacks and callbacks.on_pause_changed is not None:
                callbacks.on_pause_changed(True)
            if callbacks and callbacks.on_audio_level is not None:
                callbacks.on_audio_level(0.0)
            if callbacks and callbacks.on_status is not None:
                callbacks.on_status("paused", "Paused • Getting your cues...")

            chunks_before = controller.chunk_counter
            already_streaming = controller.active_turn_streaming

            # Signal end of audio stream immediately so Gemini Live flushes buffered speech.
            async with send_lock:
                await session.send_realtime_input(audio_stream_end=True)

            # Wait briefly (350ms) to see if audio_stream_end already triggered a response;
            # if not (e.g. speaker paused earlier), fire a compact explicit trigger right away.
            if not already_streaming:
                for _ in range(7):
                    if (
                        stop_event.is_set()
                        or not controller.paused
                        or controller.chunk_counter > chunks_before
                    ):
                        break
                    await asyncio.sleep(0.05)

                if (
                    not stop_event.is_set()
                    and controller.paused
                    and controller.chunk_counter == chunks_before
                ):
                    async with send_lock:
                        await session.send_client_content(
                            turns=types.Content(
                                role="user",
                                parts=[
                                    types.Part(
                                        text="এখনই রিঅ্যাকশন:, পয়েন্ট:, প্রশ্ন: দাও।"
                                    )
                                ],
                            ),
                            turn_complete=True,
                        )
        elif cmd == "resume":
            if not controller.paused:
                continue
            controller.paused = False
            if callbacks and callbacks.on_pause_changed is not None:
                callbacks.on_pause_changed(False)
            if callbacks and callbacks.on_status is not None:
                callbacks.on_status("listening", f"Listening • {listening_label}")


async def receive_cues(
    session: object,
    modality: types.Modality,
    printer: TurnPrinter,
    stop_event: asyncio.Event,
    callbacks: SessionCallbacks | None = None,
    controller: SessionController | None = None,
) -> None:
    """Continuously receive turns from Gemini Live and print or forward Bangla cues."""
    # Note: google-genai's AsyncSession.receive() yields one turn and stops after
    # turn_complete / IDLE, so we loop over it for the full duration of the call.
    turn_has_text = False

    def _emit_chunk(text: str) -> None:
        nonlocal turn_has_text
        if not text:
            return
        turn_has_text = True
        if controller is not None:
            controller.active_turn_streaming = True
            controller.chunk_counter += 1
        if callbacks and callbacks.on_chunk is not None:
            printer.total_chunks_printed += 1
            callbacks.on_chunk(text)
        else:
            printer.write(text)

    def _finish(interrupted: bool) -> None:
        nonlocal turn_has_text
        if not turn_has_text:
            return
        turn_has_text = False
        if controller is not None:
            controller.active_turn_streaming = False
        if callbacks and callbacks.on_turn_complete is not None:
            callbacks.on_turn_complete(interrupted)
            if controller is not None and controller.paused and callbacks.on_status is not None:
                callbacks.on_status("paused", "Paused • Your turn to speak")
        else:
            printer.finish_turn()

    while not stop_event.is_set():
        async for message in session.receive():
            if stop_event.is_set():
                return

            if message.go_away is not None:
                time_left = getattr(message.go_away, "time_left", None)
                notice = f"Server requested disconnect soon (time_left={time_left})."
                if callbacks and callbacks.on_status is not None:
                    callbacks.on_status("listening", notice)
                else:
                    print(f"\n[info] {notice}", file=sys.stderr, flush=True)

            server_content = message.server_content
            if server_content is None:
                continue

            if modality == types.Modality.TEXT:
                if server_content.model_turn and server_content.model_turn.parts:
                    for part in server_content.model_turn.parts:
                        if part.text and not part.thought:
                            _emit_chunk(part.text)
            else:
                # AUDIO fallback mode: forward output_audio_transcription cleanly and ignore audio bytes.
                transcription = server_content.output_transcription
                if transcription and transcription.text:
                    _emit_chunk(transcription.text)

            if server_content.interrupted:
                _finish(interrupted=True)
            elif (
                server_content.turn_complete
                or server_content.interaction_status == types.InteractionStatus.IDLE
            ):
                _finish(interrupted=False)


async def run_live_session(
    client: genai.Client,
    monitor_source: str,
    modality: types.Modality,
    stop_event: asyncio.Event,
    session_active: list[bool],
    callbacks: SessionCallbacks | None = None,
    controller: SessionController | None = None,
    *,
    model: str | None = None,
    key_label: str = "",
    fast_vad: bool = True,
    disable_thinking: bool = True,
    allow_config_fallback: bool = True,
    allow_quota_failover: bool = True,
    allow_transient_reconnect: bool = True,
) -> None:
    """Connect to Gemini Live with the requested model & profile and bridge parec audio."""
    active_model = model or MODEL
    listening_label = f"{active_model} • {key_label}" if key_label else active_model
    profile = LiveProfile(
        modality=modality,
        fast_vad=fast_vad,
        disable_thinking=disable_thinking,
    )
    config = build_live_config(
        modality,
        fast_vad=fast_vad,
        disable_thinking=disable_thinking,
    )
    mode_label = profile.describe()
    if callbacks and callbacks.on_status is not None:
        callbacks.on_status(
            "connecting",
            f"Connecting to {listening_label} ({mode_label})...",
        )
    else:
        print(
            f"[info] Connecting to {listening_label} ({API_VERSION}, {mode_label})...",
            file=sys.stderr,
        )

    proc: asyncio.subprocess.Process | None = None
    wasapi_capture: _WasapiLoopbackCapture | None = None
    printer = TurnPrinter()
    send_lock = asyncio.Lock()

    try:
        async with client.aio.live.connect(model=active_model, config=config) as session:
            session_active[0] = True
            _PREFERRED_PROFILE_CACHE[active_model] = profile
            if callbacks and callbacks.on_model_changed is not None:
                callbacks.on_model_changed(active_model)
            if controller is not None:
                controller.paused = False
                controller.active_turn_streaming = False
                if callbacks and callbacks.on_pause_changed is not None:
                    callbacks.on_pause_changed(False)
            if callbacks and callbacks.on_status is not None:
                callbacks.on_status("listening", f"Listening • {listening_label}")
            else:
                print(f"[info] Capturing monitor: {monitor_source}", file=sys.stderr)
                print(
                    f"[info] Listening on {listening_label} ({SAMPLE_RATE}Hz mono {SAMPLE_FORMAT}, "
                    f"{CHUNK_MS}ms / {CHUNK_BYTES}B chunks). Press Ctrl+C to stop.",
                    file=sys.stderr,
                )
                print(DIVIDER, flush=True)

            if _is_windows() or monitor_source.startswith("wasapi:"):
                wasapi_capture = _WasapiLoopbackCapture(monitor_source, asyncio.get_running_loop())
                sender_task = asyncio.create_task(
                    _stream_pcm_chunks(
                        wasapi_capture.read_chunk,
                        session,
                        stop_event,
                        callbacks=callbacks,
                        controller=controller,
                        send_lock=send_lock,
                    ),
                    name="wasapi-audio-sender",
                )
            else:
                proc = await start_parec(monitor_source)
                sender_task = asyncio.create_task(
                    stream_audio_chunks(
                        proc,
                        session,
                        stop_event,
                        callbacks=callbacks,
                        controller=controller,
                        send_lock=send_lock,
                    ),
                    name="parec-audio-sender",
                )
            receiver_task = asyncio.create_task(
                receive_cues(
                    session,
                    modality,
                    printer,
                    stop_event,
                    callbacks=callbacks,
                    controller=controller,
                ),
                name="gemini-live-receiver",
            )
            stop_task = asyncio.create_task(stop_event.wait(), name="stop-signal")
            tasks = {sender_task, receiver_task, stop_task}
            control_task: asyncio.Task[None] | None = None
            if controller is not None:
                control_task = asyncio.create_task(
                    handle_session_controls(
                        session,
                        stop_event,
                        controller,
                        send_lock,
                        callbacks=callbacks,
                        listening_label=listening_label,
                    ),
                    name="session-control",
                )
                tasks.add(control_task)

            try:
                done, pending = await asyncio.wait(
                    tasks,
                    return_when=asyncio.FIRST_COMPLETED,
                )

                # If sender or control hit a WebSocket close first, give receiver a brief moment to
                # surface the structured server close code/reason (e.g. 1007 / 1011).
                if (
                    receiver_task in pending
                    and not stop_event.is_set()
                    and (sender_task in done or (control_task is not None and control_task in done))
                ):
                    with suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(asyncio.shield(receiver_task), timeout=0.5)
                        done.add(receiver_task)
                        pending.discard(receiver_task)

                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)

                if stop_event.is_set():
                    return

                # Prefer receiver exception (carries server close details) over sender/control.
                check_order = [receiver_task, sender_task]
                if control_task is not None:
                    check_order.append(control_task)
                for task in check_order:
                    if task in done and not task.cancelled():
                        exc = task.exception()
                        if exc is not None:
                            raise exc
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except (errors.APIError, ConnectionClosed, OSError, TimeoutError) as exc:
        if stop_event.is_set():
            return
        if allow_quota_failover and is_quota_error(exc):
            raise _QuotaExceeded(str(exc)) from exc
        if (
            allow_config_fallback
            and printer.total_chunks_printed == 0
            and is_config_rejection(exc)
        ):
            raise _ConfigRejected(str(exc)) from exc
        if allow_transient_reconnect and is_transient_disconnect(exc):
            raise _TransientDisconnect(str(exc)) from exc
        raise
    finally:
        session_active[0] = False
        if controller is not None:
            controller.paused = False
            controller.active_turn_streaming = False
        if callbacks and callbacks.on_audio_level is not None:
            callbacks.on_audio_level(0.0)
        if wasapi_capture is not None:
            wasapi_capture.close()
        await terminate_subprocess(proc)


_PREFERRED_PROFILE_CACHE: dict[str, LiveProfile] = {}


def _candidate_profiles(model: str) -> list[LiveProfile]:
    """Ordered low-latency Live API profiles with automatic safe fallbacks."""
    cached = _PREFERRED_PROFILE_CACHE.get(model)
    if cached is not None:
        return [cached]
    profiles = [
        LiveProfile(types.Modality.AUDIO, fast_vad=True, disable_thinking=True),
        LiveProfile(types.Modality.AUDIO, fast_vad=True, disable_thinking=False),
        LiveProfile(types.Modality.AUDIO, fast_vad=False, disable_thinking=False),
    ]
    if model not in _KNOWN_AUDIO_ONLY_MODELS:
        profiles.insert(
            0, LiveProfile(types.Modality.TEXT, fast_vad=True, disable_thinking=True)
        )
    return profiles


def _candidate_models(preferred_model: str | None) -> list[str]:
    """Build ordered failover model list starting with preferred_model."""
    first = (preferred_model or MODEL).strip() or DEFAULT_MODEL
    ordered = [first]
    for fallback in FALLBACK_MODELS:
        if fallback not in ordered:
            ordered.append(fallback)
    return ordered


def _candidate_slots(
    preferred_model: str | None,
    api_keys: list[tuple[str, str]],
) -> list[tuple[str, str, str]]:
    """Order (model, key_label, api_key) slots so fast models try all keys before stepping down."""
    show_key_label = len(api_keys) > 1
    slots: list[tuple[str, str, str]] = []
    for model_name in _candidate_models(preferred_model):
        for label, key in api_keys:
            slots.append((model_name, label if show_key_label else "", key))
    return slots


async def run_with_fallback(
    api_key: str,
    monitor_source: str,
    stop_event: asyncio.Event,
    session_active: list[bool],
    callbacks: SessionCallbacks | None = None,
    controller: SessionController | None = None,
    *,
    model: str | None = None,
    api_keys: list[tuple[str, str]] | None = None,
) -> None:
    """Connect with fastest supported profile, failing over across keys/models & transient drops."""
    resolved_keys = list(api_keys) if api_keys else [("Key 1", api_key)]
    slots = _candidate_slots(model, resolved_keys)
    bad_keys: set[str] = set()

    for s_idx, (active_model, key_label, active_key) in enumerate(slots):
        if active_key in bad_keys:
            continue
        has_next_slot = any(k not in bad_keys for _, _, k in slots[s_idx + 1 :])
        client = genai.Client(
            api_key=active_key,
            http_options=types.HttpOptions(api_version=API_VERSION),
        )
        candidates = _candidate_profiles(active_model)
        p_idx = 0
        consecutive_drops = 0

        while p_idx < len(candidates) and not stop_event.is_set():
            profile = candidates[p_idx]
            has_next_profile = p_idx + 1 < len(candidates)
            started_at = time.monotonic()
            try:
                await run_live_session(
                    client=client,
                    monitor_source=monitor_source,
                    modality=profile.modality,
                    stop_event=stop_event,
                    session_active=session_active,
                    callbacks=callbacks,
                    controller=controller,
                    model=active_model,
                    key_label=key_label,
                    fast_vad=profile.fast_vad,
                    disable_thinking=profile.disable_thinking,
                    allow_config_fallback=has_next_profile,
                    allow_quota_failover=has_next_slot,
                    allow_transient_reconnect=True,
                )
                return
            except _ConfigRejected as exc:
                if stop_event.is_set() or not has_next_profile:
                    return
                p_idx += 1
                next_profile = candidates[p_idx]
                if callbacks and callbacks.on_status is not None:
                    callbacks.on_status(
                        "connecting",
                        f"Switching {active_model} to {next_profile.describe()}...",
                    )
                else:
                    print(
                        f"[warn] Profile ({profile.describe()}) rejected by {active_model} ({exc}). "
                        f"Falling back to {next_profile.describe()}...",
                        file=sys.stderr,
                        flush=True,
                    )
            except _QuotaExceeded as exc:
                if stop_event.is_set() or not has_next_slot:
                    return
                next_model, next_key_lbl, _ = next(
                    slot for slot in slots[s_idx + 1 :] if slot[2] not in bad_keys
                )
                src_desc = f"{active_model} ({key_label})" if key_label else active_model
                dst_desc = f"{next_model} ({next_key_lbl})" if next_key_lbl else next_model
                if callbacks and callbacks.on_status is not None:
                    callbacks.on_status(
                        "connecting",
                        f"Quota hit on {src_desc}; switching to {dst_desc}...",
                    )
                else:
                    print(
                        f"[warn] Quota exceeded on {src_desc} ({exc}). "
                        f"Failing over to {dst_desc}...",
                        file=sys.stderr,
                        flush=True,
                    )
                break
            except _TransientDisconnect as exc:
                if stop_event.is_set():
                    return
                if time.monotonic() - started_at >= 10.0:
                    consecutive_drops = 0
                consecutive_drops += 1
                if consecutive_drops > 5:
                    if has_next_slot:
                        break
                    raise
                delay = min(3.0, 0.8 * (1.7 ** (consecutive_drops - 1)))
                if callbacks and callbacks.on_status is not None:
                    callbacks.on_status(
                        "connecting",
                        f"Connection hiccup; reconnecting {active_model} in {delay:.1f}s...",
                    )
                else:
                    print(
                        f"[warn] Transient disconnect ({exc}); reconnecting in {delay:.1f}s...",
                        file=sys.stderr,
                        flush=True,
                    )
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(stop_event.wait(), timeout=delay)
            except (errors.APIError, ConnectionClosed) as exc:
                if is_auth_error(exc) and has_next_slot:
                    bad_keys.add(active_key)
                    if callbacks and callbacks.on_status is not None:
                        callbacks.on_status(
                            "connecting",
                            f"Auth error on {key_label or 'primary key'}; switching to backup key...",
                        )
                    else:
                        print(
                            f"[warn] Auth error on {key_label or 'primary key'} ({exc}); switching to backup key...",
                            file=sys.stderr,
                            flush=True,
                        )
                    break
                raise


async def run() -> int:
    api_keys = load_api_keys()
    if not api_keys:
        print(
            "Error: GEMINI_API_KEY is not set.\n"
            "Export it in your shell or add it to a local .env file in the Tele-P folder:\n"
            "  GEMINI_API_KEY=your-api-key-here",
            file=sys.stderr,
        )
        return 1

    try:
        monitor_source = detect_monitor_source()
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    stop_event = asyncio.Event()
    session_active = [False]
    main_task = asyncio.current_task()
    loop = asyncio.get_running_loop()

    def _request_stop() -> None:
        already_stopping = stop_event.is_set()
        stop_event.set()
        if (already_stopping or not session_active[0]) and main_task is not None:
            main_task.cancel()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, _request_stop)

    try:
        await run_with_fallback(
            api_key=api_keys[0][1],
            api_keys=api_keys,
            monitor_source=monitor_source,
            stop_event=stop_event,
            session_active=session_active,
        )
    except asyncio.CancelledError:
        if not stop_event.is_set():
            raise
    except (errors.APIError, ConnectionClosed) as exc:
        if stop_event.is_set():
            return 0
        print(f"\nError: Gemini Live API connection failed: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        if stop_event.is_set():
            return 0
        print(f"\nError: {exc}", file=sys.stderr)
        return 1

    if stop_event.is_set():
        print("\n[info] Stopped.", file=sys.stderr)
    return 0


def main() -> None:
    # Ensure Bangla output never triggers UnicodeEncodeError on Windows consoles.
    for stream in (sys.stdout, sys.stderr):
        with suppress(Exception):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        exit_code = asyncio.run(run())
    except KeyboardInterrupt:
        print("\n[info] Stopped.", file=sys.stderr)
        exit_code = 0
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
