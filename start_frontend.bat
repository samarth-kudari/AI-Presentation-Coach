@echo off
setlocal
title AI Presentation Coach - React Frontend (Port 5173)

REM Ensure default Node.js install directory is on PATH if needed
if exist "C:\Program Files\nodejs\npm.cmd" (
    set "PATH=C:\Program Files\nodejs;%PATH%"
)

cd /d "%~dp0frontend"

where npm >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js / npm was not found on PATH.
    echo Please install Node.js LTS from https://nodejs.org/en/download and try again.
    pause
    exit /b 1
)

if not exist "node_modules" (
    echo Installing frontend packages...
    call npm install
)

echo Starting AI Presentation Coach Vite dev server at http://localhost:5173 ...
call npm run dev
pause
