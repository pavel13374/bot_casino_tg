@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
title SOC CASINO BOT
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto no_python

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment ^(one time^)...
    python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto no_venv

echo [2/3] Installing requirements...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt -q
if errorlevel 1 goto no_pip

echo [3/3] Starting bot. Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" bot.py
echo.
echo Bot stopped.
pause
exit /b 0

:no_python
echo.
echo ERROR: Python not found.
echo Install Python 3.10+ from python.org
echo IMPORTANT: check the box "Add Python to PATH" during setup.
echo.
pause
exit /b 1

:no_venv
echo.
echo ERROR: could not create virtual environment (.venv).
echo Try running this command manually in this folder:
echo     python -m venv .venv
echo.
pause
exit /b 1

:no_pip
echo.
echo ERROR: could not install requirements. Check your internet connection.
echo.
pause
exit /b 1
