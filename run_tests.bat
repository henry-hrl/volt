@echo off
rem Fuehrt alle automatischen Tests aus und danach einen kurzen Smoke-Test (Bot gegen Bot).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat
".venv\Scripts\python.exe" -m pytest -v
".venv\Scripts\python.exe" -m client.main --smoke --seconds 4
pause
