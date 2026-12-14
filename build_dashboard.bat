@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set "PY=..\PitWall Strategy\.venv\Scripts\python.exe"
"%PY%" src\build_dashboard.py
start "" "dashboard\index.html"
