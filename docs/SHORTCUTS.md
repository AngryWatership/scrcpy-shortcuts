# Shortcuts reference

## Config file location

By default, the tool looks for `shortcuts.yaml` in the project root. Override with:

```bash
python main.py --config path/to/my-shortcuts.yaml
```

---

## Syntax

```yaml
shortcuts:
  <key combo>:
    action: <action type>
    <action-specific params>
```

Key combos are case-insensitive. Modifiers: `ctrl`, `shift`, `alt`, `meta` (Windows key / Cmd on Mac).

**Recommended: use `Alt+` instead of `Ctrl+`.** scrcpy forwards physical Ctrl keypresses to Android, which can trigger Android's native Ctrl menu. Alt does not have this problem. F-keys (F5, F6, etc.) also work with zero conflicts.

Shortcuts can also be written inline for simple actions:

```yaml
shortcuts:
  alt+h: { action: keyevent, code: HOME }
```

---

## Action types

### `keyevent` — send an Android key

```yaml
alt+h:
  action: keyevent
  code: HOME

alt+b:
  action: keyevent
  code: BACK

alt+shift+r:
  action: keyevent
  code: APP_SWITCH        # recents / task switcher
```

Common key codes:

| Code | Effect |
|------|--------|
| `HOME` | Home button |
| `BACK` | Back button |
| `APP_SWITCH` | Recents |
| `POWER` | Power toggle |
| `VOLUME_UP` | Volume up |
| `VOLUME_DOWN` | Volume down |
| `MUTE` | Mute toggle |
| `MEDIA_PLAY_PAUSE` | Play / pause |
| `MEDIA_NEXT` | Next track |
| `MEDIA_PREVIOUS` | Previous track |
| `NOTIFICATION` | Pull down notifications |
| `BRIGHTNESS_UP` | Brightness up |
| `BRIGHTNESS_DOWN` | Brightness down |

Full list: [Android KeyEvent constants](https://developer.android.com/reference/android/view/KeyEvent)

---

### `app` — launch an app by package name

```yaml
alt+1:
  action: app
  package: com.instagram.android

alt+2:
  action: app
  package: com.whatsapp

alt+3:
  action: app
  package: com.spotify.music
```

To find a package name: `adb shell pm list packages | grep <n>`

---

### `volume` — adjust volume (shorthand)

This is a convenience shorthand for `keyevent` with `VOLUME_UP` or `VOLUME_DOWN`. The two forms below are equivalent:

```yaml
# Using volume action
alt+up:
  action: volume
  direction: up

# Equivalent keyevent form
alt+up:
  action: keyevent
  code: VOLUME_UP
```

```yaml
alt+up:
  action: volume
  direction: up

alt+down:
  action: volume
  direction: down
```

---

### `screenshot` — capture and save to PC

```yaml
alt+shift+s:
  action: screenshot
  save_to: ~/Desktop    # optional, defaults to ./screenshots/
```

This runs `adb shell screencap` on the device and then `adb pull` to transfer the image to your PC. Files are saved with a timestamp filename.

---

### `swipe` — send a directional swipe gesture

Named directions are resolved relative to the device screen center. The device's screen dimensions are queried once at startup via `adb shell wm size`.

```yaml
alt+left:
  action: swipe
  direction: left       # left | right | up | down
  distance: medium      # short | medium | long (optional, default: medium)
```

Distance presets map to a percentage of the relevant screen axis:

| Preset | Distance |
|--------|----------|
| `short` | 15% of screen width/height |
| `medium` | 35% of screen width/height |
| `long` | 60% of screen width/height |

For precise control, use explicit coordinates:

```yaml
alt+shift+left:
  action: swipe
  from_x: 900
  from_y: 1000
  to_x: 100
  to_y: 1000
  duration_ms: 300
```

---

### `text` — type a string

```yaml
alt+shift+e:
  action: text
  value: "example@email.com"
```

Useful for typing fixed strings like email addresses.

**Limitations:** `adb shell input text` does not reliably handle spaces, quotes, backslashes, or most non-ASCII characters. The tool will warn at config load time if your text value contains characters that ADB may mangle. For strings with special characters, consider using the `shell` action with a custom `input` command, or type them manually.

---

### `shell` — run an arbitrary ADB shell command

```yaml
alt+shift+x:
  action: shell
  cmd: "am force-stop com.instagram.android"
```

Advanced. No validation is done on the command. Use with care.

---

## Global config options

```yaml
config:
  clipboard_bridge: false         # sync PC clipboard to Android (default: false)
  clipboard_poll_ms: 500          # how often to check PC clipboard
  warn_on_scrcpy_conflicts: true  # print warning if shortcut overlaps scrcpy built-in
  scrcpy_args: []                 # extra args passed to scrcpy directly

shortcuts:
  # ... your shortcuts
```

---

## Built-in scrcpy shortcuts (for reference)

These are scrcpy's own shortcuts as of scrcpy v2.x. If you define the same combo, a warning is printed at startup. Your shortcut takes precedence by default.

Scrcpy may change its shortcuts across versions. Run `scrcpy --help` to check your version's actual bindings.

| Combo | scrcpy action |
|-------|--------------|
| Ctrl+H | Home |
| Ctrl+B / Ctrl+Backspace | Back |
| Ctrl+N | Notifications |
| Ctrl+P | Power |
| Ctrl+S | Settings |
| Ctrl+M | Mute |
| Ctrl+↑ / Ctrl+↓ | Volume |
| Ctrl+Z | Rotate |
| Ctrl+F | Toggle fullscreen |
| Ctrl+X | Resize to fit |

---

## Full example config

```yaml
config:
  clipboard_bridge: true
  warn_on_scrcpy_conflicts: true

shortcuts:
  # Navigation (Alt+ avoids scrcpy's Ctrl passthrough to Android)
  alt+h:          { action: keyevent, code: HOME }
  alt+b:          { action: keyevent, code: BACK }
  alt+r:          { action: keyevent, code: APP_SWITCH }

  # Apps
  alt+1:          { action: app, package: com.instagram.android }
  alt+2:          { action: app, package: com.whatsapp }
  alt+3:          { action: app, package: com.spotify.music }
  alt+4:          { action: app, package: com.google.android.youtube }

  # Media
  alt+space:      { action: keyevent, code: MEDIA_PLAY_PAUSE }
  alt+shift+right: { action: keyevent, code: MEDIA_NEXT }
  alt+shift+left:  { action: keyevent, code: MEDIA_PREVIOUS }

  # Volume
  alt+up:         { action: volume, direction: up }
  alt+down:       { action: volume, direction: down }

  # Utility
  alt+s:          { action: screenshot, save_to: ~/Desktop }
  alt+n:          { action: keyevent, code: NOTIFICATION }

  # F-key alternatives (zero conflict with anything)
  # f5:             { action: keyevent, code: HOME }
  # f6:             { action: keyevent, code: BACK }
  # f7:             { action: screenshot }
```
