@echo off
cd /d "%~dp0"
title Razorwave tier lists
uv run python -m tierlist --open %*
pause
