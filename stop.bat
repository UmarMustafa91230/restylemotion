@echo off
rem ReStyleMotion - stop the servers that start.bat started.
title ReStyleMotion - stop
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop.ps1"
echo.
pause
