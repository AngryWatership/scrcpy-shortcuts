# Contributing

## Project philosophy

This tool is deliberately small. Before adding a feature, ask: does this belong here, or does it belong in scrcpy itself, or in a separate tool? The answer is usually "no" unless it directly relates to the shortcut engine.

---

## Setup

```bash
git clone https://github.com/yourname/scrcpy-shortcuts
cd scrcpy-shortcuts
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

`requirements-dev.txt` includes runtime dependencies plus development tools (black, ruff, watchdog).

---

## Running locally

```bash
# No mirror
python main.py --no-video

# With mirror
python main.py --mirror

# Custom config
python main.py --config my-shortcuts.yaml

# Verbose logging
python main.py --no-video --verbose
```

---

## Code style

- Python 3.10+
- `black` for formatting (`black .` before committing)
- `ruff` for linting (`ruff check .`)
- Type hints on all public functions
- No external dependencies unless clearly justified in an ADR

---

## Adding a new action type

1. Add the action name and its params to the schema in the schema module (`schema.py`)
2. Implement the handler in the dispatcher module (`dispatcher.py`) — each action type is a method
3. Add the ADB command(s) it runs
4. Add an entry to `docs/SHORTCUTS.md` with syntax and examples
5. Test manually on a device

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full file structure and component breakdown.

---

## Platform notes

- **Windows:** Should work out of the box.
- **macOS:** Requires Accessibility permission for keyboard hooks (one-time system prompt).
- **Linux/X11:** Supported.
- **Linux/Wayland:** Not supported in v0.1. See [ADR-5](DECISIONS.md#adr-5--wayland-support-out-of-scope-for-v01).
- **WSL:** Supported with caveats. See [WSL.md](WSL.md) for setup, USB access, and keyboard backend details.

---

## Pull requests

- One feature or fix per PR
- Reference the relevant PROGRESS.md task if applicable
- Update SHORTCUTS.md if you're adding or changing an action
- If you're making a significant architectural decision, add an ADR to DECISIONS.md

---

## Reporting issues

Please include:
- OS and version
- scrcpy version (`scrcpy --version`)
- ADB version (`adb version`)
- Android version and device model
- Your `shortcuts.yaml` (redact anything sensitive)
- Full terminal output with the error
