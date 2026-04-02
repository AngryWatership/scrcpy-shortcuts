"""
Shortcut engine — matches key combos against the loaded config and
dispatches actions.

Also handles hot-reload of the config file via a file watcher.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from .dispatcher import ADBDispatcher
from .interceptor import EventInterceptor
from .schema import ConfigError, LoadedConfig, ShortcutAction, load_config

logger = logging.getLogger(__name__)

# Minimum interval between reloads to avoid thrashing (seconds)
RELOAD_DEBOUNCE_S = 1.0


class ShortcutEngine:
    """Core engine: loads config, listens for keys, dispatches actions."""

    def __init__(self, config_path: Path, dispatcher: ADBDispatcher):
        self._config_path = config_path
        self._dispatcher = dispatcher
        self._config: LoadedConfig | None = None
        self._interceptor: EventInterceptor | None = None
        self._watcher_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_mtime: float = 0.0

    def start(self) -> None:
        """Load config and start listening for keyboard events."""
        self._load_config()

        self._interceptor = EventInterceptor(on_combo=self._on_combo)
        self._interceptor.start()

        # Start file watcher for hot-reload
        self._stop_event.clear()
        self._watcher_thread = threading.Thread(
            target=self._watch_config, daemon=True, name="config-watcher"
        )
        self._watcher_thread.start()

        logger.info("Shortcut engine started with %d shortcuts", len(self._config.shortcuts) if self._config else 0)

    def stop(self) -> None:
        """Stop listening and watching."""
        self._stop_event.set()
        if self._interceptor:
            self._interceptor.stop()
            self._interceptor = None
        logger.info("Shortcut engine stopped")

    def _load_config(self) -> None:
        """Load or reload the config file."""
        try:
            config = load_config(self._config_path)
            old_shortcuts = self._config.shortcuts if self._config else {}
            self._config = config
            self._last_mtime = self._config_path.stat().st_mtime

            # Log changes on reload
            if old_shortcuts:
                self._log_config_diff(old_shortcuts, config.shortcuts)

        except ConfigError as e:
            if self._config is None:
                # First load — fatal
                raise
            else:
                # Reload — keep old config
                logger.error("Config reload failed (keeping previous config): %s", e)

    def _on_combo(self, combo: str) -> None:
        """Called by the interceptor when a key combo is pressed."""
        if self._config is None:
            return

        action = self._config.shortcuts.get(combo)
        if action is None:
            logger.debug("No shortcut for combo: %s", combo)
            return

        logger.info("Firing: %s → %s %s", combo, action.action, action.params)
        try:
            self._dispatcher.dispatch(action)
        except Exception as e:
            logger.error("Dispatch failed for %s: %s", combo, e)

    # ── Config hot-reload ───────────────────────────────────────────

    def _watch_config(self) -> None:
        """Poll the config file for changes and reload when modified."""
        while not self._stop_event.is_set():
            self._stop_event.wait(RELOAD_DEBOUNCE_S)
            if self._stop_event.is_set():
                break
            try:
                current_mtime = self._config_path.stat().st_mtime
                if current_mtime > self._last_mtime:
                    logger.info("Config file changed, reloading...")
                    self._load_config()
            except FileNotFoundError:
                logger.warning("Config file disappeared: %s", self._config_path)
            except Exception as e:
                logger.error("Error checking config file: %s", e)

    @staticmethod
    def _log_config_diff(
        old: dict[str, ShortcutAction],
        new: dict[str, ShortcutAction],
    ) -> None:
        """Log what changed between two shortcut maps."""
        old_keys = set(old.keys())
        new_keys = set(new.keys())

        added = new_keys - old_keys
        removed = old_keys - new_keys
        maybe_changed = old_keys & new_keys

        changed = {
            k for k in maybe_changed
            if old[k].action != new[k].action or old[k].params != new[k].params
        }

        if added:
            for k in sorted(added):
                logger.info("  + added: %s → %s", k, new[k].action)
        if removed:
            for k in sorted(removed):
                logger.info("  - removed: %s", k)
        if changed:
            for k in sorted(changed):
                logger.info("  ~ changed: %s → %s", k, new[k].action)
        if not added and not removed and not changed:
            logger.info("  (no changes)")
