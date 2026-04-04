@echo off
REM ── scrcpy-shortcuts setup (Windows) ──
REM Run this once after cloning.

echo.
echo -- scrcpy-shortcuts setup --
echo.

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.10+ from https://python.org
    echo         Make sure "Add Python to PATH" is checked during install.
    pause
    exit /b 1
)

REM Check scrcpy
scrcpy --version >nul 2>&1
if errorlevel 1 (
    echo [WARN] scrcpy not found on PATH.
    echo        Download from https://github.com/Genymobile/scrcpy
    echo        Extract and add the folder to your system PATH.
    echo.
)

REM Check ADB
adb version >nul 2>&1
if errorlevel 1 (
    echo [WARN] adb not found on PATH.
    echo        If scrcpy is installed, adb should be in the same folder.
    echo        Add it to your system PATH.
    echo.
)

REM Create venv
if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
)

REM Activate and install
echo Installing dependencies...
call .venv\Scripts\activate.bat
pip install -r requirements.txt --quiet

echo.
echo -- Setup complete --
echo.
echo Next steps:
echo   1. Connect your Android device via USB
echo   2. Enable USB debugging on the device
echo   3. Run:  run.bat
echo      Or:   .venv\Scripts\activate.bat ^& python main.py --no-video --verbose
echo.
pause
