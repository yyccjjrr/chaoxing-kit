@echo off
rem chaoxing-kit - single entry launcher for Windows.
rem ASCII only so cmd.exe never mangles the script; Chinese UI comes from Python.
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title chaoxing-kit
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"

rem Prefer "python"; fall back to the Python launcher "py -3".
set "PY_CMD="
call python -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY_CMD=python"
if not defined PY_CMD (
    call py -3 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD goto :no_python

call %PY_CMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1
if errorlevel 1 goto :old_python

call %PY_CMD% "menu.py"
if errorlevel 1 goto :run_failed
endlocal
exit /b 0

:no_python
echo.
echo [ERROR] Python 3.8+ was not found.
echo Install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
echo.
pause
endlocal
exit /b 1

:old_python
echo.
echo [ERROR] Python 3.8 or newer is required. Current version:
call %PY_CMD% --version
echo.
pause
endlocal
exit /b 1

:run_failed
echo.
echo [ERROR] chaoxing-kit exited with an error. Read the messages above.
echo.
pause
endlocal
exit /b 1
