"""
Event interceptor — captures keyboard events and fires shortcut callbacks.

Three backends, auto-selected at startup:

1. **pynput** (default) — native Windows, macOS, Linux/X11.
   Global keyboard hook via the OS input subsystem.

2. **evdev** — WSL2 with USB passthrough (usbipd).
   Reads /dev/input/event* directly. Requires the `evdev` pip package
   and read access to the input device (run with sudo or add user to
   the `input` group).

3. **PowerShell relay** — WSL2 fallback when evdev is not available.
   Launches a tiny PowerShell script on the Windows side that reads
   [Console]::ReadKey() in a loop and pipes key names to WSL via stdout.
   Limited (no global hook — only captures keys typed into the PS window)
   but works without any extra setup. Useful for testing.

Focus detection:
  - Windows: ctypes user32 GetForegroundWindow
  - macOS:   NSWorkspace.activeApplication
  - Linux/X11: xdotool getactivewindow
  - WSL:     powershell.exe GetForegroundWindow
"""

from __future__ import annotations

import logging
import os
import platform
import re
import subprocess
import sys
import threading
from typing import Callable, Set

logger = logging.getLogger(__name__)

MODIFIER_ORDER = ("ctrl", "shift", "alt", "meta")

# ── Key name normalisation (shared across backends) ──────────────────

# Maps various key representations to our canonical names
_KEY_ALIASES: dict[str, str] = {
    # pynput Key enum names
    "key.ctrl_l": "ctrl", "key.ctrl_r": "ctrl",
    "key.shift_l": "shift", "key.shift_r": "shift",
    "key.alt_l": "alt", "key.alt_r": "alt", "key.alt_gr": "alt",
    "key.cmd_l": "meta", "key.cmd_r": "meta",
    "key.space": "space", "key.enter": "enter", "key.tab": "tab",
    "key.backspace": "backspace", "key.delete": "delete", "key.esc": "esc",
    "key.up": "up", "key.down": "down", "key.left": "left", "key.right": "right",
    "key.home": "home", "key.end": "end",
    "key.page_up": "pageup", "key.page_down": "pagedown",
    "key.insert": "insert",
    "key.f1": "f1", "key.f2": "f2", "key.f3": "f3", "key.f4": "f4",
    "key.f5": "f5", "key.f6": "f6", "key.f7": "f7", "key.f8": "f8",
    "key.f9": "f9", "key.f10": "f10", "key.f11": "f11", "key.f12": "f12",
    # evdev names (KEY_xxx)
    "key_leftctrl": "ctrl", "key_rightctrl": "ctrl",
    "key_leftshift": "shift", "key_rightshift": "shift",
    "key_leftalt": "alt", "key_rightalt": "alt",
    "key_leftmeta": "meta", "key_rightmeta": "meta",
    "key_space": "space", "key_enter": "enter", "key_tab": "tab",
    "key_backspace": "backspace", "key_delete": "delete", "key_esc": "esc",
    "key_up": "up", "key_down": "down", "key_left": "left", "key_right": "right",
    "key_home": "home", "key_end": "end",
    "key_pageup": "pageup", "key_pagedown": "pagedown",
    "key_insert": "insert",
    "key_f1": "f1", "key_f2": "f2", "key_f3": "f3", "key_f4": "f4",
    "key_f5": "f5", "key_f6": "f6", "key_f7": "f7", "key_f8": "f8",
    "key_f9": "f9", "key_f10": "f10", "key_f11": "f11", "key_f12": "f12",
    # PowerShell ConsoleKey names
    "leftcontrol": "ctrl", "rightcontrol": "ctrl", "control": "ctrl",
    "leftshift": "shift", "rightshift": "shift", "shift": "shift",
    "leftalt": "alt", "rightalt": "alt", "alt": "alt",
    "leftwindows": "meta", "rightwindows": "meta",
    "spacebar": "space", "return": "enter", "escape": "esc",
    "uparrow": "up", "downarrow": "down", "leftarrow": "left", "rightarrow": "right",
    "pageup": "pageup", "pagedown": "pagedown",
}

MODIFIER_NAMES = {"ctrl", "shift", "alt", "meta"}


def _normalise_key_name(raw: str) -> str | None:
    """Convert a raw key name (from any backend) to our canonical name."""
    lower = raw.strip().lower()
    # Check alias table first
    if lower in _KEY_ALIASES:
        return _KEY_ALIASES[lower]
    # evdev: KEY_A → a, KEY_1 → 1
    if lower.startswith("key_"):
        suffix = lower[4:]
        if len(suffix) == 1:
            return suffix
        # KEY_0 .. KEY_9
        if re.match(r"^\d$", suffix):
            return suffix
        return None
    # Single printable character
    if len(lower) == 1 and lower.isprintable():
        return lower
    # PowerShell: D0..D9 → 0..9, NumPad0..NumPad9
    if re.match(r"^d\d$", lower):
        return lower[1]
    if re.match(r"^numpad\d$", lower):
        return lower[-1]
    # F-keys
    m = re.match(r"^f(\d{1,2})$", lower)
    if m and 1 <= int(m.group(1)) <= 12:
        return lower
    return None


# ── EventInterceptor (backend-agnostic) ─────────────────────────────


class EventInterceptor:
    """Captures keyboard events and fires a callback for key combos.

    Auto-selects the appropriate backend for the current platform.
    Only fires when the scrcpy window is focused (where detectable).
    """

    def __init__(self, on_combo: Callable[[str], None]):
        self._on_combo = on_combo
        self._active_modifiers: Set[str] = set()
        self._backend: _KeyboardBackend | None = None
        self._focus_checker = _build_focus_checker()

    def start(self) -> None:
        self._backend = _select_backend(self._on_key_event)
        self._backend.start()
        logger.info(
            "Keyboard interceptor started (backend: %s)",
            self._backend.__class__.__name__,
        )

    def stop(self) -> None:
        if self._backend:
            self._backend.stop()
            self._backend = None
        logger.info("Keyboard interceptor stopped")

    def _on_key_event(self, key_name: str, pressed: bool) -> None:
        """Called by the backend on every key press/release."""
        canonical = _normalise_key_name(key_name)
        if canonical is None:
            return

        if canonical in MODIFIER_NAMES:
            if pressed:
                self._active_modifiers.add(canonical)
            else:
                self._active_modifiers.discard(canonical)
            return

        if not pressed:
            return

        # Only fire if scrcpy is focused
        if not self._focus_checker():
            return

        if not self._active_modifiers:
            return  # no modifiers held — don't intercept plain keys

        modifiers = sorted(self._active_modifiers, key=lambda m: MODIFIER_ORDER.index(m))
        combo = "+".join(modifiers + [canonical])
        logger.debug("Key combo: %s", combo)
        self._on_combo(combo)


# ── Backend interface ────────────────────────────────────────────────


class _KeyboardBackend:
    """Base class for keyboard capture backends."""

    def start(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError


# ── Backend: pynput ──────────────────────────────────────────────────


class _PynputBackend(_KeyboardBackend):
    """Keyboard capture via pynput (native Windows, macOS, Linux/X11)."""

    def __init__(self, on_event: Callable[[str, bool], None]):
        self._on_event = on_event
        self._listener = None

    def start(self) -> None:
        from pynput import keyboard

        self._listener = keyboard.Listener(
            on_press=lambda k: self._handle(k, True),
            on_release=lambda k: self._handle(k, False),
        )
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None

    def _handle(self, key: object, pressed: bool) -> None:
        from pynput.keyboard import Key, KeyCode

        if key is None:
            return
        if isinstance(key, Key):
            name = str(key)  # e.g. "Key.ctrl_l"
        elif isinstance(key, KeyCode):
            if key.char:
                # Normal key with visible character
                name = key.char
            elif key.vk is not None:
                # Key with no char — happens when a modifier (Ctrl, Alt) is
                # held, suppressing the character output. Decode from vk code.
                # Letters: vk 65-90 → a-z
                if 65 <= key.vk <= 90:
                    name = chr(key.vk).lower()
                # Digits: vk 48-57 → 0-9
                elif 48 <= key.vk <= 57:
                    name = str(key.vk - 48)
                # Numpad digits: vk 96-105 → 0-9
                elif 96 <= key.vk <= 105:
                    name = str(key.vk - 96)
                # F-keys: vk 112-123 → f1-f12
                elif 112 <= key.vk <= 123:
                    name = f"f{key.vk - 111}"
                # Common punctuation and special keys by vk code
                elif key.vk == 186:
                    name = ";"
                elif key.vk == 187:
                    name = "="
                elif key.vk == 188:
                    name = ","
                elif key.vk == 189:
                    name = "-"
                elif key.vk == 190:
                    name = "."
                elif key.vk == 191:
                    name = "/"
                elif key.vk == 192:
                    name = "`"
                elif key.vk == 219:
                    name = "["
                elif key.vk == 220:
                    name = "\\"
                elif key.vk == 221:
                    name = "]"
                elif key.vk == 222:
                    name = "'"
                else:
                    logger.debug("Unknown vk code: %d (key=%r)", key.vk, key)
                    return
            else:
                return
        else:
            return

        logger.debug("pynput raw: key=%r char=%s vk=%s → name=%r pressed=%s",
                      key,
                      getattr(key, 'char', '?'),
                      getattr(key, 'vk', '?'),
                      name,
                      pressed)
        self._on_event(name, pressed)


# ── Backend: evdev (WSL2 with USB keyboard passthrough) ──────────────


class _EvdevBackend(_KeyboardBackend):
    """Keyboard capture via evdev for WSL2.

    Reads directly from /dev/input/event* devices.
    Requires: pip install evdev
    Requires: read permission on the input device (sudo or input group).
    """

    def __init__(self, on_event: Callable[[str, bool], None]):
        self._on_event = on_event
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._read_loop, daemon=True, name="evdev-reader"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _read_loop(self) -> None:
        import evdev  # type: ignore[import-not-found]
        from evdev import categorize, ecodes

        # Find keyboard devices
        devices = [evdev.InputDevice(path) for path in evdev.list_devices()]
        keyboards = [
            d for d in devices
            if ecodes.EV_KEY in (d.capabilities().keys())
        ]

        if not keyboards:
            logger.error("No keyboard input devices found in /dev/input/")
            return

        kbd = keyboards[0]
        logger.info("evdev: reading from %s (%s)", kbd.path, kbd.name)

        try:
            for event in kbd.read_loop():
                if self._stop_event.is_set():
                    break
                if event.type == ecodes.EV_KEY:
                    key_event = categorize(event)
                    key_name = ecodes.KEY.get(key_event.scancode, f"KEY_{key_event.scancode}")
                    if isinstance(key_name, list):
                        key_name = key_name[0]
                    # key_event.keystate: 0=up, 1=down, 2=hold
                    if key_event.keystate in (0, 1):
                        pressed = key_event.keystate == 1
                        self._on_event(key_name, pressed)
        except Exception as e:
            if not self._stop_event.is_set():
                logger.error("evdev read error: %s", e)


# ── Backend: PowerShell relay (WSL2 fallback) ────────────────────────


class _PowerShellRelayBackend(_KeyboardBackend):
    """Keyboard capture via a PowerShell process on the Windows side.

    Launches powershell.exe with a script that reads key events
    and writes them to stdout, which we read from WSL.

    Limitation: only captures keys typed into the PowerShell console
    window itself — not a global hook. For testing and simple use.
    """

    # PowerShell script that reads keys in a loop and writes them as
    # "DOWN:KeyName" or "UP:KeyName" lines to stdout.
    _PS_SCRIPT = r"""
$Host.UI.RawUI.WindowTitle = 'scrcpy-shortcuts keyboard relay'
Write-Host 'Keyboard relay active. Focus this window and press shortcuts.'
Write-Host 'Press Ctrl+Q to quit.'
Write-Host ''
$held = @{}
while ($true) {
    $k = [Console]::ReadKey($true)
    $name = $k.Key.ToString()
    $mods = $k.Modifiers.ToString()
    # Report individual modifier states
    $modNames = @()
    if ($mods -match 'Control') { $modNames += 'Control' }
    if ($mods -match 'Shift')   { $modNames += 'Shift' }
    if ($mods -match 'Alt')     { $modNames += 'Alt' }
    # Output the key
    foreach ($m in $modNames) {
        if (-not $held[$m]) {
            Write-Output "DOWN:$m"
            $held[$m] = $true
        }
    }
    Write-Output "DOWN:$name"
    # Simulate release of key (not modifiers — we release those when
    # they're no longer in the modifiers set)
    Write-Output "UP:$name"
    # Release modifiers not in current event
    foreach ($prev in @($held.Keys)) {
        if ($modNames -notcontains $prev) {
            Write-Output "UP:$prev"
            $held.Remove($prev)
        }
    }
    # Ctrl+Q exits
    if ($name -eq 'Q' -and $mods -match 'Control') { break }
}
"""

    def __init__(self, on_event: Callable[[str, bool], None]):
        self._on_event = on_event
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        self._stop_event.clear()
        self._proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", self._PS_SCRIPT],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._thread = threading.Thread(
            target=self._read_loop, daemon=True, name="ps-relay-reader"
        )
        self._thread.start()
        logger.info("PowerShell keyboard relay started — focus the relay window to send keys")

    def stop(self) -> None:
        self._stop_event.set()
        if self._proc:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None

    def _read_loop(self) -> None:
        assert self._proc and self._proc.stdout
        try:
            for line in self._proc.stdout:
                if self._stop_event.is_set():
                    break
                line = line.strip()
                if ":" not in line:
                    continue
                direction, key_name = line.split(":", 1)
                pressed = direction == "DOWN"
                self._on_event(key_name, pressed)
        except Exception as e:
            if not self._stop_event.is_set():
                logger.error("PowerShell relay read error: %s", e)


# ── Backend selection ────────────────────────────────────────────────


def _select_backend(on_event: Callable[[str, bool], None]) -> _KeyboardBackend:
    """Pick the best available keyboard backend for the current platform."""
    if _is_wsl():
        # Try evdev first (better: global, proper key up/down)
        try:
            import evdev  # type: ignore[import-not-found]

            # Verify we can list devices
            if evdev.list_devices():
                logger.info("WSL: using evdev backend (USB keyboard passthrough)")
                return _EvdevBackend(on_event)
            else:
                logger.info("WSL: evdev available but no input devices found")
        except ImportError:
            logger.info("WSL: evdev not installed (pip install evdev)")
        except Exception as e:
            logger.info("WSL: evdev not usable: %s", e)

        # Fallback: PowerShell relay
        logger.info("WSL: falling back to PowerShell keyboard relay")
        return _PowerShellRelayBackend(on_event)

    # Native platforms — use pynput
    try:
        import pynput  # noqa: F401
        return _PynputBackend(on_event)
    except ImportError:
        logger.error("pynput not installed. Run: pip install pynput")
        raise RuntimeError("pynput is required on this platform. Run: pip install pynput")


# ── WSL detection ────────────────────────────────────────────────────


def _is_wsl() -> bool:
    """Detect if running inside Windows Subsystem for Linux."""
    try:
        with open("/proc/version", "r") as f:
            return "microsoft" in f.read().lower()
    except (FileNotFoundError, OSError):
        return False


# ── Focus detection (per-platform) ──────────────────────────────────


def _build_focus_checker() -> Callable[[], bool]:
    """Return a callable that checks if scrcpy is the active window."""
    system = platform.system()

    if system == "Linux" and _is_wsl():
        logger.info("WSL detected — using PowerShell for window focus detection")
        return _check_focus_wsl
    elif system == "Windows":
        return _check_focus_windows
    elif system == "Darwin":
        return _check_focus_macos
    elif system == "Linux":
        return _check_focus_linux
    else:
        logger.warning("Unknown OS '%s' — focus check disabled", system)
        return lambda: True


def _check_focus_wsl() -> bool:
    """Check if scrcpy is focused from inside WSL via powershell.exe."""
    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                (
                    "Add-Type @'\n"
                    "using System;\n"
                    "using System.Runtime.InteropServices;\n"
                    "public class W {\n"
                    "  [DllImport(\"user32.dll\")] public static extern IntPtr GetForegroundWindow();\n"
                    "  [DllImport(\"user32.dll\", CharSet=CharSet.Unicode)]\n"
                    "  public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder b, int c);\n"
                    "}\n"
                    "'@\n"
                    "$h=[W]::GetForegroundWindow();"
                    "$b=New-Object System.Text.StringBuilder 256;"
                    "[W]::GetWindowText($h,$b,256)|Out-Null;"
                    "$b.ToString()"
                ),
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
        title = result.stdout.strip().lower()
        return "scrcpy" in title
    except Exception:
        return True  # fail open


def _check_focus_windows() -> bool:
    """Check if scrcpy is focused on native Windows.

    Matches the window title against multiple patterns because scrcpy's
    title varies by version and configuration:
      - "scrcpy" (default)
      - "Galaxy S21 - scrcpy (v2.4)" (with device name)
      - Custom title via scrcpy --window-title
    """
    try:
        import ctypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.lower()

        logger.debug("Focus check: foreground window = %r", buf.value)

        # Check for "scrcpy" anywhere in the title (covers all default formats)
        if "scrcpy" in title:
            return True

        # Also check for common scrcpy window patterns:
        # When --window-title is used, "scrcpy" may not be in the title,
        # but the user chose that title, so we can't match it generically.
        # In that case, users should run without --window-title or add
        # their custom title to this check.

        return False
    except Exception as e:
        logger.debug("Focus check failed: %s — passing through", e)
        return True  # fail open — better to fire than miss


def _check_focus_macos() -> bool:
    """Check if scrcpy is focused on macOS."""
    try:
        from AppKit import NSWorkspace  # type: ignore[import-not-found]

        active = NSWorkspace.sharedWorkspace().activeApplication()
        app_name = (active.get("NSApplicationName", "") or "").lower()
        return "scrcpy" in app_name
    except Exception:
        return True


def _check_focus_linux() -> bool:
    """Check if scrcpy is focused on Linux/X11."""
    try:
        result = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowname"],
            capture_output=True,
            text=True,
            timeout=1,
        )
        title = result.stdout.strip().lower()
        return "scrcpy" in title
    except Exception:
        return True
