@echo off
rem ASCII-only. Stop the background daemon and show the result.
chcp 65001 >nul 2>&1
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
python "run.py" bg-stop
echo.
pause
