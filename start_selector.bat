@echo off
rem Starts the ship selector (no admin needed). Double-click this file, or make a desktop shortcut to it.
rem Extra arguments are passed on, e.g.:  start_selector.bat --port 8767

title Razorwave ship selector
cd /d "%~dp0"
echo Control panel: http://localhost:8766/selector   ^|   Spin: Ctrl+Alt+F5   Lock in: Ctrl+Alt+F6
echo.
uv run python -m selector run %*
echo.
echo Ship selector stopped.
pause
