@echo off
rem ASCII-only. Hidden (no window) launcher for the daemon.
cd /d "%~dp0"
wscript.exe //nologo "%~dp0bg-start.vbs"
exit /b 0
