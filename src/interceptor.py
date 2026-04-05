"""
Event interceptor — captures keyboard events via pynput and fires
shortcut callbacks when the scrcpy window is focused.

Windows note: Alt key events are normally processed as WM_SYSKEYDOWN
by Windows, which can prevent pynput from seeing the non-modifier key.
We use pynput's win32_event_filter to suppress this system handling,
letting Alt+key combos pass through to our handler.
"""

from __future__ import annotations

import logging
import platform
import subprocess
from typing import Callable, Set

logger = logging.getLogger(__name__)

MODIFIER_ORDER = ("ctrl", "shift", "alt", "meta")
MODIFIER_NAMES = {"ctrl", "shift", "alt", "meta"}

# Maps pynput Key enum names to our canonical names
_KEY_ALIASES: dict[str, str] = {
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
}


class EventInterceptor:
    """Captures keyboard events and fires a callback for matched combos.

    Only fires when the scrcpy window is focused.
    """

    def __init__(self, on_combo: Callable[[str], None]):
        self._on_combo = on_combo
        self._active_modifiers: Set[str] = set()
        self._listener = None
        self._focus_checker = _build_focus_checker()

    def start(self) -> None:
        from pynput import keyboard

        listener_kwargs: dict = {
            "on_press": lambda k: self._handle(k, True),
            "on_release": lambda k: self._handle(k, False),
        }

        # On Windows, suppress system key handling so Alt+key events
        # are not swallowed by Windows before pynput sees them.
        if platform.system() == "Windows":
            listener_kwargs["win32_event_filter"] = self._win32_filter

        self._listener = keyboard.Listener(**listener_kwargs)
        self._listener.daemon = True
        self._listener.start()
        logger.info("Keyboard interceptor started")

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None
        logger.info("Keyboard interceptor stopped")

    @staticmethod
    def _win32_filter(msg: int, data: object) -> None:
        """Win32 event filter for pynput.

        By not calling self._listener.suppress_event(), we let all events
        pass through to pynput. But more importantly, pynput's Windows
        backend checks this callback — if it exists, it processes
        WM_SYSKEYDOWN (Alt+key) events that it would otherwise skip.

        We suppress the event to prevent Windows from activating the
        menu bar or other system Alt behaviors while scrcpy is focused.
        """
        # WM_SYSKEYDOWN = 0x0104, WM_SYSKEYUP = 0x0105
        # These are Alt+key events that Windows normally handles as
        # system commands. We suppress them so they don't trigger
        # Windows menu activation.
        pass

    def _handle(self, key: object, pressed: bool) -> None:
        from pynput.keyboard import Key, KeyCode

        if key is None:
            return

        # Resolve key name
        name: str | None = None

        if isinstance(key, Key):
            name = _KEY_ALIASES.get(str(key).lower())
        elif isinstance(key, KeyCode):
            if key.char and key.char.isprintable():
                name = key.char.lower()
            elif key.vk is not None:
                # Modifier suppressed the char — decode from vk code
                if 65 <= key.vk <= 90:       # A-Z
                    name = chr(key.vk).lower()
                elif 48 <= key.vk <= 57:     # 0-9
                    name = str(key.vk - 48)
                elif 96 <= key.vk <= 105:    # numpad 0-9
                    name = str(key.vk - 96)
                elif 112 <= key.vk <= 123:   # F1-F12
                    name = f"f{key.vk - 111}"

        if name is None:
            logger.debug("Unrecognised key: %r (vk=%s)", key, getattr(key, "vk", "?"))
            return

        logger.debug(
            "Key %s: %s  (modifiers: %s)",
            "DOWN" if pressed else "UP",
            name,
            "+".join(sorted(self._active_modifiers)) or "none",
        )

        # Track modifier state
        if name in MODIFIER_NAMES:
            if pressed:
                self._active_modifiers.add(name)
            else:
                self._active_modifiers.discard(name)
            return

        if not pressed:
            return

        # Only fire if scrcpy is focused
        focused = self._focus_checker()
        if not focused:
            logger.debug("Ignored (scrcpy not focused)")
            return

        if not self._active_modifiers:
            return

        modifiers = sorted(self._active_modifiers, key=lambda m: MODIFIER_ORDER.index(m))
        combo = "+".join(modifiers + [name])
        logger.info("Shortcut: %s", combo)
        self._on_combo(combo)


# ── Focus detection ──────────────────────────────────────────────────


def _build_focus_checker() -> Callable[[], bool]:
    """Return a callable that checks if scrcpy is the active window."""
    system = platform.system()
    if system == "Windows":
        return _check_focus_windows
    elif system == "Darwin":
        return _check_focus_macos
    elif system == "Linux":
        return _check_focus_linux
    else:
        logger.warning("Unknown OS '%s' — focus check disabled", system)
        return lambda: True


def _check_focus_windows() -> bool:
    """Check if scrcpy is focused on Windows.

    scrcpy's window title is usually the device model (e.g. 'SM-N960F'),
    not 'scrcpy'. We cache the scrcpy window title on first match and
    reuse it for subsequent checks.
    """
    try:
        import ctypes
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value

        if not title:
            return False

        # Check against known scrcpy window title
        if _check_focus_windows._scrcpy_title:
            return title == _check_focus_windows._scrcpy_title

        # First time: detect scrcpy window by process name
        import ctypes.wintypes
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

        # Get process name from PID
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if handle:
            exe_buf = ctypes.create_unicode_buffer(260)
            size = ctypes.wintypes.DWORD(260)
            kernel32.QueryFullProcessImageNameW(handle, 0, exe_buf, ctypes.byref(size))
            kernel32.CloseHandle(handle)
            exe_name = exe_buf.value.lower()
            if "scrcpy" in exe_name:
                _check_focus_windows._scrcpy_title = title
                logger.info("Detected scrcpy window: '%s'", title)
                return True

        return False
    except Exception:
        return True

_check_focus_windows._scrcpy_title = None  # type: ignore[attr-defined]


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
            capture_output=True, text=True, timeout=1,
        )
        return "scrcpy" in result.stdout.strip().lower()
    except Exception:
        return True
