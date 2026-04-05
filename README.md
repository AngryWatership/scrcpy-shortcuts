# scrcpy-shortcuts

> A lightweight Python layer on top of [scrcpy](https://github.com/Genymobile/scrcpy) that adds a fully configurable shortcut engine for controlling your Android device from a PC via USB.

---

## What it does

scrcpy is excellent at mirroring and controlling Android over USB. What it lacks is a user-defined shortcut system. This project fills exactly that gap — nothing more.

You define shortcuts in a YAML file. The tool intercepts keyboard events in the scrcpy window and translates them into Android actions via ADB.

```yaml
# Inline syntax — see SHORTCUTS.md for the expanded format
shortcuts:
  alt+h:        { action: keyevent, code: HOME }
  alt+b:        { action: keyevent, code: BACK }
  alt+1:        { action: app, package: com.instagram.android }
  alt+up:       { action: volume, direction: up }
  alt+s:        { action: screenshot }
```

---

## Requirements

- [Python 3.10+](https://python.org) — check "Add Python to PATH" during install
- [scrcpy](https://github.com/Genymobile/scrcpy) installed and on PATH
- ADB installed and on PATH (ships with scrcpy)
- Android device with USB debugging enabled
- USB cable

---

## Quick start (Windows)

```
git clone https://github.com/yourname/scrcpy-shortcuts
cd scrcpy-shortcuts
setup.bat
```

`setup.bat` creates a virtual environment and installs dependencies. Run it once.

Then:

```
run.bat
```

That's it. Press shortcuts while scrcpy is focused — they fire on the device.

To switch between control-only and mirror mode, edit the `MODE` line in `run.bat`.

### Manual launch

```
.venv\Scripts\activate
python main.py --no-video --verbose
```

Or with mirroring:

```
python main.py --mirror
```

Custom config:

```
python main.py --config path\to\my-shortcuts.yaml
```

---

## Quick start (macOS / Linux)

```bash
git clone https://github.com/yourname/scrcpy-shortcuts
cd scrcpy-shortcuts
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python main.py --no-video --verbose
```

**macOS:** You'll be prompted to grant Accessibility permission (one-time).
**Linux:** X11 required. Wayland is not supported in v0.1 ([why](docs/DECISIONS.md#adr-5--wayland-support-out-of-scope-for-v01)).
**WSL:** Works with caveats — see the [WSL guide](docs/WSL.md).

---

## Documentation

| Doc | Description |
|-----|-------------|
| [Architecture](docs/ARCHITECTURE.md) | System design, component breakdown, data flow |
| [Shortcuts reference](docs/SHORTCUTS.md) | All supported actions and config syntax |
| [scrcpy shortcuts](docs/SCRCPY_SHORTCUTS.md) | scrcpy's own built-in keyboard and mouse shortcuts |
| [WSL guide](docs/WSL.md) | Setup, USB access, keyboard backends for WSL |
| [Progress](docs/PROGRESS.md) | Milestone tracker and task board |
| [Contributing](docs/CONTRIBUTING.md) | How to contribute, code style, PR process |
| [Decisions](docs/DECISIONS.md) | Architecture Decision Records (ADRs) |

---

## Project status

**Phase 1 — in progress.** See [PROGRESS.md](docs/PROGRESS.md).

---

## License

MIT
