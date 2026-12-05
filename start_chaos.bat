@echo off
rem Starts the chaos engine as administrator. Double-click this file, or make a desktop shortcut to it.
rem Any extra arguments are passed on, e.g.:  start_chaos.bat --dry-run   or   start_chaos.bat --start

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

title Razorwave chaos engine
cd /d "%~dp0"
echo Control panel: http://localhost:8765/control   ^|   Kill switch: Ctrl+Alt+F12
echo.
uv run python -m chaos run %*
echo.
echo Chaos engine stopped.
pause
