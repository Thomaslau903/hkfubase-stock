@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1

echo [Watchboard v2] Building offline static HTML snapshot ...
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.11+ not found in PATH. Please install Python 3.11 or higher.
    pause
    exit /b 1
)

python watchboard.py %*
if errorlevel 1 (
    echo [ERROR] Snapshot build failed with error code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)

echo [OK] Static snapshot generated: output\watchboard.html
endlocal
