"""
Event interceptor — captures keyboard events via pynput.

Only processes events when the scrcpy window is the active/focused window.
Focus detection is per-platform:
  - Windows: win32gui.GetForegroundWindow()
  - macOS: NSWorkspace.activeApplication()
  - Linux/X11: _NET_ACTIVE_WINDOW property
"""

from __future__ import annotations

import logging
import platform
import sys
from typing import Callable, Set

from pynput import keyboard
from pynput.keyboard import Key, KeyCode

logger = logging.getLogger(__name__)

# Modifier keys we track
MODIFIER_KEYS: dict[Key, str] = {
    Key.ctrl_l: "ctrl",
    Key.ctrl_r: "ctrl",
    Key.shift_l: "shift",
    Key.shift_r: "shift",
    Key.alt_l: "alt",
    Key.alt_r: "alt",
    Key.cmd_l: "meta",
    Key.cmd_r: "meta",
}

MODIFIER_ORDER = ("ctrl", "shift", "alt", "meta")


class EventInterceptor:
    """Captures keyboard events and fires a callback for key combos.

    Only active when the scrcpy window is focused.
    """

    def __init__(self, on_combo: Callable[[str], None]):
        """
        Args:
            on_combo: Called with normalised combo string (e.g. 'ctrl+shift+h')
                      when a key is pressed while scrcpy is focused.
        """
        self._on_combo = on_combo
        self._active_modifiers: Set[str] = set()
        self._listener: keyboard.Listener | None = None
        self._focus_checker = _build_focus_checker()

    def start(self) -> None:
        """Start listening for keyboard events."""
        self._listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
        )
        self._listener.daemon = True
        self._listener.start()
        logger.info("Keyboard interceptor started")

    def stop(self) -> None:
        """Stop the keyboard listener."""
        if self._listener:
            self._listener.stop()
            self._listener = None
        logger.info("Keyboard interceptor stopped")

    def _on_press(self, key: Key | KeyCode | None) -> None:
        if key is None:
            return

        # Track modifier state
        if key in MODIFIER_KEYS:
            self._active_modifiers.add(MODIFIER_KEYS[key])
            return

        # Only process if scrcpy is focused
        if not self._focus_checker():
            return

        # Build combo string
        key_name = self._key_to_string(key)
        if key_name is None:
            return

        modifiers = sorted(self._active_modifiers, key=lambda m: MODIFIER_ORDER.index(m))
        if not modifiers:
            # No modifiers — don't intercept plain keys
            return

        combo = "+".join(modifiers + [key_name])
        logger.debug("Key combo: %s", combo)
        self._on_combo(combo)

    def _on_release(self, key: Key | KeyCode | None) -> None:
        if key is None:
            return
        if key in MODIFIER_KEYS:
            self._active_modifiers.discard(MODIFIER_KEYS[key])

    @staticmethod
    def _key_to_string(key: Key | KeyCode | None) -> str | None:
        """Convert a pynput key to a normalised string name."""
        if key is None:
            return None

        if isinstance(key, KeyCode):
            if key.char:
                return key.char.lower()
            elif key.vk is not None:
                # Number keys and others without a char
                if 48 <= key.vk <= 57:  # 0-9
                    return str(key.vk - 48)
                if 96 <= key.vk <= 105:  # numpad 0-9
                    return str(key.vk - 96)
                return None
            return None

        if isinstance(key, Key):
            # Map pynput Key enum to our names
            name_map: dict[Key, str] = {
                Key.space: "space",
                Key.enter: "enter",
                Key.tab: "tab",
                Key.backspace: "backspace",
                Key.delete: "delete",
                Key.esc: "esc",
                Key.up: "up",
                Key.down: "down",
                Key.left: "left",
                Key.right: "right",
                Key.home: "home",
                Key.end: "end",
                Key.page_up: "pageup",
                Key.page_down: "pagedown",
                Key.f1: "f1",
                Key.f2: "f2",
                Key.f3: "f3",
                Key.f4: "f4",
                Key.f5: "f5",
                Key.f6: "f6",
                Key.f7: "f7",
                Key.f8: "f8",
                Key.f9: "f9",
                Key.f10: "f10",
                Key.f11: "f11",
                Key.f12: "f12",
                Key.insert: "insert",
            }
            return name_map.get(key)

        return None


# ── Focus detection (per-platform) ──────────────────────────────────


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
        logger.warning("Unknown OS '%s' — focus check disabled, all events pass through", system)
        return lambda: True


def _check_focus_windows() -> bool:
    """Check if scrcpy is focused on Windows."""
    try:
        import ctypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.lower()
        return "scrcpy" in title
    except Exception:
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
        import subprocess

        result = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowname"],
            capture_output=True,
            text=True,
            timeout=1,
        )
        title = result.stdout.strip().lower()
        return "scrcpy" in title
    except Exception:
        # xdotool not installed or X11 not available
        return True
