@echo off
rem ASCII-only launcher so the batch parser never mangles Chinese.
chcp 65001 >nul 2>&1
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] "python" not found in PATH. Install Python 3.8+ first.
  pause
  exit /b 1
)
python "menu.py"
if errorlevel 1 (
  echo.
  echo [ERROR] launcher exited abnormally. See message above.
  pause
)
