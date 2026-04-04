@echo off

REM === scrcpy-shortcuts launcher ===

REM set MODE=--no-video
set MODE=--mirror

if not exist ".venv\Scripts\activate.bat" (
    echo Virtual environment not found. Run setup.bat first.
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat

echo.
echo scrcpy-shortcuts [%MODE%]
echo Press Ctrl+C to quit.
echo.

python main.py %MODE% --verbose %*
if errorlevel 1 (
    echo.
    echo Exited with an error.
    pause
)
