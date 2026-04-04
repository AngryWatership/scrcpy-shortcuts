@echo off
REM ── scrcpy-shortcuts launcher (Windows) ──
REM Quick launch with sensible defaults.

REM ── Choose mode ──────────────────────────────────────────
REM --no-video : control only, no screen mirror (most stable)
REM --mirror   : screen mirror + control (uses more USB bandwidth)
REM
REM If your USB connection drops, switch to --no-video mode.
REM Audio forwarding is disabled in both modes to keep USB stable.

set MODE=--no-video
REM set MODE=--mirror
REM ─────────────────────────────────────────────────────────

if not exist ".venv\Scripts\activate.bat" (
    echo Virtual environment not found. Run setup.bat first.
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat

echo.
echo -- scrcpy-shortcuts --
echo    Mode: %MODE%
echo    Config: shortcuts.yaml
echo    Shortcuts use Alt+key (not Ctrl) to avoid Android conflicts.
echo    Press Ctrl+C to quit.
echo.

python main.py %MODE% --verbose %*
if errorlevel 1 (
    echo.
    echo [ERROR] scrcpy-shortcuts exited with an error. See above for details.
    pause
)
