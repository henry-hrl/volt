@echo off
rem Trainiert die KI ohne Grafik. Jede Stufe ist ein eigenes Modell.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat
title KI im Ring - Training
if not "%~1"=="" (
    ".venv\Scripts\python.exe" -m server.trainer %*
    pause
    exit /b
)
echo.
echo   KI im Ring - Training
echo   ---------------------
echo   Welche Stufe?
echo     1 = Anfaenger   (kurz, ca. 2 Minuten)
echo     2 = Profi       (mittel, ca. 8 Minuten)
echo     3 = Champion    (lang, ca. 20 Minuten)
echo     4 = Alle drei nacheinander
choice /c 1234 /n /m "Auswahl (1-4): "
set STUFE=alle
if errorlevel 1 set STUFE=anfaenger
if errorlevel 2 set STUFE=profi
if errorlevel 3 set STUFE=champion
if errorlevel 4 set STUFE=alle
echo.
echo   Wie trainieren?
echo     1 = Neu anfangen (ueberschreibt das bisherige Modell dieser Stufe)
echo     2 = Weitertrainieren (baut auf dem vorhandenen Modell auf)
choice /c 12 /n /m "Auswahl (1 oder 2): "
set WEITER=
if errorlevel 2 set WEITER=--weiter
".venv\Scripts\python.exe" -m server.trainer --stufe %STUFE% %WEITER%
echo.
echo Lernkurven: server\logs\lernkurve_STUFE.png
pause
