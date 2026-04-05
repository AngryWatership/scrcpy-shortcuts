#!/usr/bin/env python3
"""
scrcpy-shortcuts — main entry point.

Parses CLI arguments, sets up logging, and wires together all components:
process manager, ADB dispatcher, shortcut engine, and clipboard bridge.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from pathlib import Path

from src.clipboard import ClipboardBridge
from src.dispatcher import ADBDispatcher, ADBError
from src.engine import ShortcutEngine
from src.overlay import DragOverlay
from src.process_manager import ProcessManager, ProcessManagerError
from src.schema import ConfigError, load_config

logger = logging.getLogger("scrcpy-shortcuts")

shutdown_event = threading.Event()


def main() -> int:
    args = parse_args()
    setup_logging(verbose=args.verbose, quiet=args.quiet)

    config_path = Path(args.config)

    # ── Validate config ──
    try:
        config = load_config(config_path)
    except ConfigError as e:
        logger.error("Configuration error:\n%s", e)
        return 1

    logger.info("Loaded %d shortcuts from %s", len(config.shortcuts), config_path)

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

    # ── Shutdown coordination ──
    def on_scrcpy_exit() -> None:
        logger.info("scrcpy exited — shutting down")
        shutdown_event.set()

    def signal_handler(sig: int, frame: object) -> None:
        logger.info("Shutting down...")
        shutdown_event.set()

    signal.signal(signal.SIGINT, signal_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, signal_handler)

    # ── Start scrcpy ──
    process_mgr = ProcessManager(
        mirror=args.mirror,
        no_video=not args.mirror,
        extra_args=config.app_config.scrcpy_args,
        on_exit=on_scrcpy_exit,
    )
    try:
        process_mgr.start()
    except ProcessManagerError as e:
        logger.error("%s", e)
        dispatcher.disconnect()
        return 1

    # ── Drag overlay (mirror + borderless only) ──
    overlay: DragOverlay | None = None
    if args.mirror:
        overlay = DragOverlay()
        overlay.start()

    # ── Start shortcut engine ──
    engine = ShortcutEngine(config_path=config_path, dispatcher=dispatcher)
    try:
        engine.start()
    except ConfigError as e:
        logger.error("Configuration error:\n%s", e)
        process_mgr.stop()
        dispatcher.disconnect()
        return 1

    # ── Clipboard bridge (if enabled) ──
    clipboard: ClipboardBridge | None = None
    if config.app_config.clipboard_bridge:
        clipboard = ClipboardBridge(
            device_serial=dispatcher._device_serial or "",
            poll_interval_ms=config.app_config.clipboard_poll_ms,
        )
        clipboard.start()

    # ── Main loop ──
    mode = "mirror" if args.mirror else "no-video"
    logger.info("Ready. Shortcuts active (%s). Press Ctrl+C to quit.", mode)

    try:
        while not shutdown_event.is_set():
            shutdown_event.wait(timeout=0.5)
    except KeyboardInterrupt:
        pass

    # ── Shutdown ──
    logger.info("Shutting down...")
    if overlay:
        overlay.stop()
    if clipboard:
        clipboard.stop()
    engine.stop()
    process_mgr.stop()
    dispatcher.disconnect()

    logger.info("Done.")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="scrcpy-shortcuts",
        description="Keyboard shortcut engine for scrcpy",
    )
    parser.add_argument(
        "--config", default="shortcuts.yaml",
        help="Path to shortcuts YAML config (default: shortcuts.yaml)",
    )
    parser.add_argument(
        "--mirror", action="store_true",
        help="Launch scrcpy with video mirroring (H.265, 60fps, 1920px)",
    )
    parser.add_argument(
        "--device", default=None,
        help="ADB device serial (if multiple devices connected)",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--quiet", "-q", action="store_true",
        help="Suppress info messages, show only warnings and errors",
    )
    return parser.parse_args()


def setup_logging(verbose: bool = False, quiet: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.WARNING if quiet else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)-5s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("pynput").setLevel(logging.WARNING)


if __name__ == "__main__":
    sys.exit(main())
