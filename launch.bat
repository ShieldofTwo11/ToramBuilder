@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt >nul 2>&1
py app.py
if errorlevel 1 pause
