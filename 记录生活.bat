@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
cd /d "%~dp0"
title Garmin Health - Life Logger
F:\python\python.exe log_event.py --interactive
echo.
echo Press any key to close...
pause >nul
