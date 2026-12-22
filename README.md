<p align="center">
  <img src="docs/hero-banner-blue.png" alt="Tele-P — real-time conversation teleprompter for live calls" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-111111?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square" alt="PyQt6" />
  <img src="https://img.shields.io/badge/API-Gemini%20Live%20v1beta-0096FF?style=flat-square" alt="Gemini Live" />
  <img src="https://img.shields.io/badge/Audio-PipeWire%20%7C%20WASAPI-111111?style=flat-square" alt="PipeWire and WASAPI" />
  <img src="https://img.shields.io/badge/License-SIL%20OFL%20Fonts-555555?style=flat-square" alt="SIL OFL 1.1 fonts" />
</p>

Tele-P (`টেলি-P` in the UI) is a desktop teleprompter for live group calls, interviews, meetings, presentations, and podcasts. It captures only what other speakers say through your system output, streams that audio to the Gemini Live API, and renders short speaking cues you can glance at in Bangla, English, or Hindi. Your microphone is never opened, and call transcripts are never written to disk.

Tele-P is built to help voice actors stay steady during live group voice sessions on impromptu topics, where losing your train of thought mid-turn breaks the flow. The same low-latency pipeline also fits interviews, team meetings, presentations, and podcasts, adapting across six call modes and skipping reactions or follow-up questions when they do not belong in the room.

---

## Previews

### Launch screen
Animated `7×8` dot-matrix **Boom-Mic P** logo (sequential stand/stem light-up, blooming white condenser capsule, shimmering inner grille dots, and a pulsing tip LED) over converging **Vocal Flow Streams** with inward blue pulse trails. Once you click **Hop ON** and the circular reveal completes, the animation timer and buffers are destroyed so the app uses zero idle CPU during calls.

<p align="center">
  <img src="docs/preview-splash-blue.png" alt="Tele-P launch screen" width="100%" />
</p>

### Main workspace
Bundled **Hind Siliguri** and **Inter** typography, bright blue (`#0096FF`) section labels, a clickable call timer, active key/model slot indicator (`K1 · 3.1-flash-live`), privacy toggles (**Hide on share** and **Phone view** `BETA`), inline cue refinement (`Shorter`, `Warmer`, `Fresh`), turn-taking radar (`Your turn · jump in`), and offline `F1`–`F4` bridge phrases.

<p align="center">
  <img src="docs/preview-home-blue.png" alt="Tele-P workspace in Babel Audio mode" width="100%" />
</p>

### Adaptive call modes
Empty or placeholder sections are stripped and hidden automatically so a card only shows what you need to say. Interview mode skips forced cross-questions; Presentation mode shows only the talking point.

<p align="center">
  <img src="docs/preview-modes-blue.png" alt="Tele-P Interview and Presentation adaptive cue cards" width="100%" />
</p>

### Translucent Float bar
A frameless, rounded overlay (`Ctrl+Shift+F`) anchored at top-center over your call window, with a live `40%–100%` opacity slider and click-through lock. When locked, the bar passes clicks straight through to the meeting underneath while keeping a `28×28` blue padlock button clickable for instant unlock.

<p align="center">
  <img src="docs/preview-float-blue.png" alt="Tele-P translucent floating overlay bar" width="100%" />
</p>

---

## Call modes

Switching **Mode** updates the prompt rules, section headings, and default tone, address form, and timer (`Custom` leaves your current settings untouched).

| Mode | Defaults | Behavior |
| :--- | :--- | :--- |
| **Babel Audio** | Natural, `আপনি`, `07:00` | 3-artist story arc (`Open` → `My part` → `Extend`). Starts with your own story when you set a topic, adapts if someone else starts first, then extends into subtopics or feeling questions. |
| **Interview** | Formal, `আপনি`, `30:00` | Direct answer, brief example, and takeaway (`উত্তর · বলার জন্য`). Omits cross-questions unless invited. |
| **Zoom / Meet** | Formal, `আপনি`, `30:00` | Short acknowledgment and concise contribution. Adds a question only when clarification helps. |
| **Presentation** | Formal, `আপনি`, `15:00` | Audience-ready talking point with smooth transitions. Omits chatty reactions and questions. |
| **Podcast** | Casual, `আপনি`, `30:00` | Expressive reaction, story-driven point, and an optional curious question for banter. |
| **Custom** | Unchanged | Opens a sanitized **Custom rules** field (`400` chars max) for your own style and structure guidance. |

---

## Engineering details

Built by [Arko23](https://github.com/Arko23/Tele-P) with an emphasis on low latency, predictable failure handling, and clean OS integration without heavy dependencies.

- **Output-only audio pipeline**: Captures `pactl get-default-sink` `.monitor` via `parec` on Linux and native WASAPI loopback via `PyAudioWPatch` on Windows (no virtual audio cables). A stateful little-endian resampler converts `44.1 / 48 / 96 kHz` multi-channel loopback into `16 kHz` mono `s16le` PCM in `40 ms` (`1280`-byte) chunks.
- **Quota-aware streaming**: A `1.2 s` silence gate pauses uploads during dead air while staying safely past the `400 ms` VAD window. On rate-limit or auth failures, `copilot.py` rotates across configured keys and fallback Gemini Live models on the same pipeline, showing a neutral status chip (`Switching to Key 2…`, `Reconnecting in …`).
- **Zero-reconnect live controls**: Pressing `Space`, `Pause`, or `1`/`2`/`3` (`Shorter`, `Warmer`, `Fresh`) sends control events over the open WebSocket instead of tearing down the session. Global pause uses `SIGUSR1` on Linux/KDE ([toggle-pause.sh](toggle-pause.sh)) and pure-`ctypes` Win32 `RegisterHotKey` (`Pause`, `Ctrl+Alt+Space`) on Windows with no extra packages.
- **Local cadence & offline rescue**: `TurnTakingDetector` reuses the existing `12.5 Hz` RMS meter feed to spot natural `>= 1.1 s` turn gaps after `>= 1.2 s` of speech. `F1`–`F4` bridge phrases (`Think`, `Clarify`, `Audio cut`, `Pass mic`) render locally with zero network requests, matching the active language, tone, and address form.
- **Wayland surface discipline**: On KDE Plasma 6 Wayland, `TelePWindow` keeps an 8-bit ARGB surface active from construction so Float corners stay translucent, uses KWin's official D-Bus `/Scripting` API scoped strictly by PID for `keepAbove` and top-center geometry, and pairs `WindowTransparentForInput` with a standalone `FloatUnlockPill` overlay so unlocking works without fighting compositor hit-testing.
- **Hardened local state & UI**: `settings.py` persists only allowlisted UI preferences via temp file + `fsync` + `os.replace`, `0o600` POSIX permissions, a `64 KB` cap, and `O_NOFOLLOW` + `fstat` checks. `Topic` (`120` chars) and `Custom rules` (`400` chars) strip control characters, neutralize double quotes, and sit inside passive prompt framing. All rendered cue and bridge HTML passes through `html.escape()`.
- **Pre-flight diagnostics & CI hygiene**: The `Test` button measures live WebSocket handshake latency (`ms`) and samples `~240 ms` of loopback audio before a call, scrubbing any API key strings from diagnostics via `_redact_api_keys()`. The PyInstaller spec (`packaging/tele-p.spec`) and least-privilege GitHub Actions workflow (`contents: read`) actively block `.env`, key files, `settings.json`, and PID files from packaged builds.

---

## How it works

```mermaid
flowchart LR
    A["System Audio Output\n(PipeWire .monitor / WASAPI)"] -->|"40 ms / 1280 B\n16 kHz mono s16le"| B["Silence Gate & Local\nTurnTakingDetector"]
    B -->|"v1beta WebSocket"| C["Gemini Live API\n(Key x Model Failover)"]
    C -->|"Mode-aware cue parser\n(hides omitted sections)"| D["PyQt6 UI\n(Normal / Pinned / Float)"]
    D -.->|"Space / Pause / 1-3\n(open socket)"| B
    E["Offline Bridge Phrases\n(F1-F4, local only)"] --> D
```

1. **Device discovery (`copilot.py`)**: Detects the default Linux `.monitor` source or enumerates Windows WASAPI loopback devices.
2. **Audio & failover loop (`copilot.py`)**: Streams PCM during speech, gates digital silence after `1.2 s`, tries `TEXT` modality first (falling back automatically to `AUDIO` + `output_audio_transcription`), and rotates keys/models on quota or auth errors.
3. **Cue parsing (`copilot.py`)**: Extracts `Reaction` / `Point` / `Question` (including Bangla, English, Hindi, and mode-specific synonyms like `উত্তর` and `Answer`) and strips placeholder strings so omitted boxes disappear cleanly.
4. **Desktop client (`gui.py`)**: Renders bundled fonts, loads `.env` from the app folder (or beside `Tele-P.exe` / `AppImage` / user config dir in frozen builds), manages Light/Dark themes, Reading guide pacing, system tray actions, and Float click-through locking.

---

## Installation

### Prerequisites
- Python 3.10+ (tested on Python 3.14)
- A Google AI Studio API key (`GEMINI_API_KEY`); backup keys are optional
- Linux with PipeWire or PulseAudio (`pactl`, `parec`), or Windows 10/11 (`PyAudioWPatch` installs automatically via `requirements.txt`)

### Linux

1. Install audio utilities:
   - **Arch / CachyOS**: `sudo pacman -S python pipewire-pulse libpulse`
   - **Debian / Ubuntu**: `sudo apt install python3 python3-venv pulseaudio-utils`
   - **Fedora**: `sudo dnf install python3 pulseaudio-utils`

   Verify:
   ```bash
   pactl get-default-sink
   which parec
   ```

2. Clone and install dependencies:
   ```bash
   git clone https://github.com/Arko23/Tele-P.git
   cd Tele-P
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Add your key:
   ```bash
   cp .env.example .env
   chmod 600 .env
   ```
   Set `GEMINI_API_KEY` (and optional `GEMINI_API_KEY_BACKUP`) inside `.env`.

4. Launch:
   ```bash
   chmod +x run.sh toggle-pause.sh
   ./run.sh          # GUI
   ./run.sh --cli    # Headless terminal mode
   ```

   For global pause on KDE Plasma, bind your `Pause` key to `/path/to/Tele-P/toggle-pause.sh` in **System Settings → Keyboard → Shortcuts → Add New → Command or Script**.

### Windows 10 / 11

No VB-Cable or WSL2 is needed. `requirements.txt` installs `PyAudioWPatch` for native WASAPI loopback capture.

```powershell
git clone https://github.com/Arko23/Tele-P.git
cd Tele-P
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` in Notepad to add `GEMINI_API_KEY`, then launch:
- Double-click `run.bat` or run `.\run.ps1` for the GUI (no console window)
- Run `.\run.bat --cli` for terminal mode

Global `Pause` and `Ctrl+Alt+Space` hotkeys register automatically via Win32 `RegisterHotKey`. To list loopback devices directly, run `.\.venv\Scripts\python.exe -m pyaudiowpatch`.

### Packaged builds (GitHub Actions)

`packaging/tele-p.spec` and `.github/workflows/build.yml` produce standalone binaries on `v*` tags or manual `workflow_dispatch`:
- `Tele-P-windows-x64` (`Tele-P.exe`, one-file PyInstaller bundle)
- `Tele-P-linux-x86_64` (`Tele-P-x86_64.AppImage`)

Place your `.env` beside the executable/AppImage, or in `~/.config/tele-p/.env` (Linux) / `%APPDATA%\Tele-P\.env` (Windows).

---

## Configuration

Secrets and optional overrides stay in `.env` (ignored by Git):

| Variable | Required | Purpose |
| :--- | :---: | :--- |
| `GEMINI_API_KEY` | Yes | Primary Google AI Studio API key |
| `GEMINI_API_KEY_BACKUP` | No | First backup key for quota failover |
| `GEMINI_API_KEY_2` | No | Second backup key |
| `GEMINI_LIVE_MODEL` | No | Overrides the starting model (`gemini-3.1-flash-live-preview`) |

Default model failover order:
1. `gemini-3.1-flash-live-preview`
2. `gemini-2.5-flash-native-audio-latest`
3. `gemini-4-live`
4. `gemini-3.8-live`
5. `gemini-live-1`

Each model cycles through every configured API key before moving to the next model.

---

## Controls & shortcuts

| Action | Control |
| :--- | :--- |
| Pause & generate cues / Continue | `Space`, `Pause`, or bottom-center button |
| Cue trigger (`Manual` / `Auto`) | Sidebar **Trigger** toggle (**Manual** default disables Gemini VAD auto-trigger so speaker pauses never interrupt you; **Auto** triggers on pauses and guesses Babel Audio story stage) |
| Babel Audio story stage | `Open` · `My part` · `Extend` pills above bottom bar (shown in Babel Audio mode; tap active pill in **Auto** mode to return to auto-guess) |
| Global pause (Windows) | `Pause` or `Ctrl+Alt+Space` |
| Global pause (Linux / KDE) | `./toggle-pause.sh` (`SIGUSR1`) |
| Refine newest cue | `1` (`Shorter`), `2` (`Warmer`), `3` (`Fresh`) or card header buttons |
| Offline bridge phrases | `F1` (`Think`), `F2` (`Clarify`), `F3` (`Audio cut`), `F4` (`Pass mic`); click card or `Esc` to dismiss |
| Float top-center overlay | `Ctrl+Shift+F` or sidebar **Float bar** toggle |
| Lock / unlock click-through | Lock icon, `Ctrl+Shift+L`, or tray **Unlock Float bar** |
| Float opacity (`40%–100%`) | Slider in Float header |
| Hide on share | Sidebar toggle (`Win10 2004+/11` capture exclusion; see table below) |
| Panic Hide / Show | `Ctrl+Shift+H`, tray menu, or `kill -USR2 "$(cat "$XDG_RUNTIME_DIR/tele-p.pid")"` (Linux) |
| Companion Phone view *(Beta)* | Sidebar toggle (off by default; read-only local Wi-Fi link) |
| Call countdown timer | Click `07:00` chip (`5 / 7 / 10 / 15 / 30 min`) |
| Reading guide highlight | Sidebar toggle; click point text while paused to advance |
| Light / Dark theme | `Ctrl+Shift+D` or rounded Sun / Moon pill |
| Font size | `Ctrl++` / `Ctrl+-` or `A+` / `A−` |
| Stop active session | **Stop session** button in sidebar |
| Move Float bar | Drag any open area of the Float header |

---

## Security & privacy

- **No committed secrets**: `.gitignore` excludes `.env`, `.env.*` (keeping `.env.example`), `*.key`, `*.pem`, `settings.json`, `*.pid`, `dist/`, `build/`, `AppDir/`, and `*.AppImage`.
- **Zero call history**: Cues, bridge cards, and audio buffers live only in memory and are discarded on clear or exit.
- **Screen-share privacy**:
  | Protection | Windows 10 (2004+) / 11 | Linux (Wayland / X11) |
  | :--- | :--- | :--- |
  | **Hide on share** | Native `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` on both main window and Float unlock pill. Re-applied automatically across mode and lock changes. | OS compositors do not let an app exclude a visible window from full-desktop screencasts; share a single **Window/Tab** instead. |
  | **Panic Hide** | `Ctrl+Shift+H` or tray menu hides both Tele-P and the Float unlock pill immediately (not registered globally so browser History shortcut stays intact). | `Ctrl+Shift+H`, tray menu, or async-signal-safe `SIGUSR2` (bind to a KDE shortcut for global panic hide). |
  | **Phone view *(Beta)*** | Off by default. Local read-only mobile page over Wi-Fi so cues stay physically off your monitor. | Same as Windows. |
- **Companion Phone view hardening (`companion.py`)**: Pure stdlib, zero listening sockets until toggled on, prefers port `47831` (falls back to an ephemeral port if busy), fresh per-session 144-bit token (`secrets.token_urlsafe(18)`) checked via `hmac.compare_digest` on UTF-8 bytes, `GET`-only (`405` on mutations), `403` without token, request logging suppressed so tokens never leak to stdout/logs, strict allowlist (never serves API keys, `topic`, `custom_prompt`, or `settings.json`), `CSP: default-src 'none' ...` + `nosniff` + `no-referrer` + `no-store`, and `textContent`-only DOM rendering with no call history. If a desktop firewall (`ufw`, `firewalld`, Windows Defender) drops incoming connections, allow TCP `47831` from your local Wi-Fi subnet only (e.g., `sudo ufw allow from 192.168.0.0/24 to any port 47831 proto tcp`).
- **Strict preferences file**: `~/.config/tele-p/settings.json` (Linux) or `%APPDATA%\Tele-P\settings.json` (Windows) stores allowlisted UI preferences only (never `companion` server state), with `0o600` POSIX permissions, `64 KB` size limit, and `O_NOFOLLOW` protection.
- **Input & rendering hygiene**: `Topic` and `Custom rules` strip control characters, neutralize double quotes, and sit inside passive framing; all rich text is passed through `html.escape()`.
- **Key redaction**: Pre-flight checks and failover warnings scrub configured key values before display.

---

## Project structure

```text
.
├── .github/workflows/
│   └── build.yml           # Windows .exe and Linux AppImage CI workflow
├── assets/
│   └── tele-p.svg          # Dot-matrix Boom-Mic P brand icon
├── docs/
│   ├── hero-banner-blue.png    # Repository banner
│   ├── preview-splash-blue.png # Launch screen preview
│   ├── preview-home-blue.png   # Workspace preview (Babel Audio + privacy toggles)
│   ├── preview-modes-blue.png  # Adaptive Interview / Presentation cards
│   └── preview-float-blue.png  # Translucent Float bar preview
├── fonts/
│   ├── HindSiliguri-*.ttf  # Bundled Bangla fonts (400/500/600)
│   ├── Inter-400-600-latin.ttf
│   └── OFL-NOTICE.txt      # SIL OFL 1.1 license notice
├── packaging/
│   └── tele-p.spec         # PyInstaller spec with secret-exclusion filter
├── companion.py            # Off-by-default, token-gated read-only phone SSE server
├── copilot.py              # PipeWire / WASAPI capture, Gemini Live, modes, radar, bridge phrases
├── gui.py                  # PyQt6 UI, splash screen, Float bar, unlock pill, system tray
├── settings.py             # Validated non-secret preferences persistence
├── run.sh / run.bat / run.ps1
├── toggle-pause.sh         # Global SIGUSR1 pause toggle (Linux/KDE)
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## License & attribution

Bundled **Hind Siliguri** (Copyright © 2015 Indian Type Foundry) and **Inter** fonts are licensed under the **SIL Open Font License 1.1** (`http://scripts.sil.org/OFL`). See [fonts/OFL-NOTICE.txt](fonts/OFL-NOTICE.txt).
