# Architecture

## Overview

scrcpy-shortcuts is intentionally a thin layer. It does not reimplement video streaming, input injection, or device communication — those are delegated entirely to scrcpy and ADB. The project owns exactly one thing: **mapping keyboard events to Android actions**.

---

## Project file structure

```
scrcpy-shortcuts/
├── main.py                  # Entry point, CLI argument parsing
├── setup.bat                # Windows one-click setup
├── run.bat                  # Windows one-click launcher
├── deploy.sh                # Zip-to-repo deploy script (gitignored)
├── shortcuts.yaml           # Default user config (ships as example)
├── requirements.txt         # Runtime dependencies
├── requirements-dev.txt     # Dev dependencies (black, ruff)
├── src/
│   ├── __init__.py
│   ├── schema.py            # YAML config validation
│   ├── dispatcher.py        # ADB command execution
│   ├── process_manager.py   # Launches and monitors scrcpy subprocess
│   ├── interceptor.py       # Keyboard capture (pynput / evdev / PS relay)
│   ├── engine.py            # Shortcut matching and routing
│   └── clipboard.py         # Clipboard bridge (optional)
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SHORTCUTS.md
│   ├── PROGRESS.md
│   ├── CONTRIBUTING.md
│   ├── DECISIONS.md
│   └── WSL.md
└── screenshots/             # Default screenshot save location
```

---

## Component diagram

```
┌──────────────────────────────────────────────────────────────┐
│                         User's PC                            │
│                                                              │
│  ┌─────────────┐     ┌───────────────────────────────────┐  │
│  │   scrcpy    │     │        scrcpy-shortcuts            │  │
│  │  (child     │     │                                   │  │
│  │  process)   │     │  ┌─────────────────────────────┐  │  │
│  │             │     │  │     Process manager          │  │  │
│  │  - Video    │◄────│  │  (launch, monitor, teardown) │  │  │
│  │  - Touch    │     │  └─────────────────────────────┘  │  │
│  │  - Window   │     │                                   │  │
│  └─────────────┘     │  ┌─────────────────────────────┐  │  │
│                      │  │     Event interceptor        │  │  │
│                      │  │  (pynput keyboard hook)      │  │  │
│                      │  └──────────┬──────────────────┘  │  │
│                      │             │                      │  │
│                      │  ┌──────────▼──────────────────┐  │  │
│                      │  │     Shortcut engine          │  │  │
│                      │  │  (YAML config + matching)    │  │  │
│                      │  └──────────┬──────────────────┘  │  │
│                      │             │                      │  │
│                      │  ┌──────────▼──────────────────┐  │  │
│                      │  │     ADB dispatcher           │  │  │
│                      │  │  (persistent adb shell)      │  │  │
│                      │  └──────────┬──────────────────┘  │  │
│                      │             │                      │  │
│                      │  ┌──────────────────────────────┐ │  │
│                      │  │  Clipboard bridge (optional) │ │  │
│                      │  │  (PC → Android, polling)     │ │  │
│                      │  └──────────┬──────────────────┘  │  │
│                      └─────────────┼─────────────────────┘  │
└────────────────────────────────────┼────────────────────────┘
                                     │ USB
┌────────────────────────────────────▼────────────────────────┐
│                      Android device                          │
│                                                              │
│   ADB daemon ──► input injection ──► apps                    │
└──────────────────────────────────────────────────────────────┘
```

---

## Components

### 1. Process manager (`process_manager.py`)

Responsible for launching and owning the scrcpy child process. Passes through the user's flags (`--no-video`, `--max-size`, etc.) and monitors the process lifecycle. If scrcpy exits, the tool exits cleanly.

**Key decisions:**
- scrcpy is launched as a subprocess, not imported as a library (see [ADR-2](DECISIONS.md#adr-2--scrcpy-integration-subprocess-not-library)).
- stdout/stderr from scrcpy are forwarded to the user's terminal unchanged.

**Mirror mode defaults:** When launched with `--mirror`, the process manager passes `--video-codec=h265 --max-fps=60 --max-size=1920` to scrcpy. These defaults can be overridden via CLI flags or the `scrcpy_args` config option.

### 2. Event interceptor (`interceptor.py`)

Captures keyboard events and fires shortcut callbacks. The interceptor auto-selects the best available backend at startup:

| Backend | Platform | How it works |
|---------|----------|-------------|
| **pynput** (default) | Windows, macOS, Linux/X11 | Global keyboard hook via OS input subsystem |
| **evdev** | WSL2 + usbipd | Reads `/dev/input/event*` directly |
| **PowerShell relay** | WSL2 fallback | Launches a PowerShell window that pipes key events to WSL |

Events are only processed when the scrcpy window is the active/focused window — this avoids interfering with the rest of the PC.

**Focus detection:** The interceptor queries the active window title on each key event. On Windows this uses `ctypes` with `user32.GetForegroundWindow()`, on macOS `NSWorkspace.activeApplication()`, on Linux/X11 `xdotool`, and on WSL `powershell.exe` calling into the Win32 API. Events are discarded if the active window title does not contain "scrcpy".

**Platform notes:**
- Windows: pynput + ctypes focus detection. No extra setup.
- macOS: pynput (requires Accessibility permission, one-time)
- Linux/X11: pynput + xdotool for focus detection
- Linux/Wayland: not supported in v0.1 (see [ADR-5](DECISIONS.md#adr-5--wayland-support-out-of-scope-for-v01))
- WSL: evdev or PowerShell relay. See [WSL.md](WSL.md).

### 3. Shortcut engine (`engine.py`)

Loads `shortcuts.yaml` at startup and watches it for changes (hot-reload). On each key event, resolves whether it matches a defined shortcut. Passes matched actions to the ADB dispatcher.

**Matching rules:**
- Modifier keys (ctrl, shift, alt, meta/cmd) are normalized across platforms.
- Key names follow the [pynput Key enum](https://pynput.readthedocs.io/en/latest/keyboard.html).
- Conflicts with scrcpy's own built-in shortcuts are warned at startup.

### 4. ADB dispatcher (`dispatcher.py`)

Translates resolved actions into `adb shell` commands and executes them. Maintains a persistent ADB shell subprocess to avoid per-command handshake overhead (see [ADR-4](DECISIONS.md#adr-4--adb-connection-persistent-subprocess)).

**Important:** The persistent subprocess's stdout must be consumed asynchronously (via a reader thread) to prevent buffer deadlocks when commands produce output. Commands are serialized through a queue to handle rapid shortcut firing.

**Supported action types:**

| Type | Mechanism | Example |
|------|-----------|---------|-
| `keyevent` | `adb shell input keyevent` | Home, Back, volume |
| `app` | `adb shell monkey -p <pkg> 1` | Launch app by package |
| `volume` | `adb shell input keyevent 24/25` | Shorthand for keyevent VOLUME_UP/DOWN |
| `screenshot` | `adb shell screencap` + `adb pull` | Captures screen, transfers to PC |
| `swipe` | `adb shell input swipe` | Directional gesture |
| `text` | `adb shell input text` | Type a string |
| `shell` | `adb shell <cmd>` | Arbitrary — advanced |

**Swipe coordinate resolution:** Named directions (`left`, `right`, `up`, `down`) are resolved relative to the device screen center. Screen dimensions are queried once at startup via `adb shell wm size`. Distance presets (`short`, `medium`, `long`) map to 15%, 35%, and 60% of the relevant screen axis.

**Text action limitations:** `adb shell input text` does not handle spaces, quotes, or most special characters reliably. The dispatcher URL-encodes the input string and warns the user at config load time if a `text` action value contains characters that ADB may mangle.

### 5. Clipboard bridge (`clipboard.py`, optional)

Polls the PC clipboard for changes and pushes them to the Android clipboard via `adb shell am broadcast -a clipper.set -e text '<content>'`. This requires the [Clipper](https://github.com/nickcano/clipper) app on Android, or alternatively `adb shell service call clipboard` (Android version dependent — works reliably on Android 9 and below, restricted on Android 10+).

**Polling interval:** 500ms default, configurable.
**Direction:** PC → Android only (see [ADR-6](DECISIONS.md#adr-6--clipboard-bridge-opt-in-one-direction-only)).

---

## Data flow — shortcut execution

```
User presses Ctrl+1
       │
       ▼
Event interceptor (pynput)
       │  is scrcpy window focused? (check active window title)
       │  yes
       ▼
Shortcut engine
       │  matches { action: app, package: com.instagram.android }
       ▼
ADB dispatcher
       │  writes to persistent adb shell stdin:
       │  monkey -p com.instagram.android 1
       ▼
Android device — Instagram opens
```

---

## Configuration loading

```
startup
  │
  ├── parse CLI arguments (--no-video, --mirror, --config)
  │
  ├── load shortcuts.yaml
  │     ├── validate schema
  │     ├── warn on scrcpy conflicts
  │     ├── warn on text actions with special characters
  │     └── compile shortcut map
  │
  ├── query device screen size (for swipe resolution)
  │
  ├── launch scrcpy subprocess (with appropriate flags)
  │
  └── start event interceptor + file watcher (hot-reload)
```

---

## What this project deliberately does not own

- Video encoding / decoding — scrcpy
- Touch event injection for trackpad — scrcpy
- Device discovery / pairing — ADB
- Wireless connectivity — out of scope (USB only)

---

## Future considerations (not committed)

- Screen mirror window with overlay UI (shortcuts legend, device status)
- Multi-device support (select target device when multiple are connected)
- GUI shortcut editor instead of YAML
- Android companion app to avoid ADB dependency for some actions
