@echo off
rem Baut aus dem Spiel eine einzelne EXE-Datei (dist\KI-im-Ring.exe).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat
title KI im Ring - EXE bauen
if not "%~1"=="" (
    ".venv\Scripts\python.exe" -m tools.build_exe %*
    pause
    exit /b
)
echo.
echo   KI im Ring - EXE bauen
echo   ----------------------
echo   Die EXE enthaelt das ganze Spiel samt trainierter KI und laeuft ohne Python.
echo.
choice /c JN /n /m "Danach zum Herunterladen ueber den Server bereitstellen (downloads)? [J/N]: "
set PUBLISH=
if not errorlevel 2 set PUBLISH=--publish
".venv\Scripts\python.exe" -m tools.build_exe %PUBLISH%
pause
