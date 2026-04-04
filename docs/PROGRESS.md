# Progress

## Milestones

| # | Milestone | Status | Target |
|---|-----------|--------|--------|
| M1 | Working MVP — shortcuts fire over USB | 🔲 Not started | Week 1 |
| M2 | Config hot-reload + conflict detection | 🔲 Not started | Week 1 |
| M3 | Clipboard bridge | 🔲 Not started | Week 2 |
| M4 | Screen mirror mode (`--mirror` flag) | 🔲 Not started | Week 2 |
| M5 | Cross-platform validation (Win/Mac/Linux) | 🔲 Not started | Week 3 |
| M6 | Public release + doc polish | 🔲 Not started | Week 4 |

**Status key:** 🔲 Not started · 🔄 In progress · ✅ Done · ⏸ Blocked

---

## M1 — Working MVP

**Goal:** `python main.py --no-video` works. Shortcuts defined in YAML fire correctly on the device.

### Tasks

#### Setup
- 🔲 Initialise repo, `.gitignore`, `requirements.txt`
- 🔲 Create `requirements-dev.txt` (black, ruff, watchdog)
- 🔲 Define `shortcuts.yaml` schema (draft)
- 🔲 Write schema validator with clear, line-specific error messages

#### CLI and entry point
- 🔲 Implement CLI argument parsing (`--no-video`, `--mirror`, `--config`)
- 🔲 Set up basic logging (configurable verbosity with `--verbose` / `--quiet`)

#### Process manager
- 🔲 Launch scrcpy as subprocess with passthrough args
- 🔲 Handle scrcpy not found (PATH error) gracefully
- 🔲 Forward scrcpy stdout/stderr to terminal
- 🔲 Clean exit on scrcpy termination

#### ADB dispatcher
- 🔲 Detect connected device on startup, abort if none
- 🔲 Handle multiple devices (prompt user to pick)
- 🔲 Open persistent `adb shell` subprocess with async stdout reader thread
- 🔲 Implement `keyevent` action
- 🔲 Implement `app` launch action
- 🔲 Implement `volume` action (shorthand for keyevent VOLUME_UP/DOWN)
- 🔲 Implement `swipe` action (query screen size via `wm size`, compute named directions)
- 🔲 Implement `text` action (warn on special characters at config load)
- 🔲 Implement `shell` action (advanced, warn user)
- 🔲 Handle ADB subprocess death and auto-reconnect

#### Screenshot action (separate — involves file transfer)
- 🔲 Implement `screenshot` action (`screencap` + `adb pull` + local save)
- 🔲 Create default `screenshots/` directory if needed
- 🔲 Support configurable `save_to` path

#### Event interceptor
- 🔲 Capture keyboard events via pynput global hook
- 🔲 Implement active-window focus check (per-platform: win32gui / NSWorkspace / X11)
- 🔲 Discard events when scrcpy is not the focused window
- 🔲 Normalize modifier keys across platforms
- 🔲 Pass matched combos to shortcut engine

#### Shortcut engine
- 🔲 Load YAML on startup
- 🔲 Compile shortcut map (key combo → action)
- 🔲 Warn on conflict with scrcpy built-ins
- 🔲 Route matched shortcut to ADB dispatcher

#### Testing M1
- 🔲 Manual test: Ctrl+H fires Home
- 🔲 Manual test: Ctrl+1 launches an app
- 🔲 Manual test: swipe action with named direction works
- 🔲 Manual test: unrecognized shortcut passes through to scrcpy normally
- 🔲 Manual test: tool exits cleanly when scrcpy is closed
- 🔲 Manual test: clear error when no device connected

---

## M2 — Config hot-reload + conflict detection

**Goal:** Edit `shortcuts.yaml` while running — changes apply without restart. Startup prints a clear warning for any shortcut that conflicts with scrcpy's built-ins.

### Tasks
- 🔲 File watcher on `shortcuts.yaml` (watchdog or polling)
- 🔲 Re-validate and recompile shortcut map on change
- 🔲 Print diff of added/removed/changed shortcuts on reload
- 🔲 Maintain list of scrcpy built-in shortcuts (pinned to scrcpy version, documented)
- 🔲 Warn at startup (and on reload) for any conflicts
- 🔲 Document conflict resolution behaviour (user shortcut wins / scrcpy wins)

---

## M3 — Clipboard bridge

**Goal:** Copy on PC → paste available on Android. One direction.

### Tasks
- 🔲 Poll PC clipboard every 500ms (configurable)
- 🔲 On change, push to Android via ADB broadcast (document Android version requirements)
- 🔲 Handle non-text clipboard content gracefully (ignore)
- 🔲 Make clipboard bridge opt-in via config flag
- 🔲 Test: copy URL on PC, paste in Android browser

---

## M4 — Screen mirror mode

**Goal:** `python main.py --mirror` launches scrcpy with video enabled at sensible defaults. Shortcuts still work.

### Tasks
- 🔲 Define default mirror flags (H.265, 60fps, max-size 1920)
- 🔲 Allow overriding mirror flags via CLI or `scrcpy_args` config option
- 🔲 Verify shortcuts fire correctly in mirror mode
- 🔲 Document `--no-video` vs `--mirror` in README

---

## M5 — Cross-platform validation

**Goal:** Confirmed working on Windows, macOS, and Linux (X11). Wayland limitation documented.

### Tasks
- 🔲 Test on Windows 11
- 🔲 Test on macOS (note Accessibility permission requirement)
- 🔲 Test on Ubuntu 24 / X11
- 🔲 Document Wayland limitation in README
- 🔲 Add platform-specific install notes to README

---

## M6 — Public release

### Tasks
- 🔲 Polish `SHORTCUTS.md` (verify all actions match implementation, add edge case notes)
- 🔲 Polish `CONTRIBUTING.md` (verify file names match actual repo structure)
- 🔲 Polish `DECISIONS.md` (update any ADRs that changed during development)
- 🔲 Final pass on `README.md` (replace placeholder GitHub URL, verify all links)
- 🔲 Tag v0.1.0
- 🔲 Post to r/androiddev, Hacker News, scrcpy discussions

---

## Decisions log (quick ref)

Full detail in [DECISIONS.md](DECISIONS.md).

| # | Decision | Chosen |
|---|----------|--------|
| ADR-1 | Keyboard hook library | pynput |
| ADR-2 | scrcpy integration | subprocess (not lib) |
| ADR-3 | Config format | YAML |
| ADR-4 | ADB connection | persistent via subprocess |
| ADR-5 | Wayland support | out of scope for v0.1 |
| ADR-6 | Clipboard bridge | opt-in, PC → Android only |
| ADR-7 | Default modifier | Alt (not Ctrl — Ctrl leaks to Android) |

---

## Known issues / blockers

- **Ctrl modifier causes Android Ctrl menu** — resolved by switching to Alt (ADR-7). Users can still use Ctrl if they accept the side effect.
- **USB disconnects with video mirroring** — mitigated by adding `--no-audio` to all modes. If USB still drops, use `--no-video` mode.
