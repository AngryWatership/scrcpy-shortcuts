# WSL Setup Guide

Running scrcpy-shortcuts in WSL (Windows Subsystem for Linux).

---

## The problem

WSL runs Linux inside Windows. This creates three specific challenges:

1. **Keyboard capture** — pynput uses X11/Xlib on Linux, but WSL2 doesn't have an X server for input hooks. The tool needs a different way to read your keypresses.
2. **Window focus** — detecting which Windows window is active requires calling into the Windows API from Linux.
3. **USB access** — your Android device is connected to Windows, not to the WSL Linux kernel.

This guide covers each one.

---

## Prerequisites

Install these on the **Windows side** (not inside WSL):

- [scrcpy](https://github.com/Genymobile/scrcpy) — download the win64 release, unzip, add to PATH
- [ADB](https://developer.android.com/tools/releases/platform-tools) — comes with scrcpy or install separately
- USB debugging enabled on your Android device

Install these **inside WSL**:

```bash
sudo apt update
sudo apt install -y python3 python3-pip python3-venv adb
```

---

## Setup

```bash
cd /mnt/c/Users/YOUR_USER/projects/scrcpy-shortcuts   # or wherever your repo is
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## USB access — connecting ADB through WSL

You have two options. Pick one.

### Option A: Use Windows ADB from WSL (recommended, simplest)

WSL can call Windows executables directly. If `adb.exe` is on your Windows PATH, it just works:

```bash
# Verify Windows ADB is reachable from WSL
adb.exe devices
```

If this shows your device, you're set. The tool will find `adb` or `adb.exe` on PATH automatically.

If `adb.exe` is not on PATH, create an alias:

```bash
echo 'alias adb="/mnt/c/path/to/adb.exe"' >> ~/.bashrc
source ~/.bashrc
```

Or symlink:

```bash
sudo ln -s /mnt/c/path/to/adb.exe /usr/local/bin/adb
```

### Option B: USB passthrough with usbipd (advanced)

This passes the physical USB device into the WSL kernel, so Linux-native `adb` works directly. Faster for the persistent ADB shell, but more setup.

**On Windows (PowerShell as admin):**

```powershell
# Install usbipd
winget install usbipd

# List USB devices, find your phone's bus ID
usbipd list

# Attach it to WSL
usbipd bind --busid <BUS_ID>
usbipd attach --wsl --busid <BUS_ID>
```

**In WSL:**

```bash
# Verify device appears
lsusb                    # should show your phone
adb devices              # should list the device
```

You'll need to re-attach after every USB reconnect or Windows reboot.

---

## Keyboard capture — how it works in WSL

The tool auto-detects WSL and selects the best available keyboard backend:

### Backend 1: evdev (best, requires usbipd for USB keyboard)

If you've passed a USB keyboard into WSL via usbipd (same procedure as above but for your keyboard), the tool can read `/dev/input/event*` directly. This gives full global keyboard capture.

```bash
pip install evdev

# You need read access to input devices
sudo usermod -aG input $USER
# Log out and back in, then:
python3 main.py --no-video --verbose
```

This backend is logged as: `WSL: using evdev backend`

### Backend 2: PowerShell relay (fallback, zero extra setup)

If evdev is not available, the tool automatically launches a PowerShell window on the Windows side that captures your keypresses and pipes them to WSL.

```bash
python3 main.py --no-video --verbose
```

You'll see a PowerShell window pop up titled **"scrcpy-shortcuts keyboard relay"**. Focus that window and press your shortcuts there. The keys are relayed to WSL in real time.

This backend is logged as: `PowerShell keyboard relay started`

**Limitation:** This is not a global hook. You must type into the relay window, not into the scrcpy window. It's fine for testing but not ideal for daily use.

### Which backend should I use?

| Setup | Keyboard backend | Focus detection | Daily use? |
|-------|-----------------|-----------------|------------|
| WSL + Windows ADB | PowerShell relay | PowerShell | Good for testing |
| WSL + usbipd (phone only) | PowerShell relay | PowerShell | Usable |
| WSL + usbipd (phone + keyboard) | evdev | PowerShell | Best in WSL |
| Native Windows (no WSL) | pynput | Win32 API | Best overall |

**Honest recommendation:** If you're on Windows, running the tool natively (not through WSL) gives the best experience — pynput hooks globally, focus detection is native, and ADB just works. WSL adds friction for a tool that fundamentally needs to interact with the Windows GUI. WSL is great for development and testing; for daily use, consider running directly from PowerShell or cmd.

---

## Window focus detection in WSL

The tool calls `powershell.exe` to query the foreground window title. This happens automatically — no setup needed. You'll see this in verbose mode:

```
WSL detected — using PowerShell for window focus detection
```

**Note:** Each focus check has ~50-100ms overhead (PowerShell startup). This is acceptable for keyboard shortcut frequency but noticeably slower than native. The tool caches nothing — it checks on every keypress.

---

## scrcpy in WSL

scrcpy itself is a Windows GUI app. You run it on the **Windows side**, and scrcpy-shortcuts (in WSL) sends ADB commands to the device independently.

**Typical workflow:**

1. Open a Windows terminal, run `scrcpy` (or `scrcpy --no-video`)
2. Open WSL terminal, run `python3 main.py --no-video --verbose`
3. Press shortcuts → they fire on the device

The `--no-video` flag on the scrcpy-shortcuts side means it won't try to launch scrcpy itself. If you want scrcpy-shortcuts to manage scrcpy's lifecycle, you'll need scrcpy on the WSL PATH:

```bash
# Option 1: alias to Windows scrcpy
alias scrcpy="/mnt/c/path/to/scrcpy.exe"

# Option 2: symlink
sudo ln -s /mnt/c/path/to/scrcpy.exe /usr/local/bin/scrcpy
```

Then `python3 main.py --mirror` will launch scrcpy via the alias.

---

## Quick test checklist

Run each of these in WSL to verify your setup:

```bash
# 1. Can WSL see ADB?
adb devices
# Expected: your device serial + "device"

# 2. Can WSL call PowerShell?
powershell.exe -Command "echo hello"
# Expected: "hello"

# 3. Does the config validate?
python3 -c "
from src.schema import load_config
from pathlib import Path
c = load_config(Path('shortcuts.yaml'))
print(f'{len(c.shortcuts)} shortcuts OK')
"

# 4. Can ADB reach the device?
adb shell input keyevent KEYCODE_HOME
# Expected: phone goes to home screen

# 5. Full run
python3 main.py --no-video --verbose
# Expected: "Keyboard interceptor started (backend: ...)"
# Press Ctrl+H in the relay window → phone goes home
```

---

## Troubleshooting

**"No Android device found"**
→ Run `adb devices` in WSL. If empty, your ADB can't see the device. Try `adb.exe devices` (Windows ADB) instead, or set up usbipd.

**"powershell.exe: command not found"**
→ Windows system32 is not on your WSL PATH. Fix:
```bash
export PATH="$PATH:/mnt/c/Windows/System32/WindowsPowerShell/v1.0"
```
Add to `~/.bashrc` to persist.

**"evdev: No keyboard input devices found"**
→ Your keyboard is not passed through to WSL via usbipd. Either pass it through or use the PowerShell relay backend (automatic fallback).

**"Permission denied" on /dev/input/event***
→ Add yourself to the input group: `sudo usermod -aG input $USER`, then log out and back in.

**Focus detection is slow**
→ Expected in WSL — each check shells out to powershell.exe (~50-100ms). For better performance, run natively on Windows.

**Shortcuts fire even when scrcpy is not focused**
→ Focus detection failed (powershell.exe timeout). The tool defaults to "fire anyway" to avoid missed shortcuts. Check that `powershell.exe` runs correctly from WSL.
