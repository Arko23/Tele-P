@echo off
setlocal
set "SCRIPT_DIR=%~dp0"

if not exist "%SCRIPT_DIR%.venv\Scripts\python.exe" (
    echo Error: Virtual environment not found at "%SCRIPT_DIR%.venv"
    echo Create it first with: py -3 -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    exit /b 1
)

if /I "%~1"=="--cli" (
    shift
    "%SCRIPT_DIR%.venv\Scripts\python.exe" "%SCRIPT_DIR%copilot.py" %*
    exit /b %ERRORLEVEL%
)

if exist "%SCRIPT_DIR%.venv\Scripts\pythonw.exe" (
    start "" "%SCRIPT_DIR%.venv\Scripts\pythonw.exe" "%SCRIPT_DIR%gui.py" %*
) else (
    "%SCRIPT_DIR%.venv\Scripts\python.exe" "%SCRIPT_DIR%gui.py" %*
)
