"""Read-only, token-authenticated local LAN companion phone view for Tele-P.

Uses Python standard library modules only (zero extra dependencies), stays strictly
off until explicitly toggled on by the user, holds only the latest sanitized cue
snapshot in memory (never writes history or exposes keys/topics/custom rules), and
renders untrusted text strictly via DOM textContent.
"""

from __future__ import annotations

import hmac
import json
import queue
import secrets
import select
import socket
import sys
import threading
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

DEFAULT_TITLES: tuple[str, str, str] = ("রিঅ্যাকশন", "পয়েন্ট", "প্রশ্ন")
DEFAULT_PORT = 47831
MAX_SUBSCRIBERS = 8
MAX_QUEUE_SIZE = 16
KEEPALIVE_SECONDS = 15.0

ALLOWED_STATE_KEYS = frozenset(
    {
        "state",
        "timer",
        "call_mode",
        "language",
        "titles",
        "reaction",
        "point",
        "question",
        "raw",
        "radar_ready",
        "bridge_label",
        "bridge_text",
        "theme",
    }
)

_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    (
        "Content-Security-Policy",
        "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "connect-src 'self'; img-src 'none'; frame-ancestors 'none'",
    ),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
    ("X-Frame-Options", "DENY"),
)

_INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="referrer" content="no-referrer" />
<title>Tele-P Phone View</title>
<style>
  :root {
    --bg: #F3F3F1;
    --card: #FFFFFF;
    --field: #F3F3F1;
    --line: #E4E4E1;
    --text: #111111;
    --text2: #555555;
    --text3: #6B6B6B;
    --rec: #0096FF;
    --ok: #1A7F37;
  }
  [data-theme="dark"] {
    --bg: #0F0F0F;
    --card: #1A1A1A;
    --field: #242424;
    --line: #2B2B2B;
    --text: #F2F2F2;
    --text2: #B0B0B0;
    --text3: #8C8C8C;
    --rec: #0096FF;
    --ok: #5BC27A;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: system-ui, -apple-system, "Hind Siliguri", "Noto Sans Bengali", "Inter", sans-serif;
    min-height: 100dvh;
  }
  body {
    padding: max(14px, env(safe-area-inset-top)) 16px max(20px, env(safe-area-inset-bottom));
    display: flex;
    flex-direction: column;
    gap: 12px;
    max-width: 720px;
    margin: 0 auto;
  }
  .top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--line);
  }
  .brand {
    font-size: 19px;
    font-weight: 600;
    letter-spacing: -0.02em;
    white-space: nowrap;
  }
  .brand-p { color: var(--rec); }
  .meta {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: var(--text2);
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 99px;
    background: var(--text3);
    flex-shrink: 0;
  }
  .dot.live { background: var(--rec); }
  .timer {
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 2px 7px;
    font-variant-numeric: tabular-nums;
    font-size: 12px;
    color: var(--text2);
  }
  .radar {
    align-self: flex-start;
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 5px 12px;
    border-radius: 999px;
    border: 1px solid var(--rec);
    color: var(--rec);
    font-size: 12px;
    font-weight: 600;
    background: var(--card);
  }
  .radar-dot {
    width: 7px;
    height: 7px;
    border-radius: 99px;
    background: var(--rec);
  }
  .bridge {
    border: 1px solid var(--rec);
    border-radius: 12px;
    background: var(--card);
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .bridge-lbl {
    font-size: 11px;
    font-weight: 600;
    color: var(--rec);
    letter-spacing: 0.02em;
    text-transform: uppercase;
  }
  .bridge-txt {
    font-size: 19px;
    line-height: 1.4;
    font-weight: 500;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 16px;
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 14px;
    flex: 1;
  }
  .sec {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 10px 12px;
    border-radius: 10px;
    background: var(--field);
  }
  .sec-title {
    font-size: 12px;
    font-weight: 600;
    color: var(--rec);
    letter-spacing: 0.01em;
  }
  .sec-body {
    font-size: 19px;
    line-height: 1.45;
    font-weight: 500;
    word-break: break-word;
    white-space: pre-wrap;
  }
  .sec-body.point {
    font-size: 24px;
    line-height: 1.48;
    font-weight: 400;
  }
  .idle {
    color: var(--text3);
    font-size: 16px;
    line-height: 1.5;
    text-align: center;
    padding: 36px 12px;
    margin: auto 0;
  }
  .foot {
    display: flex;
    justify-content: space-between;
    font-size: 11px;
    color: var(--text3);
    padding: 0 2px;
  }
  .conn-ok { color: var(--ok); }
  .hidden { display: none !important; }
</style>
</head>
<body>
  <header class="top">
    <div class="brand">টেলি-<span class="brand-p">P</span></div>
    <div class="meta">
      <span id="dot" class="dot"></span>
      <span id="state-lbl">Idle</span>
      <span id="timer" class="timer">07:00</span>
    </div>
  </header>

  <div id="radar" class="radar hidden">
    <span class="radar-dot"></span>
    <span>Your turn · jump in</span>
  </div>

  <section id="bridge" class="bridge hidden">
    <div id="bridge-lbl" class="bridge-lbl"></div>
    <div id="bridge-txt" class="bridge-txt"></div>
  </section>

  <main class="card">
    <div id="idle-msg" class="idle">Waiting for the next cue…</div>

    <div id="sec-raw" class="sec hidden">
      <div id="raw-body" class="sec-body point"></div>
    </div>

    <div id="sec-reaction" class="sec hidden">
      <div id="t-reaction" class="sec-title">রিঅ্যাকশন</div>
      <div id="b-reaction" class="sec-body"></div>
    </div>

    <div id="sec-point" class="sec hidden">
      <div id="t-point" class="sec-title">পয়েন্ট</div>
      <div id="b-point" class="sec-body point"></div>
    </div>

    <div id="sec-question" class="sec hidden">
      <div id="t-question" class="sec-title">প্রশ্ন</div>
      <div id="b-question" class="sec-body"></div>
    </div>
  </main>

  <footer class="foot">
    <span>Read-only · in memory</span>
    <span id="conn">Connecting…</span>
  </footer>

<script>
(function () {
  var params = new URLSearchParams(window.location.search);
  var token = params.get("t") || "";
  var el = function (id) { return document.getElementById(id); };
  var dot = el("dot");
  var stateLbl = el("state-lbl");
  var timer = el("timer");
  var radar = el("radar");
  var bridge = el("bridge");
  var bridgeLbl = el("bridge-lbl");
  var bridgeTxt = el("bridge-txt");
  var idleMsg = el("idle-msg");
  var secRaw = el("sec-raw");
  var rawBody = el("raw-body");
  var secReaction = el("sec-reaction");
  var tReaction = el("t-reaction");
  var bReaction = el("b-reaction");
  var secPoint = el("sec-point");
  var tPoint = el("t-point");
  var bPoint = el("b-point");
  var secQuestion = el("sec-question");
  var tQuestion = el("t-question");
  var bQuestion = el("b-question");
  var conn = el("conn");

  var stateMap = {
    idle: "Idle",
    connecting: "Connecting…",
    listening: "Listening",
    paused: "Paused",
    error: "Error"
  };

  function toggleEl(node, show) {
    if (show) {
      node.classList.remove("hidden");
    } else {
      node.classList.add("hidden");
    }
  }

  function applyState(data) {
    if (!data || typeof data !== "object") return;
    document.documentElement.setAttribute("data-theme", data.theme === "dark" ? "dark" : "light");

    var st = typeof data.state === "string" ? data.state : "idle";
    stateLbl.textContent = stateMap[st] || "Idle";
    if (st === "listening") {
      dot.classList.add("live");
    } else {
      dot.classList.remove("live");
    }
    timer.textContent = typeof data.timer === "string" && data.timer ? data.timer : "07:00";

    toggleEl(radar, Boolean(data.radar_ready));

    var bText = typeof data.bridge_text === "string" ? data.bridge_text : "";
    bridgeLbl.textContent = typeof data.bridge_label === "string" ? data.bridge_label : "";
    bridgeTxt.textContent = bText;
    toggleEl(bridge, bText.length > 0);

    var titles = Array.isArray(data.titles) && data.titles.length === 3 ? data.titles : null;
    if (titles) {
      tReaction.textContent = String(titles[0] || "");
      tPoint.textContent = String(titles[1] || "");
      tQuestion.textContent = String(titles[2] || "");
    }

    var rx = typeof data.reaction === "string" ? data.reaction : "";
    var pt = typeof data.point === "string" ? data.point : "";
    var qn = typeof data.question === "string" ? data.question : "";
    var rw = typeof data.raw === "string" ? data.raw : "";
    var hasStructured = Boolean(rx || pt || qn);

    bReaction.textContent = rx;
    bPoint.textContent = pt;
    bQuestion.textContent = qn;
    rawBody.textContent = hasStructured ? "" : rw;

    toggleEl(secReaction, Boolean(rx));
    toggleEl(secPoint, Boolean(pt));
    toggleEl(secQuestion, Boolean(qn));
    toggleEl(secRaw, !hasStructured && Boolean(rw));
    toggleEl(idleMsg, !hasStructured && !rw);
  }

  function connect() {
    if (!token) {
      conn.textContent = "Missing token";
      conn.className = "";
      return;
    }
    var src = new EventSource("/events?t=" + encodeURIComponent(token));
    src.onopen = function () {
      conn.textContent = "Live";
      conn.className = "conn-ok";
    };
    src.onmessage = function (ev) {
      try {
        applyState(JSON.parse(ev.data));
      } catch (_err) {
      }
    };
    src.onerror = function () {
      conn.textContent = "Reconnecting…";
      conn.className = "";
    };
  }

  connect();
})();
</script>
</body>
</html>
"""


def detect_lan_ip() -> str:
    """Return preferred outbound IPv4 address without sending network traffic."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return str(ip)
    except OSError:
        pass
    finally:
        with suppress(OSError):
            sock.close()
    return "127.0.0.1"


def _clamp_str(value: object, max_len: int) -> str:
    if not isinstance(value, str):
        return ""
    return value[:max_len]


def default_snapshot() -> dict[str, Any]:
    return {
        "state": "idle",
        "timer": "07:00",
        "call_mode": "babel",
        "language": "bangla",
        "titles": list(DEFAULT_TITLES),
        "reaction": "",
        "point": "",
        "question": "",
        "raw": "",
        "radar_ready": False,
        "bridge_label": "",
        "bridge_text": "",
        "theme": "light",
    }


def sanitize_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    """Filter strictly to allowlisted non-sensitive display fields."""
    snap = default_snapshot()
    if not isinstance(payload, dict):
        return snap
    for key in ALLOWED_STATE_KEYS:
        if key not in payload:
            continue
        val = payload[key]
        if key == "radar_ready":
            snap[key] = bool(val)
        elif key == "titles":
            if isinstance(val, (list, tuple)) and len(val) == 3:
                snap[key] = [_clamp_str(item, 64) for item in val]
        elif key in ("point", "raw"):
            snap[key] = _clamp_str(val, 6000)
        elif key in ("reaction", "question", "bridge_text"):
            snap[key] = _clamp_str(val, 2000)
        else:
            snap[key] = _clamp_str(val, 64)
    return snap


def _encode_json(snapshot: dict[str, Any]) -> bytes:
    text = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    # Escape '<' as defense-in-depth against accidental HTML parsing contexts.
    text = text.replace("<", "\\u003c")
    return text.encode("utf-8")


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request: object, client_address: object) -> None:
        exc = sys.exc_info()[1] if hasattr(sys, "exc_info") else None
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, OSError)):
            return
        super().handle_error(request, client_address)


class CompanionServer:
    """In-memory, token-gated, read-only local HTTP + SSE server for a phone screen."""

    def __init__(self, host: str = "0.0.0.0", port: int | None = None) -> None:
        self._host = host
        self._requested_port = DEFAULT_PORT if port is None else int(port)
        self._token = ""
        self._port = 0
        self._display_host = "127.0.0.1"
        self._server: _QuietThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._running = False
        self._snapshot: dict[str, Any] = default_snapshot()
        self._subscribers: list[queue.Queue[bytes | None]] = []

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def token(self) -> str:
        return self._token

    @property
    def port(self) -> int:
        return self._port

    @property
    def url(self) -> str:
        if not self._running or not self._port or not self._token:
            return ""
        return f"http://{self._display_host}:{self._port}/?t={self._token}"

    def start(self, initial_state: dict[str, Any] | None = None) -> str:
        """Start listening on an ephemeral port with a fresh 144-bit token."""
        if self._running:
            return self.url

        self._token = secrets.token_urlsafe(18)
        if initial_state is not None:
            self._snapshot = sanitize_snapshot(initial_state)

        owner = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 5.0

            def log_message(self, _format: str, *_args: object) -> None:
                # Never print request paths (they carry the per-session token).
                return

            def _send_security_headers(self) -> None:
                for hdr, val in _SECURITY_HEADERS:
                    self.send_header(hdr, val)

            def _send_bytes(self, code: int, content_type: str, body: bytes, extra: tuple[tuple[str, str], ...] = ()) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self._send_security_headers()
                for hdr, val in extra:
                    self.send_header(hdr, val)
                self.end_headers()
                self.wfile.write(body)

            def _send_method_not_allowed(self) -> None:
                self._send_bytes(
                    405,
                    "text/plain; charset=utf-8",
                    b"Method Not Allowed\n",
                    extra=(("Allow", "GET"),),
                )

            def _verify_token(self, query: str) -> bool:
                params = parse_qs(query, keep_blank_values=False)
                vals = params.get("t")
                if not vals or len(vals) != 1:
                    return False
                expected = owner._token.encode("utf-8")
                candidate = vals[0].encode("utf-8", errors="ignore")
                return bool(expected) and hmac.compare_digest(candidate, expected)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if not self._verify_token(parsed.query):
                    self._send_bytes(403, "text/plain; charset=utf-8", b"Forbidden\n")
                    return

                if parsed.path in ("/", "/index.html"):
                    self._send_bytes(200, "text/html; charset=utf-8", _INDEX_HTML.encode("utf-8"))
                    return

                if parsed.path == "/state":
                    with owner._lock:
                        payload = _encode_json(owner._snapshot)
                    self._send_bytes(200, "application/json; charset=utf-8", payload)
                    return

                if parsed.path == "/events":
                    self._stream_events()
                    return

                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found\n")

            def _stream_events(self) -> None:
                sub = owner._register_subscriber()
                if sub is None:
                    self._send_bytes(503, "text/plain; charset=utf-8", b"Too many viewers\n")
                    return
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Connection", "keep-alive")
                    self.send_header("X-Accel-Buffering", "no")
                    self._send_security_headers()
                    self.end_headers()

                    with owner._lock:
                        initial = _encode_json(owner._snapshot)
                    self.wfile.write(b"data: " + initial + b"\n\n")
                    self.wfile.flush()

                    last_ping = time.monotonic()
                    while owner._running:
                        try:
                            msg = sub.get(timeout=0.5)
                        except queue.Empty:
                            try:
                                readable, _, _ = select.select([self.connection], [], [], 0.0)
                                if readable and self.connection.recv(1, socket.MSG_PEEK) == b"":
                                    break
                            except OSError:
                                break
                            now = time.monotonic()
                            if now - last_ping >= KEEPALIVE_SECONDS:
                                self.wfile.write(b": ping\n\n")
                                self.wfile.flush()
                                last_ping = now
                            continue
                        if msg is None:
                            break
                        self.wfile.write(b"data: " + msg + b"\n\n")
                        self.wfile.flush()
                        last_ping = time.monotonic()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return
                finally:
                    owner._unregister_subscriber(sub)

            def do_POST(self) -> None:  # noqa: N802
                self._send_method_not_allowed()

            def do_PUT(self) -> None:  # noqa: N802
                self._send_method_not_allowed()

            def do_DELETE(self) -> None:  # noqa: N802
                self._send_method_not_allowed()

            def do_PATCH(self) -> None:  # noqa: N802
                self._send_method_not_allowed()

            def do_OPTIONS(self) -> None:  # noqa: N802
                self._send_method_not_allowed()

            def do_HEAD(self) -> None:  # noqa: N802
                self._send_method_not_allowed()

        try:
            server = _QuietThreadingHTTPServer((self._host, self._requested_port), _Handler)
        except OSError:
            if self._requested_port == 0:
                raise
            server = _QuietThreadingHTTPServer((self._host, 0), _Handler)
        self._server = server
        self._port = int(server.server_address[1])
        self._display_host = self._host if self._host.startswith("127.") else detect_lan_ip()
        self._running = True
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        self._thread = thread
        thread.start()
        return self.url

    def _register_subscriber(self) -> queue.Queue[bytes | None] | None:
        with self._lock:
            if not self._running or len(self._subscribers) >= MAX_SUBSCRIBERS:
                return None
            q: queue.Queue[bytes | None] = queue.Queue(maxsize=MAX_QUEUE_SIZE)
            self._subscribers.append(q)
            return q

    def _unregister_subscriber(self, q: queue.Queue[bytes | None]) -> None:
        with self._lock:
            with suppress(ValueError):
                self._subscribers.remove(q)

    def update_state(self, payload: dict[str, Any]) -> None:
        """Replace the in-memory cue snapshot and notify live SSE viewers."""
        clean = sanitize_snapshot(payload)
        encoded = _encode_json(clean)
        with self._lock:
            self._snapshot = clean
            if not self._running or not self._subscribers:
                return
            for sub in list(self._subscribers):
                if sub.full():
                    with suppress(queue.Empty):
                        sub.get_nowait()
                with suppress(queue.Full):
                    sub.put_nowait(encoded)

    def stop(self) -> None:
        """Immediately wake SSE streams, close the listening socket, and wipe token/snapshot."""
        with self._lock:
            was_running = self._running
            self._running = False
            subs = list(self._subscribers)
            self._subscribers.clear()
            self._snapshot = default_snapshot()
        for sub in subs:
            while sub.full():
                with suppress(queue.Empty):
                    sub.get_nowait()
            with suppress(queue.Full):
                sub.put_nowait(None)

        server = self._server
        thread = self._thread
        self._server = None
        self._thread = None
        self._port = 0
        self._token = ""
        if server is not None:
            if was_running:
                with suppress(Exception):
                    server.shutdown()
            with suppress(Exception):
                server.server_close()
        if thread is not None:
            thread.join(timeout=1.5)
