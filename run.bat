@echo off
setlocal enabledelayedexpansion
echo ============================================================
echo   Launching AI Smart Traffic Management System
echo ============================================================

if not exist ".venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment not found. Please run setup.bat first.
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat

if "%1"=="web" (
    echo Starting React + Express + Python CV Control Center on http://localhost:3000 ...
    start "" http://localhost:3000
    call npm run dev
    exit /b 0
)

echo Starting Streamlit Traffic Control Center on http://localhost:8501 ...
start "" http://localhost:8501
streamlit run app.py --server.port 8501 --server.headless true
if errorlevel 1 (
    echo [ERROR] Failed to launch Streamlit dashboard. Check Python dependencies.
    pause
    exit /b 1
)
