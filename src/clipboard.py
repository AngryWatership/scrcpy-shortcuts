"""
Clipboard bridge — syncs PC clipboard to Android (one direction).

Polls the PC clipboard at a configurable interval and pushes changes
to the Android device via ADB. Opt-in via config flag.

On Windows, uses ctypes Win32 API directly (no extra dependencies).
On macOS, uses pbpaste. On Linux/WSL, tries pyperclip then xclip.
"""

from __future__ import annotations

import logging
import platform
import shutil
import subprocess
import threading

logger = logging.getLogger(__name__)


class ClipboardBridge:
    """Polls PC clipboard and pushes changes to Android via ADB."""

    def __init__(self, device_serial: str, poll_interval_ms: int = 500):
        self._device_serial = device_serial
        self._poll_interval = poll_interval_ms / 1000.0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_content: str = ""
        self._reader = _build_clipboard_reader()

    def start(self) -> None:
        """Start clipboard polling in background."""
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop, daemon=True, name="clipboard-bridge"
        )
        self._thread.start()
        logger.info(
            "Clipboard bridge started (poll every %dms)",
            int(self._poll_interval * 1000),
        )

    def stop(self) -> None:
        """Stop polling."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None
        logger.info("Clipboard bridge stopped")

    def _poll_loop(self) -> None:
        """Main polling loop."""
        while not self._stop_event.is_set():
            self._stop_event.wait(self._poll_interval)
            if self._stop_event.is_set():
                break
            try:
                content = self._reader()
                if content and content != self._last_content:
                    self._last_content = content
                    self._push_to_android(content)
            except Exception as e:
                logger.debug("Clipboard poll error: %s", e)

    def _push_to_android(self, content: str) -> None:
        """Push clipboard content to Android device."""
        adb = shutil.which("adb") or shutil.which("adb.exe")
        if not adb:
            return

        # Escape single quotes for shell
        escaped = content.replace("'", "'\\''")

        # Use am broadcast approach (works with Clipper app on Android 10+)
        result = subprocess.run(
            [
                adb,
                "-s",
                self._device_serial,
                "shell",
                f"am broadcast -a clipper.set -e text '{escaped}'",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_subprocess_creation_flags(),
        )

        if result.returncode == 0:
            preview = content[:50] + ("..." if len(content) > 50 else "")
            logger.debug("Clipboard pushed to Android: %s", preview)
        else:
            logger.debug("Clipboard push failed: %s", result.stderr.strip())


# ── Clipboard readers (per-platform) ─────────────────────────────────


def _build_clipboard_reader():
    """Return a callable that reads text from the system clipboard."""
    system = platform.system()

    if system == "Windows":
        return _read_clipboard_windows
    elif system == "Darwin":
        return _read_clipboard_macos
    else:
        return _read_clipboard_linux


def _read_clipboard_windows() -> str:
    """Read clipboard on Windows using ctypes Win32 API.

    Uses proper GlobalLock/GlobalUnlock to safely read clipboard memory.
    """
    import ctypes
    import ctypes.wintypes

    CF_UNICODETEXT = 13

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    # Set return types for safety
    kernel32.GlobalLock.argtypes = [ctypes.wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = ctypes.wintypes.BOOL

    if not user32.OpenClipboard(0):
        return ""

    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""

        locked = kernel32.GlobalLock(handle)
        if not locked:
            return ""

        try:
            return ctypes.wstring_at(locked)  # type: ignore[arg-type]
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def _read_clipboard_macos() -> str:
    """Read clipboard on macOS using pbpaste."""
    try:
        result = subprocess.run(
            ["pbpaste"], capture_output=True, text=True, timeout=2
        )
        return result.stdout
    except Exception:
        return ""


def _read_clipboard_linux() -> str:
    """Read clipboard on Linux using xclip or xsel.

    On WSL, falls back to powershell.exe Get-Clipboard.
    """
    # Try xclip
    try:
        result = subprocess.run(
            ["xclip", "-selection", "clipboard", "-o"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if result.returncode == 0:
            return result.stdout
    except FileNotFoundError:
        pass

    # Try xsel
    try:
        result = subprocess.run(
            ["xsel", "--clipboard", "--output"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if result.returncode == 0:
            return result.stdout
    except FileNotFoundError:
        pass

    # WSL fallback: powershell.exe Get-Clipboard
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", "Get-Clipboard"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except FileNotFoundError:
        pass

    return ""


# ── Helpers ──────────────────────────────────────────────────────────


def _subprocess_creation_flags() -> int:
    """Return CREATE_NO_WINDOW on Windows to suppress console popups."""
    if platform.system() == "Windows":
        return 0x08000000  # CREATE_NO_WINDOW
    return 0
