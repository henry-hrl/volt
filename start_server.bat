@echo off
rem Startet den KI-Server. Das Spiel verbindet sich automatisch mit ihm.
rem Laeuft der Server nicht, spielt die KI offline direkt im Spiel.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat
title KI im Ring - KI-Server
".venv\Scripts\python.exe" -m server.server %*
pause
