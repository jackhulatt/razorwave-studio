@echo off
rem Starts the stream app (dashboard, overlays, chaos, ship selector) as administrator.
rem Double-click this file, or make a desktop shortcut to it. Extra arguments are passed on, e.g.:
rem   start_live.bat --dry-run      start_live.bat --start      start_live.bat --no-selector

rem Not running as admin yet? Relaunch this file elevated (Windows asks once) and close this window.
net session >nul 2>&1
if %errorlevel% neq 0 (
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
    )
    exit /b
)

title Razorwave live
cd /d "%~dp0"
echo Dashboard: http://localhost:8765/   ^|   Preview: http://localhost:8765/preview   ^|   Kill switch: Ctrl+Alt+F12
echo.
uv run python -m live run %*
echo.
echo Stream app stopped.
pause
