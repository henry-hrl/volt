@echo off
rem Startet den Mehrspieler-Server. Er kann auf einem anderen PC laufen als die Spiele.
rem Die Spieler tragen seine Adresse im Spiel unter MEHRSPIELER - SERVER AENDERN ein.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat
title KI im Ring - Mehrspieler-Server
".venv\Scripts\python.exe" -m server.multiplayer_server %*
pause
