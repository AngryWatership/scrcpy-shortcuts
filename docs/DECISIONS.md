# Architecture Decision Records

Lightweight ADRs. Each records a significant decision, why it was made, and what was rejected.

---

## ADR-1 — Keyboard hook library: pynput

**Status:** Accepted

**Context:** We need to intercept keyboard events while the scrcpy window is focused, cross-platform (Windows, macOS, Linux/X11).

**Decision:** Use `pynput`.

**Reasons:**
- Cross-platform (Win/Mac/Linux) with a single API
- Actively maintained
- Well-documented Key enum for normalizing modifier keys

**Focus filtering:** pynput provides global keyboard hooks — it does not filter by window focus on its own. We implement focus filtering ourselves by querying the active window on each key event (via `win32gui` on Windows, `NSWorkspace` on macOS, `_NET_ACTIVE_WINDOW` on X11) and discarding events when scrcpy is not in the foreground.

**Rejected:**
- `keyboard` (PyPI) — global only, no focus filtering, Linux requires root
- `pywin32` — Windows only
- `python-xlib` — Linux/X11 only, more boilerplate

**Consequences:**
- macOS requires user to grant Accessibility permission (one-time, documented in README)
- Wayland: pynput global hooks don't work. Scoped to X11 for v0.1. Wayland support deferred.
- Per-event focus check adds ~1ms overhead — negligible for keyboard input rates.

---

## ADR-2 — scrcpy integration: subprocess, not library

**Status:** Accepted

**Context:** scrcpy is a C application. We need to run it alongside our Python process.

**Decision:** Launch scrcpy as a child subprocess via `subprocess.Popen`. Do not attempt to import or embed it.

**Reasons:**
- scrcpy has no Python bindings
- Subprocess approach is clean, version-agnostic, and lets scrcpy manage its own window
- User's existing scrcpy installation is reused — no vendoring needed
- Failure modes are simple: if scrcpy exits, we exit

**Rejected:**
- Reimplementing scrcpy's video/input stack in Python — enormous scope, no benefit
- Using scrcpy's control socket directly — brittle, undocumented internal API

**Consequences:**
- scrcpy must be installed separately and on PATH
- We cannot intercept scrcpy's own keyboard shortcuts before scrcpy sees them — we rely on focus-window filtering to avoid double-firing

---

## ADR-3 — Config format: YAML

**Status:** Accepted

**Context:** Shortcuts need to be user-editable in a plain text file.

**Decision:** YAML with a defined schema validated at load time.

**Reasons:**
- Human-readable and widely understood
- Supports comments (unlike JSON) — important for a config file users are expected to edit
- PyYAML / ruamel.yaml well-supported in Python
- Compact syntax for simple key-value shortcut definitions

**Rejected:**
- TOML — less familiar to non-Python users, slightly more verbose for nested structures
- JSON — no comments, unfriendly to edit by hand
- INI — too flat for nested action configs
- Python file — security risk, overkill

**Consequences:**
- YAML indentation errors are a common user mistake — schema validator must produce clear, line-specific error messages
- Hot-reload must re-validate on every file change before applying

---

## ADR-4 — ADB connection: persistent subprocess

**Status:** Accepted

**Context:** Each shortcut fires an ADB command. Starting a new `adb` process per command adds ~100–200ms overhead.

**Decision:** Keep a persistent `adb shell` subprocess open. Write commands to its stdin and read results from stdout.

**Reasons:**
- Eliminates per-command ADB handshake overhead
- Latency drops from ~150–250ms to ~20–50ms per command
- Simple to implement with `subprocess.Popen(stdin=PIPE, stdout=PIPE)`

**Rejected:**
- Per-command `subprocess.run(['adb', 'shell', ...])` — too slow for shortcuts that should feel instant
- Python ADB libraries (pure-adb, adbutils) — adds dependency, marginal benefit over persistent subprocess

**Consequences:**
- Must handle subprocess death and reconnect (device disconnected, ADB daemon restarted)
- Must serialize commands if multiple shortcuts fire rapidly (use a command queue)
- **Stdout buffer hazard:** Some ADB shell commands produce large output. The subprocess stdout must be consumed asynchronously via a dedicated reader thread to prevent the OS pipe buffer from filling and deadlocking the process. This is a subtle failure mode that won't surface in testing with simple commands but will appear with commands that produce verbose output (e.g. `dumpsys`).

---

## ADR-5 — Wayland support: out of scope for v0.1

**Status:** Accepted

**Context:** Global keyboard hooks do not work under Wayland by design (security model prevents apps from observing events outside their own window).

**Decision:** v0.1 targets X11 on Linux. Wayland is explicitly documented as unsupported.

**Reasons:**
- No clean cross-compositor solution exists without a Wayland protocol extension (not yet standardized)
- Workarounds (e.g. running in XWayland) are fragile and user-hostile
- Most development machines still default to X11 or support XWayland

**Rejected:**
- XWayland fallback — too implicit, hard to detect reliably
- Compositor-specific extensions (KWin scripting, GNOME Shell extension) — not portable

**Consequences:**
- Linux users on pure Wayland desktops cannot use the tool in v0.1
- Document this clearly in README and CONTRIBUTING
- Revisit in v0.2 once `ext-input-capture` Wayland protocol matures

---

## ADR-6 — Clipboard bridge: opt-in, one direction only

**Status:** Accepted

**Context:** Shared clipboard is a "nice to have". The question is whether to sync bidirectionally.

**Decision:** Clipboard bridge is opt-in via config flag. PC → Android only. Android → PC is not implemented.

**Reasons:**
- Reading Android clipboard programmatically requires a foreground app or root — not achievable cleanly without a companion app
- One-direction covers the dominant use case (typing a URL or password from PC into phone)
- Keeps the tool dependency-free on the Android side

**Android version considerations:** The mechanism for pushing clipboard content varies by Android version. On Android 9 and below, `adb shell service call clipboard` works directly. Android 10+ restricts background clipboard access, so the recommended approach uses `adb shell am broadcast` with a clipboard receiver (e.g. the [Clipper](https://github.com/nickcano/clipper) app). The implementation should detect Android version and use the appropriate method, or document the Clipper dependency for Android 10+.

**Rejected:**
- Bidirectional sync — requires Android companion app, expands scope significantly
- Always-on by default — clipboard may contain sensitive data; opt-in is safer

**Consequences:**
- Users who need bidirectional clipboard should use KDE Connect alongside this tool

---

## ADR-7 — Default modifier: Alt instead of Ctrl

**Status:** Accepted

**Context:** Initial shortcuts used `Ctrl+` as the default modifier. During hardware testing, we discovered that scrcpy forwards the physical Ctrl keypress to the Android device before our Python script can fire the ADB command. This causes Android's native Ctrl shortcut menu to appear on screen alongside the intended action.

**Decision:** Default shortcuts use `Alt+` as the modifier. F-keys are documented as a zero-conflict alternative.

**Reasons:**
- scrcpy does not forward bare Alt presses to Android — Alt is consumed by scrcpy's own shortcut system and does not leak through
- Alt+letter combos are ergonomically similar to Ctrl+letter
- F-keys (F5, F6, etc.) are completely outside both scrcpy's and Android's shortcut spaces
- Users can still use Ctrl+ if they want — the tool doesn't block it, we just don't default to it

**Rejected:**
- Suppressing the Ctrl keypress before scrcpy sees it — not possible without hooking at a lower level than pynput (pynput observes but does not consume keypresses)
- Using scrcpy's `--shortcut-mod` flag — changes scrcpy's own shortcuts but does not prevent Ctrl from reaching Android
- Meta/Win key — conflicts with Windows system shortcuts (Start menu, snap, etc.)

**Consequences:**
- Zero conflicts with scrcpy built-ins in the default config
- Zero Ctrl menu popups on Android
- Users migrating from an older config need to change `ctrl+` to `alt+` in their `shortcuts.yaml`
