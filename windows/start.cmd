@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0LANRemote.exe" (
    start "" "%~dp0LANRemote.exe"
) else (
    cd /d "%~dp0.."
    python -m windows.host
)
