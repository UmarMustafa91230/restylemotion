@echo off
rem ReStyleMotion - start the backend and the frontend and check the lip-sync GPU.
rem Options: start.bat -Clean   (delete the frontend build cache first)
rem          start.bat -NoBrowser
title ReStyleMotion
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
echo.
pause
