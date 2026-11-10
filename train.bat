@echo off
rem Trainiert die KI ohne Grafik (Self-Play mit Curriculum).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat
title KI im Ring - Training
set ARGS=%*
if not "%~1"=="" goto start
echo.
echo   KI im Ring - Training
echo   ---------------------
echo   1 = Alle Stufen NEU trainieren (Anfaenger, Profi, Champion; ca. 4000 Kaempfe, ca. 20 Minuten)
echo       Achtung: ueberschreibt die bisherigen Modelle!
echo   2 = Nur den Champion WEITERtrainieren (1000 Kaempfe)
echo.
choice /c 12 /n /m "Auswahl (1 oder 2): "
if errorlevel 2 (set ARGS=--weiter --episoden 1000) else (set ARGS=--episoden 4000)
:start
".venv\Scripts\python.exe" -m server.trainer %ARGS%
echo.
echo Lernkurve: server\logs\lernkurve.png
pause
