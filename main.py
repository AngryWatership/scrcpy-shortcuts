#!/usr/bin/env python3
"""
scrcpy-shortcuts — main entry point.

Parses CLI arguments, sets up logging, and wires together all components:
process manager, ADB dispatcher, shortcut engine, and clipboard bridge.
"""

from __future__ import annotations

import argparse
import logging
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path

from src.clipboard import ClipboardBridge
from src.dispatcher import ADBDispatcher, ADBError
from src.engine import ShortcutEngine
from src.process_manager import ProcessManager, ProcessManagerError
from src.schema import ConfigError, load_config

logger = logging.getLogger("scrcpy-shortcuts")

# Event used to coordinate clean shutdown
shutdown_event = threading.Event()


def main() -> int:
    args = parse_args()
    setup_logging(verbose=args.verbose, quiet=args.quiet)

    config_path = Path(args.config)

    # ── Validate config before starting anything ──
    try:
        config = load_config(config_path)
    except ConfigError as e:
        logger.error("Configuration error:\n%s", e)
        return 1

    logger.info("Loaded %d shortcuts from %s", len(config.shortcuts), config_path)

    # ── Restart ADB to clear stale connections ──
    # This prevents "failed to read copy response: EOF" errors
    # that occur when ADB has a stale connection from a previous session.
    _restart_adb_server()

    # ── Connect to device ──
    dispatcher = ADBDispatcher(
        device_serial=args.device,
        screenshot_dir=Path("screenshots"),
    )
    try:
        dispatcher.connect()
    except ADBError as e:
        logger.error("%s", e)
        return 1

    # ── Set up shutdown coordination ──
    def on_scrcpy_exit() -> None:
        if args.no_scrcpy:
            return  # not relevant
        logger.warning(
            "scrcpy exited. Shortcuts are still active (ADB-only mode). "
            "Press Ctrl+C to quit."
        )
        # Don't shut down — keep shortcuts running without scrcpy

    def signal_handler(sig: int, frame: object) -> None:
        logger.info("Received signal %d — shutting down", sig)
        shutdown_event.set()

    signal.signal(signal.SIGINT, signal_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, signal_handler)

    # ── Start scrcpy (unless --no-scrcpy) ──
    process_mgr: ProcessManager | None = None
    if not args.no_scrcpy:
        process_mgr = ProcessManager(
            mirror=args.mirror,
            no_video=not args.mirror,
            extra_args=config.app_config.scrcpy_args,
            on_exit=on_scrcpy_exit,
        )
        try:
            process_mgr.start()
        except ProcessManagerError as e:
            logger.warning("%s", e)
            logger.warning(
                "Continuing without scrcpy — shortcuts will fire via ADB only. "
                "Launch scrcpy separately if you need screen mirroring."
            )
            process_mgr = None
    else:
        logger.info("Running without scrcpy (--no-scrcpy mode)")

    # ── Start shortcut engine ──
    engine = ShortcutEngine(config_path=config_path, dispatcher=dispatcher)
    try:
        engine.start()
    except ConfigError as e:
        logger.error("Configuration error:\n%s", e)
        if process_mgr:
            process_mgr.stop()
        dispatcher.disconnect()
        return 1

    # ── Start clipboard bridge (if enabled) ──
    clipboard: ClipboardBridge | None = None
    if config.app_config.clipboard_bridge:
        clipboard = ClipboardBridge(
            device_serial=dispatcher._device_serial or "",
            poll_interval_ms=config.app_config.clipboard_poll_ms,
        )
        clipboard.start()

    # ── Main loop — wait for shutdown signal ──
    mode_desc = "ADB-only" if args.no_scrcpy else ("mirror" if args.mirror else "no-video")
    logger.info("Ready. Shortcuts are active (%s mode). Press Ctrl+C to quit.", mode_desc)

    try:
        while not shutdown_event.is_set():
            shutdown_event.wait(timeout=0.5)
    except KeyboardInterrupt:
        pass

    # ── Clean shutdown ──
    logger.info("Shutting down...")
    if clipboard:
        clipboard.stop()
    engine.stop()
    if process_mgr:
        process_mgr.stop()
    dispatcher.disconnect()

    logger.info("Done.")
    return 0


def _restart_adb_server() -> None:
    """Kill and restart the ADB server to clear stale connections.

    This fixes the common "failed to read copy response: EOF" error
    that happens when scrcpy tries to push its server JAR after a
    previous ADB session left a stale USB connection.
    """
    adb = shutil.which("adb") or shutil.which("adb.exe")
    if not adb:
        return

    import platform
    flags = 0x08000000 if platform.system() == "Windows" else 0  # CREATE_NO_WINDOW

    logger.info("Restarting ADB server...")
    try:
        subprocess.run(
            [adb, "kill-server"],
            capture_output=True, timeout=5, creationflags=flags,
        )
        subprocess.run(
            [adb, "start-server"],
            capture_output=True, timeout=10, creationflags=flags,
        )
        logger.info("ADB server restarted")
    except Exception as e:
        logger.debug("ADB restart failed (non-fatal): %s", e)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="scrcpy-shortcuts",
        description="Keyboard shortcut engine for scrcpy",
    )
    parser.add_argument(
        "--config",
        default="shortcuts.yaml",
        help="Path to shortcuts YAML config (default: shortcuts.yaml)",
    )

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--mirror",
        action="store_true",
        help="Launch scrcpy with video mirroring (H.265, 60fps, 1920px)",
    )
    mode.add_argument(
        "--no-scrcpy",
        action="store_true",
        help="Don't launch scrcpy — send shortcuts via ADB only",
    )

    parser.add_argument(
        "--device",
        default=None,
        help="ADB device serial (if multiple devices connected)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Suppress info messages, show only warnings and errors",
    )
    return parser.parse_args()


def setup_logging(verbose: bool = False, quiet: bool = False) -> None:
    if verbose:
        level = logging.DEBUG
    elif quiet:
        level = logging.WARNING
    else:
        level = logging.INFO

    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)-5s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    # Suppress noisy third-party loggers
    logging.getLogger("pynput").setLevel(logging.WARNING)


if __name__ == "__main__":
    sys.exit(main())
