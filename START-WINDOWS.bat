@echo off
setlocal
cd /d "%~dp0"
title GTB Steel Asset Management
chcp 65001 >nul

echo.
echo  GTB STEEL - ASSET MANAGEMENT
echo  -----------------------------

where py >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Install Python 3.11 or newer from
  echo  https://www.python.org/downloads/ and tick "Add Python to PATH".
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo  Creating virtual environment...
  py -m venv .venv
  if errorlevel 1 (
    echo  Could not create the virtual environment.
    pause
    exit /b 1
  )
)

echo  Checking dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet -r requirements.txt
if errorlevel 1 (
  echo  Could not reach the package index. Checking installed packages...
  ".venv\Scripts\python.exe" -c "import flask, reportlab, qrcode, barcode, openpyxl, PIL, waitress"
  if errorlevel 1 (
    echo.
    echo  Dependencies are missing and could not be installed.
    echo  Connect this PC to the internet once, then run this file again.
    pause
    exit /b 1
  )
)

echo  Starting server...
echo.
".venv\Scripts\python.exe" app.py

echo.
echo  The server has stopped.
pause
