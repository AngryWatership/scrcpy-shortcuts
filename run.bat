@echo off
REM ── scrcpy-shortcuts launcher (Windows) ──

REM ── Choose mode ──────────────────────────────────────────
REM --no-video  : launches scrcpy without video (control only)
REM --mirror    : launches scrcpy with screen mirror
REM --no-scrcpy : don't launch scrcpy at all, just send ADB commands
REM
REM If scrcpy crashes or USB disconnects, try --no-scrcpy mode.
REM You can run scrcpy separately in another terminal if needed.

set MODE=--no-scrcpy
REM set MODE=--no-video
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
