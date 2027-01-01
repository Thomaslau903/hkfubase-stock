@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1

echo [Watchboard v2] Starting local interactive server on 127.0.0.1 ...
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.11+ not found in PATH. Please install Python 3.11 or higher.
    pause
    exit /b 1
)

python watchboard.py --serve %*
if errorlevel 1 (
    echo [ERROR] Watchboard server exited with error code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)
endlocal
