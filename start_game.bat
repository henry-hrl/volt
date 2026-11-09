@echo off
rem Startet das Spiel. Beim ersten Mal wird automatisch setup.bat ausgefuehrt.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat
".venv\Scripts\python.exe" -m client.main %*
if errorlevel 1 pause
