"""Holt den auf dem Mehrspieler-Server weiter gelernten Champion ins Projekt.

    python -m tools.pull_champion                    (Server aus den eigenen Einstellungen)
    python -m tools.pull_champion --server ADRESSE

Danach liegt er in server/models/champion.json und kann committet werden (dann bekommt ihn
auch, wer das Spiel aus dem Quellcode startet). Achtung: Wird ein NEUER Champion ins Repository
gepusht, fängt der Server mit diesem Stand an (siehe server/live_training.py) – das ist hier
gewollt, denn es ist ja genau der Stand vom Server.
"""

from __future__ import annotations

import argparse
import json
import sys

from client.champion_sync import ChampionSync
from client.settings import Settings
from shared import config


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    settings = Settings.load()
    parser = argparse.ArgumentParser(description="Champion vom Mehrspieler-Server holen")
    parser.add_argument("--server", default=settings.multiplayer_server)
    args = parser.parse_args()
    sync = ChampionSync(args.server, start=False)
    print(f"Frage {args.server} ...")
    info = json.loads(sync._get("/api/champion/info"))
    print(f"Server: Champion-Version {info.get('version')}, {info.get('learned', 0)} gelernte Kämpfe, "
          f"Stärke {info.get('strength')}")
    sync.version = -1                              # immer holen
    sync.run()
    if not sync.updated:
        print("Konnte den Champion nicht holen.")
        return 1
    print(f"Gespeichert: {config.MODEL_DIR / 'champion.json'}")
    print("Jetzt committen: git add server/models/champion.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
