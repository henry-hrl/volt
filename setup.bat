@echo off
rem Einmalige Einrichtung: legt die Python-Umgebung (.venv) an und installiert alle Bibliotheken.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Erstelle Python-Umgebung .venv ...
    py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo FEHLER: Python 3.11 oder neuer wurde nicht gefunden. Bitte von python.org installieren.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Fertig! Jetzt start_game.bat doppelklicken.
pause
