<div align="center">
  <img src="assets/tele-p.svg" alt="Tele-P logo" width="84" height="84" />
  <h1>Tele-P <span style="color:#D92D20;">(টেলি-P)</span></h1>
  <p><strong>A minimalist, real-time Bangla conversation teleprompter for live group audio calls.</strong></p>
  <p>
    Listen to the other speakers in your call, stream system audio output to Gemini Live,
    and glance at warm, natural Bangla cue cards — without ever touching your microphone.
  </p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.10%2B-111111?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square" alt="PyQt6" />
    <img src="https://img.shields.io/badge/AI-Gemini%20Live%20v1beta-D92D20?style=flat-square" alt="Gemini Live" />
    <img src="https://img.shields.io/badge/Audio-PipeWire%20%7C%20WASAPI%20Loopback-111111?style=flat-square" alt="PipeWire / WASAPI" />
    <img src="https://img.shields.io/badge/Fonts-SIL%20OFL%201.1-555555?style=flat-square" alt="SIL OFL 1.1" />
  </p>
</div>

---

## Preview

### Start Screen (`Hop ON`)
Minimal white launch canvas with a sequential Nothing OS-style dot-matrix **P** animation, cursor-reactive capillary network with subtle red pulse trails, and a circular-expand reveal into the teleprompter that unmounts cleanly to save CPU during calls.

<p align="center">
  <img src="docs/preview-splash.png" alt="Tele-P animated splash screen" width="100%" />
</p>

### Teleprompter Workspace (Dark & Light Themes)
Clean, distraction-free cue cards with **Hind Siliguri** typography, crisp red section headings (`রিঅ্যাকশন`, `পয়েন্ট · কথা বলার জন্য`, `প্রশ্ন`), live audio meter, automatic scrolling, and a bottom-center **Start / Pause / Continue** control with **Stop session** safely tucked in the sidebar.

<p align="center">
  <img src="docs/preview-home.png" alt="Tele-P main teleprompter workspace in dark mode" width="100%" />
</p>

### Floating Top-Center Bar (Live Call Overlay)
A frameless, rounded, translucent **Float bar** (`Ctrl+Shift+F`) that stays on top of active call windows on KDE Plasma 6 Wayland, X11, and Windows (`WindowStaysOnTopHint`), sized so an entire 6-sentence Bangla prompt is readable at a glance while keeping your meeting visible underneath.

<p align="center">
  <img src="docs/preview-float.png" alt="Tele-P rounded translucent floating bar over a group call" width="100%" />
</p>

---

## Key Features

- **Cross-platform system audio capture**: Records exclusively from your active output device (what *other* speakers say on the call) — **PipeWire/PulseAudio `.monitor`** on Linux and **native WASAPI loopback** (`PyAudioWPatch`) on Windows — never your microphone.
- **Low-latency Bangla cues**: Streams `16 kHz` mono `s16le` PCM in `40 ms` (`1280`-byte) chunks to Gemini Live (`gemini-3.1-flash-live-preview`) with `400 ms` VAD silence detection and an idle silence gate (`1.2 s` hang time) to save quota.
- **Natural spoken Bangla structure**: Every cue card delivers:
  - **রিঅ্যাকশন** — a short, expressive reaction to jump in smoothly
  - **পয়েন্ট · কথা বলার জন্য** — a natural multi-sentence talking point (start → base → conclude)
  - **প্রশ্ন** — a polite follow-up question (`আপনি`) to bounce the floor back
- **Zero-reconnect Pause & Cue**: Tap **`Space`** or your physical **`Pause`** key to flush the current turn (`audio_stream_end`), immediately get a fresh set of cues, and resume on the same live WebSocket.
- **Multi-key × multi-model failover**: Automatically rotates across optional backup keys (`GEMINI_API_KEY`, `GEMINI_API_KEY_BACKUP`, `GEMINI_API_KEY_2`) and fallback Gemini Live models if quota runs out mid-call.
- **Three view modes**: Full workspace, narrow **Pin on top** side panel, and rounded translucent **Float bar** at top-center.
- **Light & Dark themes**: Minimal rounded Sun / Moon toggle pill (`Ctrl+Shift+D`) synced across every header, plus bundled `Hind Siliguri` and `Inter` fonts.
- **Zero-CPU splash unmount**: Background animation timer and network buffers are completely destroyed once you enter the workspace.
- **CLI mode included**: Run headless in the terminal via `./run.sh --cli`.

---

## How It Works

```mermaid
flowchart LR
    A["Call Audio Output\n(Linux .monitor / Windows WASAPI)"] -->|"40 ms / 1280 B\n16 kHz mono s16le PCM"| B["Idle Silence Gate\n& SessionController"]
    B -->|"WebSocket stream\n(v1beta async client)"| C["Gemini Live API\n(Multi-Key x Model Failover)"]
    C -->|"Output transcription\n+ Bangla cue parser"| D["Tele-P PyQt6 GUI\n(Normal / Pinned / Float)"]
    D -.->|"Space / Pause / SIGUSR1\n(audio_stream_end)"| B
```

1. **Device discovery (`copilot.py`)**: On Linux, queries `pactl get-default-sink` and appends `.monitor`. On Windows, enumerates **WASAPI loopback** endpoints via `PyAudioWPatch` (no VB-Cable needed).
2. **Streaming engine (`copilot.py`)**: Spawns `parec` on Linux or a non-blocking `PyAudioWPatch` callback stream on Windows (with a stateful little-endian resampler converting `44.1/48/96 kHz` multi-channel loopback to `16 kHz` mono `s16le`), filters silence after `1.2 s` to preserve quota, and streams speech to Gemini Live `v1beta`. If a model rejects `TEXT`-only output, it falls back automatically to `AUDIO` + `output_audio_transcription`.
3. **Cue parsing & failover**: Parses labeled sections (`রিঅ্যাকশন`, `পয়েন্ট`, `প্রশ্ন`) even when bullet formatting varies, rotates through backup keys and models on quota errors, and reconnects cleanly on transient socket drops.
4. **Desktop UI (`gui.py`)**: Displays cues inside `CueCard` widgets with bundled `Hind Siliguri` & `Inter` fonts, loads `.env` automatically regardless of launcher, controls native `keepAbove` and top-center geometry on KDE Plasma 6 Wayland via `qdbus6 org.kde.KWin /Scripting` (or `WindowStaysOnTopHint` on Windows/X11), and handles Linux global pause via `SIGUSR1` ([toggle-pause.sh](toggle-pause.sh)).

---

## Installation

### Prerequisites
- **Python 3.10+** (tested on Python 3.14)
- A **Google AI Studio** API key (`GEMINI_API_KEY`) — optional backup key(s) supported for uninterrupted calls
- **Linux** (PipeWire or PulseAudio with `pactl` and `parec`) **or Windows 10/11** (native WASAPI loopback via `PyAudioWPatch`, installed automatically from `requirements.txt`)

---

### Linux (Recommended — Native Support)

#### 1. Install system audio tools
- **Arch / CachyOS**:
  ```bash
  sudo pacman -S python pipewire-pulse libpulse
  ```
- **Debian / Ubuntu**:
  ```bash
  sudo apt install python3 python3-venv pulseaudio-utils
  ```
- **Fedora**:
  ```bash
  sudo dnf install python3 pulseaudio-utils
  ```

Verify PipeWire / PulseAudio monitor detection:
```bash
pactl get-default-sink
which parec
```

#### 2. Clone & set up virtual environment
```bash
git clone https://github.com/Arko23/Tele-P.git
cd Tele-P
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

#### 3. Configure your API key
```bash
cp .env.example .env
chmod 600 .env
```
Edit `.env` and add your real `GEMINI_API_KEY` (and optional `GEMINI_API_KEY_BACKUP`).

#### 4. Launch Tele-P
```bash
chmod +x run.sh toggle-pause.sh
./run.sh
```

Headless terminal mode:
```bash
./run.sh --cli
```

*(Optional — KDE Plasma global shortcut)*: Bind your physical **`Pause`** key to `/path/to/tele-p/toggle-pause.sh` in **System Settings → Keyboard → Shortcuts → Add New → Command or Script** to pause and generate cues even when another window has focus.

---

### Windows 10 / 11 (Native WASAPI Loopback)

No virtual audio cable (VB-Cable) or WSL2 is required — `requirements.txt` automatically installs `PyAudioWPatch` on Windows to capture your default speakers/headphones via **WASAPI loopback**.

#### 1. Clone & set up virtual environment (PowerShell)
```powershell
git clone https://github.com/Arko23/Tele-P.git
cd Tele-P
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

#### 2. Configure your API key
```powershell
Copy-Item .env.example .env
```
Open `.env` in Notepad and set your real `GEMINI_API_KEY` (and optional `GEMINI_API_KEY_BACKUP`). `Tele-P` loads `.env` automatically on Windows and Linux.

#### 3. Launch Tele-P
- **GUI (no console window)**: double-click `run.bat`, or run:
  ```powershell
  .\run.ps1
  ```
- **Terminal / CLI mode**:
  ```powershell
  .\run.bat --cli
  ```

*(Quick Windows audio diagnostic)*: To verify WASAPI loopback devices are visible, run `.\.venv\Scripts\python.exe -m pyaudiowpatch`. *(Note: the global `SIGUSR1` script `toggle-pause.sh` is Linux/KDE-only; in-window `Space` and `Pause` keys work natively on both Windows and Linux.)*

---

## Configuration

All secrets and optional overrides live in a local `.env` file (excluded from Git via `.gitignore`):

| Variable | Required | Description |
| :--- | :---: | :--- |
| `GEMINI_API_KEY` | Yes | Primary Google AI Studio Gemini API key. |
| `GEMINI_API_KEY_BACKUP` | No | First backup key for automatic quota failover. |
| `GEMINI_API_KEY_2` | No | Additional backup key. |
| `GEMINI_LIVE_MODEL` | No | Overrides default model (`gemini-3.1-flash-live-preview`). |

**Default model failover order**:
1. `gemini-3.1-flash-live-preview`
2. `gemini-2.5-flash-native-audio-latest`
3. `gemini-4-live`
4. `gemini-3.8-live`
5. `gemini-live-1`

Tele-P tries every configured API key on each model before stepping down to the next fallback model.

---

## Controls & Shortcuts

| Action | Shortcut / Control |
| :--- | :--- |
| Pause & generate fresh cues / Continue | `Space`, `Pause`, or bottom-center button |
| Toggle global pause (Linux / KDE) | `./toggle-pause.sh` (sends `SIGUSR1`) |
| Toggle Float top-center bar | `Ctrl+Shift+F` or sidebar **Float bar** toggle |
| Toggle Light / Dark theme | `Ctrl+Shift+D` or rounded Sun / Moon pill |
| Increase / decrease Bangla font size | `Ctrl++` / `Ctrl+-` or `A+` / `A−` buttons |
| Stop active session | **Stop session** button in sidebar |
| Reposition Float bar | Drag any empty area of the Float header |

---

## Security & Privacy

- **Never commit `.env`**: `.gitignore` blocks `.env`, `.env.*` (keeping only `.env.example`), `.venv/`, `*.key`, `*.pem`, `*.pid`, and temporary runtime files.
- **No microphone access**: Audio capture reads exclusively from the selected output sink's `.monitor` source.
- **Local keys only**: API keys are loaded locally from environment variables or `.env` and are never written to logs or source files.

---

## Project Structure

```text
.
├── assets/
│   └── tele-p.svg          # Dot-matrix P brand icon
├── docs/
│   ├── preview-splash.png  # Start screen preview
│   ├── preview-home.png    # Main teleprompter preview
│   └── preview-float.png   # Translucent Float bar preview
├── fonts/
│   ├── HindSiliguri-*.ttf  # Bundled Bangla fonts (400/500/600)
│   ├── Inter-400-600-latin.ttf
│   └── OFL-NOTICE.txt      # SIL OFL 1.1 license notice
├── copilot.py              # PipeWire / WASAPI capture + Gemini Live engine
├── gui.py                  # PyQt6 UI, splash screen, Float bar
├── run.sh                  # Linux launcher (GUI / --cli)
├── run.bat                 # Windows double-click launcher (GUI / --cli)
├── run.ps1                 # Windows PowerShell launcher (GUI / --cli)
├── toggle-pause.sh         # Global SIGUSR1 pause toggle helper (Linux/KDE)
├── requirements.txt        # Python dependencies
├── .env.example            # Safe template for API keys
└── .gitignore              # Secret & runtime exclusions
```

---

## Font Attribution & License

Bundled **Hind Siliguri** (Copyright © 2015 Indian Type Foundry) and **Inter** fonts are licensed under the **SIL Open Font License 1.1** (`http://scripts.sil.org/OFL`). See [fonts/OFL-NOTICE.txt](fonts/OFL-NOTICE.txt).
