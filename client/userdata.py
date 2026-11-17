"""Vorbereitung beim Start der EXE: mitgelieferte Daten in den Benutzerordner kopieren.

Warum? Eine EXE entpackt sich bei jedem Start in einen Ordner, der danach wieder gelöscht
wird. Dort kann das Spiel nichts dauerhaft speichern. Darum liegen Einstellungen, Lernstand
(der Champion lernt im Kampf weiter!) und Spielerprofil im Benutzerordner:

    %APPDATA%\\KI im Ring\\
        einstellungen.json
        models\\anfaenger.json, profi.json, champion.json, profiles\\
        logs\\training_*.csv, training_summary.json, live_kaempfe.csv
        version.txt       mit welcher Spielversion die Modelle kopiert wurden

Beim ersten Start – und nach jedem Update auf eine neue Version – werden Modelle und
Trainings-Logs aus der EXE dorthin kopiert. Einstellungen, Spielerprofil und das Protokoll
der eigenen Kämpfe bleiben dabei erhalten.

Ohne EXE (Start mit start_game.bat) passiert hier nichts: Dann wird direkt im Projektordner
gelesen und gespeichert.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from shared import config
from shared.version import GAME_VERSION

BUNDLED_MODELS = "models"      # Unterordner in der EXE (siehe tools/build_exe.py)
BUNDLED_LOGS = "logs"
BUNDLED_DEFAULTS = "defaults.json"


def prepare(bundle_dir: Path | None = None, data_dir: Path | None = None,
            frozen: bool | None = None) -> bool:
    """Kopiert die mitgelieferten Daten, falls nötig. Gibt zurück, ob kopiert wurde.
    (Die Parameter sind nur für Tests da; normal kommt alles aus config.)"""
    frozen = config.FROZEN if frozen is None else frozen
    if not frozen:
        return False
    bundle = Path(bundle_dir or config.BUNDLE_DIR)
    data = Path(data_dir or config.USER_DATA_DIR)
    apply_defaults(bundle)
    marker = data / "version.txt"
    try:
        installed = marker.read_text(encoding="utf-8").strip()
    except OSError:
        installed = ""
    if installed == GAME_VERSION and (data / "models").exists():
        return False
    _copy_folder(bundle / BUNDLED_MODELS, data / "models")
    _copy_folder(bundle / BUNDLED_LOGS, data / "logs")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(GAME_VERSION, encoding="utf-8")
    return True


def _copy_folder(source: Path, target: Path) -> None:
    """Kopiert alle Dateien aus source nach target (vorhandene gleichnamige werden ersetzt,
    andere Dateien in target – z. B. Spielerprofile – bleiben unangetastet)."""
    if not source.exists():
        return
    target.mkdir(parents=True, exist_ok=True)
    for file in source.iterdir():
        if file.is_file():
            shutil.copy2(file, target / file.name)


def apply_defaults(bundle: Path) -> None:
    """Voreinstellungen, die beim Bauen der EXE festgelegt wurden (z. B. die Server-Adresse).
    Eigene Einstellungen des Spielers (einstellungen.json) haben trotzdem Vorrang."""
    try:
        defaults = json.loads((bundle / BUNDLED_DEFAULTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    server = defaults.get("multiplayer_server")
    if isinstance(server, str) and server:
        config.MULTIPLAYER_SERVER = config.MULTIPLAYER_SERVER_DEFAULT = server
