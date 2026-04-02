# scrcpy-shortcuts

> A lightweight Python layer on top of [scrcpy](https://github.com/Genymobile/scrcpy) that adds a fully configurable shortcut engine for controlling your Android device from a PC via USB.

---

## What it does

scrcpy is excellent at mirroring and controlling Android over USB. What it lacks is a user-defined shortcut system. This project fills exactly that gap — nothing more.

You define shortcuts in a YAML file. The tool intercepts keyboard events in the scrcpy window and translates them into Android actions via ADB.

```yaml
# Inline syntax — see SHORTCUTS.md for the expanded format
shortcuts:
  ctrl+h:       { action: keyevent, code: HOME }
  ctrl+b:       { action: keyevent, code: BACK }
  ctrl+1:       { action: app, package: com.instagram.android }
  ctrl+up:      { action: volume, direction: up }
  ctrl+shift+s: { action: screenshot }
```

---

## Requirements

- Python 3.10+
- [scrcpy](https://github.com/Genymobile/scrcpy) installed and on PATH
- ADB installed and on PATH
- Android device with USB debugging enabled
- USB cable
- **Linux:** X11 required. Wayland is not supported in v0.1 (see [ADR-5](docs/DECISIONS.md#adr-5--wayland-support-out-of-scope-for-v01)).
- **macOS:** Accessibility permission must be granted (one-time system prompt).

---

## Quick start

```bash
git clone https://github.com/yourname/scrcpy-shortcuts
cd scrcpy-shortcuts
pip install -r requirements.txt

# Control only (no mirror)
python main.py --no-video

# With mirror
python main.py --mirror

# Custom config
python main.py --config path/to/my-shortcuts.yaml
```

---

## Documentation

| Doc | Description |
|-----|-------------|
| [Architecture](docs/ARCHITECTURE.md) | System design, component breakdown, data flow |
| [Shortcuts reference](docs/SHORTCUTS.md) | All supported actions and config syntax |
| [Progress](docs/PROGRESS.md) | Milestone tracker and task board |
| [Contributing](docs/CONTRIBUTING.md) | How to contribute, code style, PR process |
| [Decisions](docs/DECISIONS.md) | Architecture Decision Records (ADRs) |

---

## Project status

**Phase 1 — in progress.** See [PROGRESS.md](docs/PROGRESS.md).

---

## License

MIT
