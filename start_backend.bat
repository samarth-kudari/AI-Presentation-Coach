@echo off
setlocal
title AI Presentation Coach - Backend API (Port 8000)

REM Navigate to the backend folder relative to this script
cd /d "%~dp0backend"

REM Activate whichever Python virtual environment exists (.venv or venv)
if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
) else if exist "venv\Scripts\activate.bat" (
    call "venv\Scripts\activate.bat"
) else (
    echo [ERROR] No virtual environment found in backend\.venv or backend\venv.
    echo Run: python -m venv .venv ^&^& .venv\Scripts\activate ^&^& pip install -r requirements.txt
    pause
    exit /b 1
)

echo Starting AI Presentation Coach FastAPI server at http://127.0.0.1:8000 ...
uvicorn app.main:app --reload --port 8000
pause
