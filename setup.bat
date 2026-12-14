@echo off
setlocal enabledelayedexpansion
echo ============================================================
echo   AI Smart Traffic Management System - Windows Setup
echo ============================================================

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python 3.10 or 3.11 from https://www.python.org/
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/4] Creating Python virtual environment (.venv)...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo [2/4] Activating virtual environment and upgrading pip...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip

echo [3/4] Installing required Python dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

echo [4/4] Verifying YOLO weights and demo assets...
python -c "from ultralytics import YOLO; YOLO('models/yolo11n.pt'); print('YOLO weights ready.')"
if errorlevel 1 (
    echo [WARN] Could not pre-download YOLO weights automatically. They will download on first run.
)

if exist "package.json" (
    where npm >nul 2>&1
    if not errorlevel 1 (
        echo [Optional] Installing Node.js web control center dependencies...
        call npm install
    )
)

echo ============================================================
echo   Setup complete! Run run.bat to launch the application.
echo ============================================================
pause
