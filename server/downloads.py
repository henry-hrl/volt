"""Download der Spiel-EXE über den Mehrspieler-Server.

build_exe.bat (mit "Veröffentlichen") legt zwei Dateien in den Ordner downloads/:
    KI-im-Ring.exe   das Spiel
    version.json     {"version": "1.1.0", "file": "KI-im-Ring.exe", "size": ..., "sha256": ...}

Nach "git push" baut fps.ms den Server neu – und dieser liefert dann aus:
    /api/version   welche Version es zum Herunterladen gibt (fragt das Spiel beim Start ab)
    /download      die EXE selbst

Die EXE wird beim ersten Abruf einmal in den Arbeitsspeicher gelesen (gut 25 MB) und danach
von dort verschickt, damit nicht jeder Download die Festplatte bemüht.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from shared import config, netplay
from shared.version import GAME_VERSION

_cache: dict = {}


def latest(download_dir: Path | None = None) -> dict | None:
    """Infos zur EXE in downloads/ (oder None, wenn es keine gibt)."""
    folder = Path(download_dir or config.DOWNLOAD_DIR)
    try:
        info = json.loads((folder / "version.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    exe = folder / str(info.get("file", ""))
    if not info.get("file") or not exe.is_file():
        return None
    return {"version": str(info.get("version", "0.0.0")), "file": exe.name,
            "size": exe.stat().st_size, "sha256": str(info.get("sha256", "")),
            "built": info.get("built", "")}


def version_info(download_dir: Path | None = None) -> dict:
    """Antwort auf /api/version."""
    download = latest(download_dir)
    return {"game": netplay.GAME_ID, "server_version": GAME_VERSION,
            "protocol": netplay.PROTOCOL_VERSION, "download": download,
            "download_path": "/download" if download else None}


def exe_bytes(download_dir: Path | None = None) -> tuple[dict, bytes] | None:
    """Die EXE als Bytes (aus dem Zwischenspeicher, solange sich die Datei nicht ändert)."""
    info = latest(download_dir)
    if info is None:
        return None
    path = Path(download_dir or config.DOWNLOAD_DIR) / info["file"]
    key = (str(path), info["size"], path.stat().st_mtime)
    if _cache.get("key") != key:
        data = path.read_bytes()
        _cache.update(key=key, data=data, sha256=hashlib.sha256(data).hexdigest())
    if info["sha256"] and info["sha256"] != _cache["sha256"]:
        return None          # Datei passt nicht zu version.json (z. B. halb hochgeladen)
    return info, _cache["data"]
