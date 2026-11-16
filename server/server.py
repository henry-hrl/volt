"""Der KI-Server: hostet die KI und lässt sie live weiterlernen.

Starten:  start_server.bat   (oder: python -m server.server)

Was passiert?
  * Das Spiel verbindet sich per WebSocket mit ws://127.0.0.1:8765 (localhost).
  * Für jede Verbindung lädt der Server das Modell der gewählten Schwierigkeitsstufe
    und die Vorhersage-Statistik des Spielerprofils.
  * Jeden Tick schickt das Spiel eine Beobachtung, der Server antwortet mit einer Aktion.
  * Nach dem Kampf speichert der Server, was die KI gelernt hat (Champion: Q-Tabelle,
    alle Stufen: Vorhersage-Statistik), und schreibt eine Zeile ins Kampf-Protokoll.

Die eigentliche Logik steht in der Klasse Session und ist ohne Netzwerk testbar.
"""

from __future__ import annotations

import asyncio
import csv
import datetime
import sys

import websockets

from ai.brain import Brain, brain_for_difficulty
from ai.predictor import ActionPredictor, profile_path
from ai.q_agent import model_path
from ai.reward import STAT_FIELDS
from shared import config, protocol


def log(text: str) -> None:
    time = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{time}] {text}", flush=True)


class Session:
    """Eine Verbindung = ein Spieler mit einer Schwierigkeitsstufe."""

    def __init__(self):
        self.brain: Brain | None = None
        self.difficulty = ""
        self.profile = config.DEFAULT_PROFILE
        self.ticks = 0

    def handle(self, message: dict) -> dict:
        """Verarbeitet eine Nachricht und liefert die Antwort (ohne Netzwerk testbar)."""
        kind = message["type"]
        if kind == "hello":
            return self._hello(message)
        if self.brain is None:
            return protocol.error_message("Zuerst 'hello' senden")
        if kind == "tick":
            return self._tick(message)
        if kind == "end":
            return self._end(message)
        return protocol.error_message(f"Unerwartete Nachricht: {kind}")

    def _hello(self, message: dict) -> dict:
        difficulty = message.get("difficulty")
        if difficulty not in config.DIFFICULTIES:
            return protocol.error_message(f"Unbekannte Schwierigkeit: {difficulty}")
        self.difficulty = difficulty
        self.profile = str(message.get("profile") or config.DEFAULT_PROFILE)
        self.brain = brain_for_difficulty(difficulty, ActionPredictor.load(profile_path(self.profile)))
        log(f"Neuer Kampf: Stufe {difficulty}, Profil '{self.profile}', "
            f"Modell mit {self.brain.agent.episodes} Trainingskämpfen")
        return {"type": "welcome", "difficulty": difficulty, "episodes": self.brain.agent.episodes,
                "learn_live": self.brain.learning}

    def _tick(self, message: dict) -> dict:
        tick = protocol.tick_input_from_message(message)
        action = self.brain.step(tick)
        self.ticks += 1
        info = self.brain.info.to_dict() if tick.fighting else {}
        return protocol.action_message(message.get("t", 0), action, info)

    def _end(self, message: dict) -> dict:
        outcome = message.get("outcome", "unentschieden")
        reason = message.get("reason", "")
        stats = tuple(float(v) for v in message.get("stats", self.brain.last_stats or (0,) * len(STAT_FIELDS)))
        self.brain.finish(stats, outcome, reason)
        self.brain.predictor.save(profile_path(self.profile))
        if self.brain.learning:
            self.brain.agent.save(model_path(self.difficulty))
        write_live_log(self.difficulty, outcome, reason, stats)
        log(f"Kampf beendet: KI {outcome.upper()} ({reason}). "
            + (f"Modell gespeichert ({self.brain.agent.episodes} Kämpfe)." if self.brain.learning
               else "Vorhersage gespeichert."))
        episodes = self.brain.agent.episodes
        self.brain.reset_match()
        return {"type": "saved", "episodes": episodes, "learned": self.brain.learning}


def write_live_log(difficulty: str, outcome: str, reason: str, stats: tuple[float, ...]) -> None:
    """Eine Zeile pro Kampf gegen einen Menschen (für die Statistik)."""
    path = config.LOG_DIR / "live_kaempfe.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if new_file:
            writer.writerow(["zeit", "stufe", "ergebnis_ki", "grund", "schaden_ki", "schaden_spieler"])
        writer.writerow([datetime.datetime.now().isoformat(timespec="seconds"), difficulty, outcome,
                         reason, round(stats[0], 1), round(stats[1], 1)])


async def handle_connection(websocket) -> None:
    session = Session()
    log("Spiel verbunden.")
    try:
        async for text in websocket:
            try:
                reply = session.handle(protocol.decode(text))
            except protocol.ProtocolError as error:
                reply = protocol.error_message(str(error))
            await websocket.send(protocol.encode(reply))
    except websockets.ConnectionClosed:
        pass
    log("Spiel getrennt.")


async def serve(host: str = config.SERVER_HOST, port: int = config.SERVER_PORT,
                ready: asyncio.Event | None = None, stop: asyncio.Event | None = None) -> None:
    """Startet den Server. ready/stop werden in Tests benutzt."""
    async with websockets.serve(handle_connection, host, port, compression=None) as server:
        actual_port = server.sockets[0].getsockname()[1]
        log(f"KI-Server läuft auf ws://{host}:{actual_port}  (Beenden mit Strg+C)")
        serve.port = actual_port
        if ready is not None:
            ready.set()
        await (stop.wait() if stop is not None else asyncio.Future())


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("=" * 60)
    print(f"  {config.GAME_TITLE} - KI-Server")
    print("=" * 60)
    for key in config.DIFFICULTIES:
        status = "vorhanden" if model_path(key).exists() else "fehlt (KI startet untrainiert)"
        print(f"  Modell {key:<10} {status}")
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        log("Server beendet.")
    except OSError as error:
        log(f"Server konnte nicht starten (läuft er schon?): {error}")


if __name__ == "__main__":
    main()
