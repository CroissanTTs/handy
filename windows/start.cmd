@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0Handy.exe" (
    start "" "%~dp0Handy.exe"
) else (
    cd /d "%~dp0.."
    python -m windows.host
)
