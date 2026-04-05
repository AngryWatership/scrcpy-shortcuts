"""
Schema validation and config loading for shortcuts.yaml.

Loads the YAML config, validates it against the expected schema,
and compiles shortcuts into an internal lookup map.
"""

from __future__ import annotations

import logging
import re
import string
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# ── Action definitions ──────────────────────────────────────────────

VALID_ACTIONS = {"keyevent", "app", "volume", "screenshot", "swipe", "text", "shell", "chain"}

REQUIRED_PARAMS: dict[str, list[str]] = {
    "keyevent": ["code"],
    "app": ["package"],
    "volume": ["direction"],
    "screenshot": [],
    "swipe": [],  # either 'direction' or coordinate set — validated separately
    "text": ["value"],
    "shell": ["cmd"],
    "chain": ["steps"],
}

VALID_VOLUME_DIRECTIONS = {"up", "down"}
VALID_SWIPE_DIRECTIONS = {"left", "right", "up", "down"}
VALID_SWIPE_DISTANCES = {"short", "medium", "long"}

# Characters that adb shell input text can't handle reliably
TEXT_UNSAFE_CHARS = set(" '\"\\`|&;$(){}[]<>!#~") | {c for c in string.whitespace if c != " "}

# ── scrcpy built-in shortcuts (v2.x) ───────────────────────────────

SCRCPY_BUILTINS: dict[str, str] = {
    "ctrl+h": "Home",
    "ctrl+b": "Back",
    "ctrl+backspace": "Back",
    "ctrl+n": "Notifications",
    "ctrl+p": "Power",
    "ctrl+s": "Settings",
    "ctrl+m": "Mute",
    "ctrl+up": "Volume up",
    "ctrl+down": "Volume down",
    "ctrl+z": "Rotate",
    "ctrl+f": "Toggle fullscreen",
    "ctrl+x": "Resize to fit",
}

# ── Modifier normalisation ──────────────────────────────────────────

MODIFIER_ALIASES: dict[str, str] = {
    "cmd": "meta",
    "command": "meta",
    "win": "meta",
    "super": "meta",
    "control": "ctrl",
    "option": "alt",
}

MODIFIER_ORDER = ("ctrl", "shift", "alt", "meta")


def normalise_combo(raw: str) -> str:
    """Normalise a key combo string into a canonical form.

    Example: 'Shift+Ctrl+H' → 'ctrl+shift+h'
    """
    parts = [p.strip().lower() for p in raw.split("+")]
    modifiers: list[str] = []
    key_parts: list[str] = []

    for part in parts:
        normalised = MODIFIER_ALIASES.get(part, part)
        if normalised in MODIFIER_ORDER:
            if normalised not in modifiers:
                modifiers.append(normalised)
        else:
            key_parts.append(part)

    # Sort modifiers in canonical order
    modifiers.sort(key=lambda m: MODIFIER_ORDER.index(m))

    if not key_parts:
        raise ConfigError(f"Key combo '{raw}' has no non-modifier key")

    return "+".join(modifiers + key_parts)


# ── Data classes ────────────────────────────────────────────────────


@dataclass
class ShortcutAction:
    """A single parsed shortcut action."""

    action: str
    params: dict[str, Any]
    raw_combo: str  # original string from YAML for error messages


@dataclass
class AppConfig:
    """Global config section."""

    clipboard_bridge: bool = False
    clipboard_poll_ms: int = 500
    warn_on_scrcpy_conflicts: bool = True
    scrcpy_args: list[str] = field(default_factory=list)


@dataclass
class LoadedConfig:
    """Complete loaded and validated config."""

    app_config: AppConfig
    shortcuts: dict[str, ShortcutAction]  # normalised combo → action


# ── Errors ──────────────────────────────────────────────────────────


class ConfigError(Exception):
    """Raised when the config file has a validation error."""


# ── Loading ─────────────────────────────────────────────────────────


def load_config(path: Path) -> LoadedConfig:
    """Load and validate a shortcuts.yaml file.

    Returns a LoadedConfig with the parsed app config and shortcut map.
    Raises ConfigError with a descriptive message on any validation failure.
    """
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"Cannot read config file: {e}") from e

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        raise ConfigError(f"YAML parse error in {path}:\n{e}") from e

    if not isinstance(data, dict):
        raise ConfigError(f"Config file must be a YAML mapping, got {type(data).__name__}")

    # ── Parse global config section ──
    app_config = _parse_app_config(data.get("config", {}))

    # ── Parse shortcuts section ──
    raw_shortcuts = data.get("shortcuts")
    if not raw_shortcuts:
        raise ConfigError("Config file must have a 'shortcuts' section with at least one shortcut")
    if not isinstance(raw_shortcuts, dict):
        raise ConfigError("'shortcuts' must be a YAML mapping")

    shortcuts: dict[str, ShortcutAction] = {}
    for raw_combo, action_def in raw_shortcuts.items():
        raw_combo_str = str(raw_combo)
        try:
            combo = normalise_combo(raw_combo_str)
        except ConfigError as e:
            raise ConfigError(f"Invalid key combo '{raw_combo_str}': {e}") from e

        if combo in shortcuts:
            raise ConfigError(
                f"Duplicate shortcut: '{raw_combo_str}' normalises to '{combo}' "
                f"which is already defined"
            )

        action = _parse_action(raw_combo_str, action_def)
        shortcuts[combo] = action

    # ── Warn on scrcpy conflicts ──
    if app_config.warn_on_scrcpy_conflicts:
        _warn_scrcpy_conflicts(shortcuts)

    logger.info("Loaded %d shortcuts from %s", len(shortcuts), path)
    return LoadedConfig(app_config=app_config, shortcuts=shortcuts)


def _parse_app_config(raw: Any) -> AppConfig:
    """Parse the global config section."""
    if raw is None:
        return AppConfig()
    if not isinstance(raw, dict):
        raise ConfigError("'config' section must be a YAML mapping")

    config = AppConfig()

    if "clipboard_bridge" in raw:
        val = raw["clipboard_bridge"]
        if not isinstance(val, bool):
            raise ConfigError(f"config.clipboard_bridge must be true/false, got: {val}")
        config.clipboard_bridge = val

    if "clipboard_poll_ms" in raw:
        val = raw["clipboard_poll_ms"]
        if not isinstance(val, int) or val < 100:
            raise ConfigError(f"config.clipboard_poll_ms must be an integer >= 100, got: {val}")
        config.clipboard_poll_ms = val

    if "warn_on_scrcpy_conflicts" in raw:
        val = raw["warn_on_scrcpy_conflicts"]
        if not isinstance(val, bool):
            raise ConfigError(f"config.warn_on_scrcpy_conflicts must be true/false, got: {val}")
        config.warn_on_scrcpy_conflicts = val

    if "scrcpy_args" in raw:
        val = raw["scrcpy_args"]
        if not isinstance(val, list):
            raise ConfigError(f"config.scrcpy_args must be a list, got: {type(val).__name__}")
        config.scrcpy_args = [str(a) for a in val]

    return config


def _parse_action(raw_combo: str, action_def: Any) -> ShortcutAction:
    """Parse and validate a single shortcut action definition."""
    if not isinstance(action_def, dict):
        raise ConfigError(
            f"Shortcut '{raw_combo}': action must be a mapping, got {type(action_def).__name__}"
        )

    action_type = action_def.get("action")
    if not action_type:
        raise ConfigError(f"Shortcut '{raw_combo}': missing 'action' field")
    action_type = str(action_type).lower()

    if action_type not in VALID_ACTIONS:
        raise ConfigError(
            f"Shortcut '{raw_combo}': unknown action '{action_type}'. "
            f"Valid actions: {', '.join(sorted(VALID_ACTIONS))}"
        )

    # Extract params (everything except 'action')
    params = {k: v for k, v in action_def.items() if k != "action"}

    # Check required params
    for required in REQUIRED_PARAMS[action_type]:
        if required not in params:
            raise ConfigError(
                f"Shortcut '{raw_combo}': action '{action_type}' requires '{required}'"
            )

    # Action-specific validation
    if action_type == "volume":
        direction = str(params["direction"]).lower()
        if direction not in VALID_VOLUME_DIRECTIONS:
            raise ConfigError(
                f"Shortcut '{raw_combo}': volume direction must be 'up' or 'down', got '{direction}'"
            )
        params["direction"] = direction

    elif action_type == "swipe":
        _validate_swipe(raw_combo, params)

    elif action_type == "text":
        value = str(params["value"])
        unsafe = TEXT_UNSAFE_CHARS & set(value)
        if unsafe:
            chars = ", ".join(repr(c) for c in sorted(unsafe))
            logger.warning(
                "Shortcut '%s': text value contains characters that ADB may not "
                "handle correctly: %s",
                raw_combo,
                chars,
            )

    elif action_type == "shell":
        logger.warning(
            "Shortcut '%s': 'shell' action runs arbitrary commands — use with care",
            raw_combo,
        )

    elif action_type == "chain":
        steps = params["steps"]
        if not isinstance(steps, list) or len(steps) == 0:
            raise ConfigError(
                f"Shortcut '{raw_combo}': chain 'steps' must be a non-empty list"
            )
        for i, step in enumerate(steps):
            if not isinstance(step, dict):
                raise ConfigError(
                    f"Shortcut '{raw_combo}': chain step {i + 1} must be a mapping"
                )
            if "delay" in step:
                val = step["delay"]
                if not isinstance(val, (int, float)) or val < 0:
                    raise ConfigError(
                        f"Shortcut '{raw_combo}': chain step {i + 1} delay must be >= 0 (ms)"
                    )
            elif "action" in step:
                # Validate the inner action (but not recursively — no nested chains)
                inner_type = str(step["action"]).lower()
                if inner_type == "chain":
                    raise ConfigError(
                        f"Shortcut '{raw_combo}': chain step {i + 1} cannot be another chain"
                    )
                if inner_type not in VALID_ACTIONS:
                    raise ConfigError(
                        f"Shortcut '{raw_combo}': chain step {i + 1} unknown action '{inner_type}'"
                    )
            else:
                raise ConfigError(
                    f"Shortcut '{raw_combo}': chain step {i + 1} must have 'action' or 'delay'"
                )

    return ShortcutAction(action=action_type, params=params, raw_combo=raw_combo)


def _validate_swipe(raw_combo: str, params: dict[str, Any]) -> None:
    """Validate swipe action params — either named direction or explicit coordinates."""
    has_direction = "direction" in params
    has_coords = any(k in params for k in ("from_x", "from_y", "to_x", "to_y"))

    if not has_direction and not has_coords:
        raise ConfigError(
            f"Shortcut '{raw_combo}': swipe needs either 'direction' or "
            f"coordinate params (from_x, from_y, to_x, to_y)"
        )

    if has_direction and has_coords:
        raise ConfigError(
            f"Shortcut '{raw_combo}': swipe cannot have both 'direction' and coordinate params"
        )

    if has_direction:
        direction = str(params["direction"]).lower()
        if direction not in VALID_SWIPE_DIRECTIONS:
            raise ConfigError(
                f"Shortcut '{raw_combo}': swipe direction must be one of "
                f"{VALID_SWIPE_DIRECTIONS}, got '{direction}'"
            )
        params["direction"] = direction

        distance = str(params.get("distance", "medium")).lower()
        if distance not in VALID_SWIPE_DISTANCES:
            raise ConfigError(
                f"Shortcut '{raw_combo}': swipe distance must be one of "
                f"{VALID_SWIPE_DISTANCES}, got '{distance}'"
            )
        params["distance"] = distance

    if has_coords:
        for coord in ("from_x", "from_y", "to_x", "to_y"):
            if coord not in params:
                raise ConfigError(
                    f"Shortcut '{raw_combo}': swipe with coordinates requires all of "
                    f"from_x, from_y, to_x, to_y"
                )
            val = params[coord]
            if not isinstance(val, (int, float)):
                raise ConfigError(
                    f"Shortcut '{raw_combo}': swipe {coord} must be a number, got '{val}'"
                )


def _warn_scrcpy_conflicts(shortcuts: dict[str, ShortcutAction]) -> None:
    """Warn about shortcuts that conflict with scrcpy built-ins."""
    for combo, action in shortcuts.items():
        if combo in SCRCPY_BUILTINS:
            scrcpy_action = SCRCPY_BUILTINS[combo]
            logger.warning(
                "Shortcut '%s' (%s) conflicts with scrcpy built-in: %s. "
                "Your shortcut takes precedence.",
                action.raw_combo,
                action.action,
                scrcpy_action,
            )
