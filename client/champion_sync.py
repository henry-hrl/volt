"""Austausch mit dem Mehrspieler-Server fürs Champion-Training.

  * share_match:  Nach einem Kampf gegen die KI schickt das Spiel die Aufzeichnung (nur die
                  Tastendrücke beider Boxer, kein Name) an den Server. Dort lernt der Champion
                  daraus (server/live_training.py). Abschaltbar: Einstellungen -> KÄMPFE TEILEN.
  * ChampionSync: Beim Start holt sich die EXE den neuesten Champion vom Server, wenn es dort
                  eine neuere Version gibt. Er ersetzt dann das lokale Modell der Stufe Champion.

Beides läuft im Hintergrund und darf scheitern (kein Internet, Server schläft) – das Spiel
merkt davon nichts.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

from shared import config, netplay

TIMEOUT = 75                         # ein schlafender Server bei Render braucht bis zu 1 Minute


def share_match(record: dict, address: str | None = None, wait: bool = False) -> threading.Thread:
    """Schickt eine Kampf-Aufzeichnung an den Server (im Hintergrund)."""
    thread = threading.Thread(target=_send, args=(record, address or config.MULTIPLAYER_SERVER),
                              name="kampf-teilen", daemon=True)
    thread.start()
    if wait:
        thread.join(TIMEOUT + 5)
    return thread


def _send(record: dict, address: str) -> bool:
    try:
        url = netplay.server_url(address, config.MULTIPLAYER_PORT)
        with connect(url, open_timeout=TIMEOUT, close_timeout=2, max_size=2**16) as websocket:
            websocket.send(json.dumps({"type": "match_record", "record": record}, separators=(",", ":")))
            answer = json.loads(websocket.recv(timeout=15))
            return answer.get("type") == "match_saved" and bool(answer.get("ok"))
    except Exception:            # kein Server, kein Internet, alter Server ... egal
        return False


def version_file() -> Path:
    return config.MODEL_DIR / "champion_server.json"


def local_version() -> int:
    try:
        return int(json.loads(version_file().read_text(encoding="utf-8")).get("version", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


class ChampionSync:
    """Holt im Hintergrund den neuesten Champion vom Server. Danach: done, updated, version."""

    def __init__(self, address: str | None = None, start: bool = True):
        self.address = address or config.MULTIPLAYER_SERVER
        self.done = False
        self.updated = False
        self.version = local_version()
        if start:
            threading.Thread(target=self.run, name="champion-holen", daemon=True).start()

    def _get(self, path: str) -> bytes:
        from client.updater import _request
        url = netplay.http_url(self.address, path, config.MULTIPLAYER_PORT)
        with urllib.request.urlopen(_request(url), timeout=TIMEOUT) as response:
            return response.read()

    def run(self) -> None:
        try:
            info = json.loads(self._get("/api/champion/info"))
            version = int(info.get("version") or 0)
            if version > self.version:
                data = json.loads(self._get("/api/champion"))
                from ai.q_agent import QAgent, model_path
                QAgent.from_dict(data)                     # muss ein gültiges Modell sein
                target = model_path("champion")
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix(".neu")
                temporary.write_text(json.dumps(data), encoding="utf-8")
                os.replace(temporary, target)
                version_file().write_text(json.dumps({"version": version, "server": self.address}),
                                          encoding="utf-8")
                self.version, self.updated = version, True
        except Exception:
            pass
        finally:
            self.done = True
