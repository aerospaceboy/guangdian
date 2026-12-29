@echo off
setlocal
set "PY=D:\anaconda\anaco\envs\yolov8\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -B "%~dp0pc\scan.py" --demo
if errorlevel 1 pause
