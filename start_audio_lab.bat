@echo off
cd /d "%~dp0"
uv run --with sounddevice --with numpy python -m audio_lab
if errorlevel 1 pause
