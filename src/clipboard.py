"""
Clipboard bridge — syncs PC clipboard to Android (one direction).

Polls the PC clipboard at a configurable interval and pushes changes
to the Android device via ADB. Opt-in via config flag.
"""

from __future__ import annotations

import logging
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

    def start(self) -> None:
        """Start clipboard polling in background."""
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop, daemon=True, name="clipboard-bridge"
        )
        self._thread.start()
        logger.info("Clipboard bridge started (poll every %dms)", int(self._poll_interval * 1000))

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
                content = self._read_pc_clipboard()
                if content and content != self._last_content:
                    self._last_content = content
                    self._push_to_android(content)
            except Exception as e:
                logger.debug("Clipboard poll error: %s", e)

    @staticmethod
    def _read_pc_clipboard() -> str:
        """Read text from the PC clipboard (cross-platform)."""
        try:
            # Try pyperclip first if available
            import pyperclip  # type: ignore[import-not-found]

            return pyperclip.paste()
        except ImportError:
            pass

        # Fallback: platform-specific
        import platform

        system = platform.system()
        try:
            if system == "Darwin":
                result = subprocess.run(
                    ["pbpaste"], capture_output=True, text=True, timeout=2
                )
                return result.stdout
            elif system == "Linux":
                result = subprocess.run(
                    ["xclip", "-selection", "clipboard", "-o"],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                return result.stdout
            elif system == "Windows":
                import ctypes

                CF_UNICODETEXT = 13
                user32 = ctypes.windll.user32  # type: ignore[attr-defined]
                kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
                if user32.OpenClipboard(0):
                    try:
                        handle = user32.GetClipboardData(CF_UNICODETEXT)
                        if handle:
                            data = ctypes.c_wchar_p(handle)
                            return data.value or ""
                    finally:
                        user32.CloseClipboard()
        except Exception:
            pass
        return ""

    def _push_to_android(self, content: str) -> None:
        """Push clipboard content to Android device."""
        adb = shutil.which("adb")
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
        )

        if result.returncode == 0:
            preview = content[:50] + ("..." if len(content) > 50 else "")
            logger.debug("Clipboard pushed to Android: %s", preview)
        else:
            logger.debug("Clipboard push failed: %s", result.stderr.strip())
