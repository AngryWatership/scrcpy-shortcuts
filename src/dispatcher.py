"""
ADB dispatcher — executes Android actions over a persistent ADB connection.

Maintains a persistent `adb shell` subprocess to avoid per-command handshake
overhead. Commands are serialised through the main thread; stdout is consumed
by a dedicated reader thread to prevent pipe buffer deadlocks.
"""

from __future__ import annotations

import logging
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .schema import ShortcutAction

logger = logging.getLogger(__name__)

# Swipe distance presets as fraction of screen axis
SWIPE_DISTANCE_FRACTIONS: dict[str, float] = {
    "short": 0.15,
    "medium": 0.35,
    "long": 0.60,
}

# On Windows, suppress console window popups for subprocess calls
_CREATION_FLAGS = 0x08000000 if platform.system() == "Windows" else 0  # CREATE_NO_WINDOW


class ADBError(Exception):
    """Raised when an ADB operation fails."""


class ADBDispatcher:
    """Persistent ADB connection for dispatching shortcut actions."""

    def __init__(self, device_serial: str | None = None, screenshot_dir: Path | None = None):
        self._device_serial = device_serial
        self._screenshot_dir = screenshot_dir or Path("screenshots")
        self._shell_proc: subprocess.Popen | None = None
        self._stdout_lines: list[str] = []
        self._stdout_lock = threading.Lock()
        self._reader_thread: threading.Thread | None = None
        self._screen_width: int = 0
        self._screen_height: int = 0
        self._connected = False

    # ── Lifecycle ───────────────────────────────────────────────────

    def connect(self) -> None:
        """Detect device, open persistent shell, query screen size."""
        self._detect_device()
        self._open_shell()
        self._query_screen_size()
        self._connected = True
        logger.info(
            "ADB connected to %s (screen: %dx%d)",
            self._device_serial,
            self._screen_width,
            self._screen_height,
        )

    def disconnect(self) -> None:
        """Close the persistent ADB shell."""
        if self._shell_proc and self._shell_proc.poll() is None:
            try:
                self._shell_proc.stdin.close()  # type: ignore[union-attr]
                self._shell_proc.terminate()
                self._shell_proc.wait(timeout=3)
            except Exception:
                self._shell_proc.kill()
        self._shell_proc = None
        self._connected = False
        logger.info("ADB disconnected")

    @property
    def connected(self) -> bool:
        return self._connected and self._shell_proc is not None and self._shell_proc.poll() is None

    def _ensure_connected(self) -> None:
        """Reconnect if the shell died."""
        if not self.connected:
            logger.warning("ADB shell died, reconnecting...")
            self.disconnect()
            self.connect()

    # ── Device detection ────────────────────────────────────────────

    def _detect_device(self) -> None:
        """Find or verify a connected Android device."""
        adb = _find_adb()
        result = subprocess.run(
            [adb, "devices"], capture_output=True, text=True, timeout=10,
            creationflags=_CREATION_FLAGS,
        )
        lines = [
            l.strip()
            for l in result.stdout.strip().splitlines()[1:]  # skip header
            if l.strip() and "\tdevice" in l
        ]

        if not lines:
            raise ADBError(
                "No Android device found. Ensure:\n"
                "  1. USB debugging is enabled on the device\n"
                "  2. The device is connected via USB\n"
                "  3. You have authorised this PC on the device"
            )

        serials = [l.split("\t")[0] for l in lines]

        if self._device_serial:
            if self._device_serial not in serials:
                raise ADBError(
                    f"Requested device '{self._device_serial}' not found. "
                    f"Available: {', '.join(serials)}"
                )
        elif len(serials) == 1:
            self._device_serial = serials[0]
        else:
            # Multiple devices — pick first and warn
            self._device_serial = serials[0]
            logger.warning(
                "Multiple devices found: %s. Using %s. "
                "Specify with --device to override.",
                ", ".join(serials),
                self._device_serial,
            )

        logger.info("Using device: %s", self._device_serial)

    # ── Persistent shell ────────────────────────────────────────────

    def _open_shell(self) -> None:
        """Open a persistent adb shell subprocess."""
        adb = _find_adb()
        cmd = [adb]
        if self._device_serial:
            cmd.extend(["-s", self._device_serial])
        cmd.append("shell")
        self._shell_proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,  # line buffered
            creationflags=_CREATION_FLAGS,
        )

        # Start stdout reader thread to prevent buffer deadlock
        self._reader_thread = threading.Thread(
            target=self._read_stdout, daemon=True, name="adb-stdout-reader"
        )
        self._reader_thread.start()

    def _read_stdout(self) -> None:
        """Continuously read stdout to prevent pipe buffer filling."""
        assert self._shell_proc and self._shell_proc.stdout
        try:
            for line in self._shell_proc.stdout:
                with self._stdout_lock:
                    self._stdout_lines.append(line.rstrip("\n"))
                    # Keep only last 100 lines to limit memory
                    if len(self._stdout_lines) > 100:
                        self._stdout_lines = self._stdout_lines[-50:]
        except (ValueError, OSError):
            pass  # pipe closed

    def _shell_exec(self, command: str) -> None:
        """Write a command to the persistent adb shell's stdin."""
        self._ensure_connected()
        assert self._shell_proc and self._shell_proc.stdin
        try:
            self._shell_proc.stdin.write(command + "\n")
            self._shell_proc.stdin.flush()
            logger.debug("ADB shell: %s", command)
        except (BrokenPipeError, OSError) as e:
            logger.error("ADB shell write failed: %s", e)
            self._connected = False
            raise ADBError(f"ADB connection lost: {e}") from e

    # ── Screen size ─────────────────────────────────────────────────

    def _query_screen_size(self) -> None:
        """Get device screen dimensions via wm size."""
        adb = _find_adb()
        cmd = [adb]
        if self._device_serial:
            cmd.extend(["-s", self._device_serial])
        cmd.extend(["shell", "wm", "size"])
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_CREATION_FLAGS,
        )
        # Output: "Physical size: 1080x2340" or "Override size: ..."
        match = re.search(r"(\d+)x(\d+)", result.stdout)
        if match:
            self._screen_width = int(match.group(1))
            self._screen_height = int(match.group(2))
        else:
            logger.warning("Could not determine screen size, defaulting to 1080x1920")
            self._screen_width = 1080
            self._screen_height = 1920

    # ── Action dispatch ─────────────────────────────────────────────

    def dispatch(self, action: ShortcutAction) -> None:
        """Execute a shortcut action on the device."""
        handler = getattr(self, f"_action_{action.action}", None)
        if handler is None:
            logger.error("Unknown action type: %s", action.action)
            return
        try:
            handler(action.params)
        except ADBError:
            raise
        except Exception as e:
            logger.error("Error executing %s: %s", action.action, e)

    def _action_keyevent(self, params: dict[str, Any]) -> None:
        code = str(params["code"]).upper()
        # Prepend KEYCODE_ if not already present
        if not code.startswith("KEYCODE_"):
            code = f"KEYCODE_{code}"
        self._shell_exec(f"input keyevent {code}")

    def _action_app(self, params: dict[str, Any]) -> None:
        package = str(params["package"])
        self._shell_exec(f"monkey -p {package} -c android.intent.category.LAUNCHER 1")

    def _action_volume(self, params: dict[str, Any]) -> None:
        direction = str(params["direction"]).lower()
        code = "KEYCODE_VOLUME_UP" if direction == "up" else "KEYCODE_VOLUME_DOWN"
        self._shell_exec(f"input keyevent {code}")

    def _action_screenshot(self, params: dict[str, Any]) -> None:
        """Capture screenshot and pull to PC. Uses a separate adb call (not persistent shell)."""
        save_to = Path(params.get("save_to", str(self._screenshot_dir)))
        save_to = Path(os.path.expanduser(str(save_to)))
        save_to.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        remote_path = f"/sdcard/screenshot_{timestamp}.png"
        local_path = save_to / f"screenshot_{timestamp}.png"

        adb = _find_adb()
        serial_args = ["-s", self._device_serial] if self._device_serial else []

        # Capture on device
        subprocess.run(
            [adb, *serial_args, "shell", "screencap", "-p", remote_path],
            capture_output=True,
            timeout=10,
            creationflags=_CREATION_FLAGS,
        )

        # Pull to PC
        result = subprocess.run(
            [adb, *serial_args, "pull", remote_path, str(local_path)],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=_CREATION_FLAGS,
        )

        # Clean up remote file
        subprocess.run(
            [adb, *serial_args, "shell", "rm", remote_path],
            capture_output=True,
            timeout=5,
            creationflags=_CREATION_FLAGS,
        )

        if result.returncode == 0:
            logger.info("Screenshot saved: %s", local_path)
        else:
            logger.error("Screenshot pull failed: %s", result.stderr.strip())

    def _action_swipe(self, params: dict[str, Any]) -> None:
        if "direction" in params:
            direction = str(params["direction"]).lower()
            distance_name = str(params.get("distance", "medium")).lower()
            fraction = SWIPE_DISTANCE_FRACTIONS.get(distance_name, 0.35)

            cx = self._screen_width // 2
            cy = self._screen_height // 2

            dx = int(self._screen_width * fraction)
            dy = int(self._screen_height * fraction)

            coords = {
                "left": (cx + dx // 2, cy, cx - dx // 2, cy),
                "right": (cx - dx // 2, cy, cx + dx // 2, cy),
                "up": (cx, cy + dy // 2, cx, cy - dy // 2),
                "down": (cx, cy - dy // 2, cx, cy + dy // 2),
            }
            from_x, from_y, to_x, to_y = coords[direction]
            duration = 300
        else:
            from_x = int(params["from_x"])
            from_y = int(params["from_y"])
            to_x = int(params["to_x"])
            to_y = int(params["to_y"])
            duration = int(params.get("duration_ms", 300))

        # Use direct adb call instead of persistent shell — input swipe
        # doesn't work reliably through persistent stdin on some devices
        adb = _find_adb()
        cmd = [adb]
        if self._device_serial:
            cmd.extend(["-s", self._device_serial])
        cmd.extend(["shell", "input", "swipe",
                     str(from_x), str(from_y), str(to_x), str(to_y), str(duration)])
        logger.debug("Swipe: %s", " ".join(cmd))
        subprocess.run(cmd, capture_output=True, timeout=10, creationflags=_CREATION_FLAGS)

    def _action_text(self, params: dict[str, Any]) -> None:
        value = str(params["value"])
        # adb shell input text requires spaces to be replaced with %s
        escaped = value.replace(" ", "%s")
        # Escape shell-special characters
        escaped = escaped.replace("'", "\\'").replace('"', '\\"')
        self._shell_exec(f"input text '{escaped}'")

    def _action_shell(self, params: dict[str, Any]) -> None:
        cmd = str(params["cmd"])
        self._shell_exec(cmd)

    def _action_chain(self, params: dict[str, Any]) -> None:
        """Execute a sequence of actions with optional delays between them."""
        import time
        steps = params["steps"]
        for step in steps:
            if "delay" in step:
                ms = int(step["delay"])
                time.sleep(ms / 1000.0)
            elif "action" in step:
                inner = ShortcutAction(
                    action=str(step["action"]).lower(),
                    params={k: v for k, v in step.items() if k != "action"},
                    raw_combo="(chain step)",
                )
                self.dispatch(inner)


# ── Helpers ─────────────────────────────────────────────────────────


def _find_adb() -> str:
    """Find the adb binary on PATH.

    On WSL, also checks for adb.exe (Windows ADB accessible from WSL).
    """
    adb = shutil.which("adb")
    if adb:
        return adb
    # WSL: try adb.exe (Windows binary)
    adb_exe = shutil.which("adb.exe")
    if adb_exe:
        return adb_exe
    raise ADBError(
        "adb not found on PATH. Install Android platform-tools and ensure "
        "adb is accessible from your terminal.\n"
        "  On WSL, you can also use the Windows adb.exe — see docs/WSL.md"
    )
