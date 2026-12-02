@echo off
rem Starts the ChatSpectre API, worker and dashboard in this window and opens the dashboard.
rem Ctrl+C stops all three. Options: --no-browser, --no-worker, --api-port N, --web-port N
cd /d "%~dp0backend"
uv run python -m chatspectre.launcher %*
if errorlevel 1 pause
