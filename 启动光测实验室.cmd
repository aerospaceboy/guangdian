@echo off
setlocal
if exist "%~dp0dist\Lab1.2\OptoLab\OptoLab.exe" (
    start "" "%~dp0dist\Lab1.2\OptoLab\OptoLab.exe"
    exit /b
)
pushd "%~dp0" || exit /b 1
if exist "%~dp0build\opto2-libs\reportlab" set "PYTHONPATH=%~dp0build\opto2-libs;%PYTHONPATH%"
set "PY=D:\anaconda\anaco\envs\yolov8\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -B -m optolab
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" pause
exit /b %RC%
