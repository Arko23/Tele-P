"""Safe, strictly validated persistent UI preferences for Tele-P (never stores secrets or cue text)."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from contextlib import suppress
from dataclasses import asdict, dataclass

MAX_SETTINGS_BYTES = 65536
MAX_TOPIC_LEN = 120
MAX_CUSTOM_PROMPT_LEN = 400

VALID_THEMES = frozenset({"light", "dark"})
VALID_VIEW_MODES = frozenset({"normal", "pinned", "float"})
VALID_LANGUAGES = frozenset({"bangla", "english", "hindi"})
VALID_TONES = frozenset({"natural", "casual", "semi_formal", "banglish"})
VALID_PRONOUNS = frozenset({"apni", "tumi"})
VALID_CALL_MODES = frozenset({"babel", "interview", "meeting", "presentation", "podcast", "custom"})
VALID_CUE_TRIGGERS = frozenset({"manual", "auto"})

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def sanitize_topic(raw: object) -> str:
    """Strip control characters, collapse whitespace, and cap length for safe prompt seeding."""
    if not isinstance(raw, str):
        return ""
    cleaned = _CTRL_RE.sub(" ", raw)
    cleaned = " ".join(cleaned.split())
    return cleaned[:MAX_TOPIC_LEN]


def sanitize_custom_prompt(raw: object) -> str:
    """Strip control characters, collapse whitespace, and cap length for custom scenario rules."""
    if not isinstance(raw, str):
        return ""
    cleaned = _CTRL_RE.sub(" ", raw)
    cleaned = " ".join(cleaned.split())
    return cleaned[:MAX_CUSTOM_PROMPT_LEN]


def get_settings_path() -> str:
    """Return platform-standard config file path for Tele-P preferences."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "Tele-P", "settings.json")
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = xdg if (xdg and os.path.isabs(xdg)) else os.path.expanduser("~/.config")
    return os.path.join(base, "tele-p", "settings.json")


@dataclass
class AppSettings:
    """Allowlisted non-sensitive user preferences persisted across restarts."""

    theme: str = ""  # "" means follow system color scheme
    base_pt: int = 15
    view_mode: str = "normal"
    output_source: str = ""
    model: str = ""
    float_opacity: int = 62  # 40..100 percent
    float_x: int | None = None
    float_y: int | None = None
    language: str = "bangla"
    tone: str = "natural"
    pronoun: str = "apni"
    call_mode: str = "babel"
    cue_trigger: str = "manual"
    custom_prompt: str = ""
    topic: str = ""
    call_minutes: int = 7  # 1..120 minutes
    reading_highlight: bool = True
    turn_radar: bool = True
    bridge_bar: bool = True
    hide_from_capture: bool = False

    def sanitized(self) -> "AppSettings":
        theme = self.theme if self.theme in VALID_THEMES else ""
        view_mode = self.view_mode if self.view_mode in VALID_VIEW_MODES else "normal"
        language = self.language if self.language in VALID_LANGUAGES else "bangla"
        tone = self.tone if self.tone in VALID_TONES else "natural"
        pronoun = self.pronoun if self.pronoun in VALID_PRONOUNS else "apni"
        call_mode = self.call_mode if self.call_mode in VALID_CALL_MODES else "babel"
        cue_trigger = self.cue_trigger if self.cue_trigger in VALID_CUE_TRIGGERS else "manual"
        custom_prompt = sanitize_custom_prompt(self.custom_prompt)
        base_pt = _clamp_int(self.base_pt, 11, 24, 15)
        float_opacity = _clamp_int(self.float_opacity, 40, 100, 62)
        call_minutes = _clamp_int(self.call_minutes, 1, 120, 7)
        float_x = _clamp_opt_int(self.float_x, -10000, 20000)
        float_y = _clamp_opt_int(self.float_y, -10000, 20000)
        output_source = _clean_short_str(self.output_source, 256)
        model = _clean_short_str(self.model, 128)
        topic = sanitize_topic(self.topic)
        reading_highlight = bool(self.reading_highlight)
        turn_radar = self.turn_radar if isinstance(self.turn_radar, bool) else True
        bridge_bar = self.bridge_bar if isinstance(self.bridge_bar, bool) else True
        hide_from_capture = (
            self.hide_from_capture if isinstance(self.hide_from_capture, bool) else False
        )
        return AppSettings(
            theme=theme,
            base_pt=base_pt,
            view_mode=view_mode,
            output_source=output_source,
            model=model,
            float_opacity=float_opacity,
            float_x=float_x,
            float_y=float_y,
            language=language,
            tone=tone,
            pronoun=pronoun,
            call_mode=call_mode,
            cue_trigger=cue_trigger,
            custom_prompt=custom_prompt,
            topic=topic,
            call_minutes=call_minutes,
            reading_highlight=reading_highlight,
            turn_radar=turn_radar,
            bridge_bar=bridge_bar,
            hide_from_capture=hide_from_capture,
        )


def _clamp_int(value: object, lo: int, hi: int, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        num = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def _clamp_opt_int(value: object, lo: int, hi: int) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if num < lo or num > hi:
        return None
    return num


def _clean_short_str(value: object, max_len: int) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = _CTRL_RE.sub("", value).strip()
    return cleaned[:max_len]


def load_settings(path: str | None = None) -> AppSettings:
    """Load and validate persisted UI settings, falling back safely to defaults on any error."""
    target = path or get_settings_path()
    if os.path.islink(target) or not os.path.isfile(target):
        return AppSettings()
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(target, flags)
        with os.fdopen(fd, "r", encoding="utf-8") as fh:
            if os.fstat(fh.fileno()).st_size > MAX_SETTINGS_BYTES:
                return AppSettings()
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return AppSettings()
    if not isinstance(data, dict):
        return AppSettings()

    # Only read explicitly allowlisted fields; ignore any unknown/injected keys.
    allowed = AppSettings.__dataclass_fields__.keys()
    filtered = {k: data[k] for k in allowed if k in data}
    try:
        return AppSettings(**filtered).sanitized()
    except TypeError:
        return AppSettings()


def save_settings(settings: AppSettings, path: str | None = None) -> bool:
    """Atomically write validated UI settings to disk with owner-only permissions on POSIX."""
    target = path or get_settings_path()
    parent = os.path.dirname(target)
    if not parent:
        return False
    clean = settings.sanitized()
    payload = json.dumps(asdict(clean), ensure_ascii=False, indent=2) + "\n"
    try:
        os.makedirs(parent, mode=0o700, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".tele-p-settings-", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            if os.name != "nt":
                with suppress(OSError):
                    os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, target)
        except Exception:
            with suppress(OSError):
                os.remove(tmp_path)
            raise
        return True
    except OSError:
        return False
