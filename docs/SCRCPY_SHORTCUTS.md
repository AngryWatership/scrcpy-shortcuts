# scrcpy built-in shortcuts

Complete reference for scrcpy's own keyboard and mouse shortcuts.

This tool launches scrcpy with `--shortcut-mod=lctrl`, so all scrcpy shortcuts use **Left Ctrl** as the modifier. This keeps them separate from our `Alt+` shortcuts.

---

## Window

| Shortcut | Action |
|----------|--------|
| LCtrl+F | Toggle fullscreen |
| LCtrl+G | Resize to 1:1 (pixel-perfect) |
| LCtrl+W | Resize to remove black borders |
| LCtrl+Left | Rotate display left |
| LCtrl+Right | Rotate display right |
| LCtrl+Shift+Left or Right | Flip display horizontally |
| LCtrl+Shift+Up or Down | Flip display vertically |

---

## Display

| Shortcut | Action |
|----------|--------|
| LCtrl+Z | Pause or re-pause display |
| LCtrl+Shift+Z | Unpause display |
| LCtrl+Shift+R | Reset video capture/encoding |
| LCtrl+I | Toggle FPS counter (printed to stdout) |

---

## Device buttons

| Shortcut | Action |
|----------|--------|
| LCtrl+H | Home |
| LCtrl+B or LCtrl+Backspace | Back |
| LCtrl+S | App Switch (recents) |
| LCtrl+M | Menu (unlock screen) |
| LCtrl+P | Power |
| LCtrl+Up | Volume up |
| LCtrl+Down | Volume down |

---

## Screen

| Shortcut | Action |
|----------|--------|
| LCtrl+O | Turn screen off (keep mirroring) |
| LCtrl+Shift+O | Turn screen on |
| LCtrl+R | Rotate device screen |

---

## Notifications

| Shortcut | Action |
|----------|--------|
| LCtrl+N | Expand notification panel |
| LCtrl+N+N | Expand settings panel (hold LCtrl, double-tap N) |
| LCtrl+Shift+N | Collapse panels |

---

## Clipboard

| Shortcut | Action |
|----------|--------|
| LCtrl+C | Copy to clipboard |
| LCtrl+X | Cut to clipboard |
| LCtrl+V | Sync clipboards and paste |
| LCtrl+Shift+V | Inject computer clipboard text |

---

## Other

| Shortcut | Action |
|----------|--------|
| LCtrl+K | Open keyboard settings (HID keyboard mode only) |
| Drag APK onto window | Install APK on device |
| Drag any other file | Push file to device |

---

## Mouse

| Gesture | Action |
|---------|--------|
| Right-click | Back (or power on if screen was off) |
| Middle-click | Home |
| 4th mouse button | App Switch |
| 5th mouse button | Notification panel |
| Double-5th-click | Settings panel |
| Ctrl+click-and-drag | Pinch-to-zoom / rotate |
| Shift+click-and-drag | Tilt vertically (two-finger slide) |
| Ctrl+Shift+click-and-drag | Tilt horizontally (two-finger slide) |
| Double-click on black borders | Remove black borders |

---

## Changing the modifier

This tool sets `--shortcut-mod=lctrl` automatically. If you want a different modifier, add it to `scrcpy_args` in your `shortcuts.yaml`:

```yaml
config:
  scrcpy_args: ["--shortcut-mod=rctrl"]
```

Available modifiers: `lctrl`, `rctrl`, `lalt`, `ralt`, `lsuper`, `rsuper`. You can combine two with a comma: `--shortcut-mod=lctrl,lsuper`.
