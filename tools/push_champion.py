"""Legt den lokalen Champion (server/models/champion.json) in die Champion-Datenbank.

    python -m tools.push_champion            nur wenn er nicht schlechter ist als der dort
    python -m tools.push_champion --info     nur anzeigen, was in der Datenbank liegt

Braucht die Zugangsdaten in champion_db.txt (oder CHAMPION_DB). Der Mehrspieler-Server
übernimmt eine neuere Version beim nächsten Durchgang von selbst.
"""

from __future__ import annotations

import argparse
import sys

from ai.q_agent import QAgent, model_path
from server import live_training
from server.champion_store import database_url, describe


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Lokalen Champion in die Datenbank legen")
    parser.add_argument("--info", action="store_true", help="nur den Stand in der Datenbank zeigen")
    args = parser.parse_args()
    url = database_url()
    if not url:
        print("Keine Datenbank eingetragen (champion_db.txt oder Umgebungsvariable CHAMPION_DB).")
        return 1
    store = live_training.get_store()
    status = store.status()
    print(f"Datenbank: {describe(url)}")
    print(f"  Champion-Version {status.get('version', '-')}, Stärke {status.get('strength')}, "
          f"{status.get('learned', 0)} gelernte Kämpfe, {store.waiting()} warten")
    if args.info:
        return 0
    agent = QAgent.load(model_path("champion"))
    print(f"Lokaler Champion: {agent.episodes} Trainingskämpfe – wird geprüft ...")
    print(live_training.publish_local(agent, store))
    return 0


if __name__ == "__main__":
    sys.exit(main())
