"""
Process manager — launches and monitors the scrcpy child process.

Passes through user flags, forwards stdout/stderr, and signals when
scrcpy exits so the main loop can shut down cleanly.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
from typing import Callable

logger = logging.getLogger(__name__)

# Default flags for --mirror mode
MIRROR_DEFAULTS = [
    "--video-codec=h265",
    "--max-fps=60",
    "--max-size=1920",
    "--no-audio",  # audio forwarding can destabilise USB connections
]


class ProcessManagerError(Exception):
    """Raised when scrcpy cannot be started."""


class ProcessManager:
    """Manages the scrcpy child process lifecycle."""

    def __init__(
        self,
        mirror: bool = False,
        no_video: bool = True,
        extra_args: list[str] | None = None,
        on_exit: Callable[[], None] | None = None,
    ):
        self._mirror = mirror
        self._no_video = no_video
        self._extra_args = extra_args or []
        self._on_exit = on_exit
        self._proc: subprocess.Popen | None = None
        self._monitor_thread: threading.Thread | None = None

    def start(self) -> None:
        """Launch scrcpy as a child process."""
        scrcpy = shutil.which("scrcpy") or shutil.which("scrcpy.exe")
        if not scrcpy:
            raise ProcessManagerError(
                "scrcpy not found on PATH. Install scrcpy and ensure it is "
                "accessible from your terminal.\n"
                "  → https://github.com/Genymobile/scrcpy\n"
                "  On WSL, you can alias the Windows scrcpy.exe — see docs/WSL.md"
            )

        cmd = [scrcpy]

        if self._no_video and not self._mirror:
            cmd.extend(["--no-video", "--no-audio"])
        elif self._mirror:
            cmd.extend(MIRROR_DEFAULTS)

        cmd.extend(self._extra_args)

        logger.info("Starting scrcpy: %s", " ".join(cmd))

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=None,  # inherit — forward to terminal
                stderr=None,  # inherit — forward to terminal
            )
        except OSError as e:
            raise ProcessManagerError(f"Failed to start scrcpy: {e}") from e

        # Monitor in background
        self._monitor_thread = threading.Thread(
            target=self._monitor, daemon=True, name="scrcpy-monitor"
        )
        self._monitor_thread.start()

    def stop(self) -> None:
        """Terminate scrcpy if running."""
        if self._proc and self._proc.poll() is None:
            logger.info("Stopping scrcpy...")
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
        self._proc = None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _monitor(self) -> None:
        """Wait for scrcpy to exit, then fire the callback."""
        assert self._proc is not None
        returncode = self._proc.wait()
        if returncode == 0:
            logger.info("scrcpy exited normally")
        else:
            logger.warning("scrcpy exited with code %d", returncode)
        if self._on_exit:
            self._on_exit()
