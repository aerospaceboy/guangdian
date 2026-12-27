@echo off
setlocal
if exist "%~dp0build\opto2-libs\reportlab" set "PYTHONPATH=%~dp0build\opto2-libs;%PYTHONPATH%"
set "PY=D:\anaconda\anaco\envs\yolov8\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -B "%~dp0scripts\workstation.py" --offline %*
if errorlevel 1 pause
