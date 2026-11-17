"""Updates: Gibt es auf dem Server eine neuere Spielversion? Herunterladen und austauschen.

Ablauf in der EXE:
  1. Beim Start fragt ein Hintergrund-Thread den Mehrspieler-Server: /api/version
  2. Ist die Version dort neuer, zeigt der Titelbildschirm einen Hinweis.
  3. Mit U wird die neue EXE heruntergeladen (mit Fortschrittsbalken) und geprüft (SHA-256).
  4. "Neu starten": Ein kleines Hilfsskript wartet, bis das Spiel geschlossen ist, ersetzt die
     alte EXE durch die neue und startet sie. (Eine laufende EXE kann sich nicht selbst
     überschreiben – deshalb der Umweg über das Hilfsskript.)

Ohne EXE (Start mit start_game.bat) öffnet U stattdessen die Download-Seite im Browser.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

from shared import config, netplay
from shared.version import GAME_VERSION, is_newer

CHECK_TIMEOUT = 75          # Sekunden (ein schlafender Server bei Render braucht bis zu 1 Minute)
USER_AGENT = f"KI-im-Ring/{GAME_VERSION}"


def _request(url: str):
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT})


class UpdateCheck:
    """Fragt im Hintergrund nach der neuesten Version. Danach steht 'available' bereit."""

    def __init__(self, address: str | None = None, current: str = GAME_VERSION, start: bool = True):
        self.address = address or config.MULTIPLAYER_SERVER
        self.current = current
        self.done = False
        self.available: dict | None = None   # Infos zur neueren Version (oder None)
        self.error = ""
        self.thread = threading.Thread(target=self._run, name="Update-Prüfung", daemon=True)
        if start:
            self.thread.start()

    def _run(self) -> None:
        try:
            url = netplay.http_url(self.address, "/api/version", config.MULTIPLAYER_PORT)
            with urllib.request.urlopen(_request(url), timeout=CHECK_TIMEOUT) as response:
                info = json.loads(response.read().decode("utf-8"))
            download = info.get("download") if info.get("game") == netplay.GAME_ID else None
            if download and is_newer(str(download.get("version", "")), self.current):
                self.available = {**download, "url": netplay.http_url(
                    self.address, info.get("download_path") or "/download", config.MULTIPLAYER_PORT)}
        except Exception as error:   # Server aus, alt (kein /api/version), kein Internet ...
            self.error = str(error) or type(error).__name__
        finally:
            self.done = True


class Download:
    """Lädt die neue EXE im Hintergrund herunter und prüft sie. 'progress' läuft von 0 bis 1."""

    def __init__(self, info: dict, target: Path, start: bool = True):
        self.info = info
        self.target = Path(target)
        self.progress = 0.0
        self.done = False
        self.ok = False
        self.error = ""
        self.thread = threading.Thread(target=self._run, name="Update-Download", daemon=True)
        if start:
            self.thread.start()

    def _run(self) -> None:
        partial = self.target.with_suffix(".teil")
        try:
            digest = hashlib.sha256()
            with urllib.request.urlopen(_request(self.info["url"]), timeout=CHECK_TIMEOUT) as response, \
                    partial.open("wb") as file:
                total = int(response.headers.get("Content-Length") or self.info.get("size") or 0)
                received = 0
                while chunk := response.read(256 * 1024):
                    file.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    self.progress = min(1.0, received / total) if total else 0.0
            expected = self.info.get("sha256")
            if expected and digest.hexdigest() != expected:
                raise ValueError("Die Datei ist beschädigt angekommen (Prüfsumme falsch)")
            partial.replace(self.target)
            self.progress, self.ok = 1.0, True
        except Exception as error:
            self.error = str(error) or type(error).__name__
            partial.unlink(missing_ok=True)
        finally:
            self.done = True


def download_target(exe: Path | None = None) -> Path:
    """Wohin die neue EXE geladen wird: neben die laufende ("KI-im-Ring.neu.exe")."""
    exe = Path(exe or sys.executable)
    return exe.with_name(exe.stem + ".neu.exe")


def write_swap_script(old_exe: Path, new_exe: Path, process_ids: list[int], folder: Path | None = None) -> Path:
    """Schreibt das Hilfsskript, das nach dem Beenden die alte EXE durch die neue ersetzt.

    Es wartet, bis alle Prozesse der alten EXE weg sind (eine EXE von PyInstaller besteht aus
    zwei Prozessen), versucht den Tausch bis zu 30-mal (Windows gibt die Datei manchmal erst
    etwas später frei) und startet dann das Spiel neu. Was passiert, steht im Protokoll
    %TEMP%\\ki-im-ring-update.log. "ping" dient als Warte-Befehl, weil "timeout" ohne
    sichtbares Konsolenfenster nicht funktioniert.
    """
    folder = Path(folder or tempfile.gettempdir())
    script = folder / "ki-im-ring-update.bat"
    lines = ["@echo off",
             "rem Ersetzt KI im Ring durch die neue Version (wird vom Spiel selbst angelegt).",
             'set LOG="%TEMP%\\ki-im-ring-update.log"',
             "echo %DATE% %TIME% Update gestartet > %LOG%"]
    for number, pid in enumerate(process_ids):
        lines += [f":warten{number}",
                  f'tasklist /FI "PID eq {pid}" 2>nul | find " {pid} " >nul',
                  f"if not errorlevel 1 (ping -n 2 127.0.0.1 >nul & goto warten{number})"]
    lines += ["echo %TIME% Spiel ist beendet >> %LOG%",
              "set VERSUCHE=0",
              ":tauschen",
              f'move /y "{new_exe}" "{old_exe}" >nul 2>&1',
              "if not errorlevel 1 goto starten",
              "set /a VERSUCHE+=1",
              "if %VERSUCHE% geq 30 goto fehler",
              "ping -n 2 127.0.0.1 >nul",
              "goto tauschen",
              ":starten",
              "echo %TIME% Neue Version eingesetzt, starte das Spiel >> %LOG%",
              "goto los",
              ":fehler",
              "echo %TIME% Austausch nicht moeglich, starte die alte Version >> %LOG%",
              ":los",
              "set PYINSTALLER_RESET_ENVIRONMENT=1",
              f'start "" "{old_exe}"',
              '(goto) 2>nul & del "%~f0"',
              ""]
    script.write_text("\r\n".join(lines), encoding="utf-8", newline="")   # Windows-Zeilenenden
    return script


def clean_environment() -> dict:
    """Umgebung für die neu gestartete EXE. Eine EXE von PyInstaller hinterlässt eigene
    Variablen (z. B. den Pfad ihres Entpack-Ordners). Erbt die neue EXE diese, hält sie sich
    für einen Teil der alten und startet nicht. Deshalb werden sie hier entfernt."""
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def install_and_restart(new_exe: Path) -> None:
    """Startet das Hilfsskript als eigenständigen Prozess. Danach muss sich das Spiel beenden.

    "Eigenständig" ist wichtig: Die EXE von PyInstaller beendet beim Schließen sonst auch alle
    Prozesse, die sie gestartet hat – und damit das Hilfsskript, bevor es fertig ist."""
    script = write_swap_script(Path(sys.executable), Path(new_exe), [os.getpid(), os.getppid()])
    flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
    command = ["cmd", "/c", str(script)]
    try:
        subprocess.Popen(command, creationflags=flags | breakaway, close_fds=True,
                         env=clean_environment(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:   # Ablösen nicht erlaubt -> ohne versuchen
        subprocess.Popen(command, creationflags=flags, close_fds=True, env=clean_environment(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_download_page(info: dict) -> None:
    import webbrowser
    webbrowser.open(info["url"])
