"""Verbindung vom Spiel zum KI-Server (WebSocket) mit Offline-Fallback.

Warum ein eigener Thread?
  Das Spiel muss 60-mal pro Sekunde flüssig zeichnen. Würde es bei jeder Nachricht auf
  den Server warten, könnte es ruckeln. Deshalb läuft die Verbindung in einem
  Hintergrund-Thread. Spiel und Thread tauschen Nachrichten über zwei Warteschlangen aus.

AIController entscheidet, wer die KI spielt:
  * "SERVER"  – der KI-Server (lernt live, speichert nach jedem Kampf)
  * "OFFLINE" – dasselbe ai/brain.py direkt im Spiel, mit dem zuletzt gespeicherten Modell.
                Wird benutzt, wenn der Server nicht läuft, abstürzt oder zu langsam ist.
"""

from __future__ import annotations

import queue
import threading
import time

from ai.brain import DecisionInfo, TickInput, brain_for_difficulty
from ai.predictor import ActionPredictor, profile_path
from ai.q_agent import model_path
from ai.reward import outcome_for, stats_of
from shared import config, protocol
from shared.actions import Action
from shared.engine import Engine, EventKind, GameEvent

AI_INDEX = 1  # Die KI boxt immer rechts


class ServerConnection:
    """Hintergrund-Thread, der Nachrichten zum Server schickt und Antworten einsammelt."""

    CONNECTING, CONNECTED, FAILED, CLOSED = "CONNECTING", "CONNECTED", "FAILED", "CLOSED"

    def __init__(self, difficulty: str, profile: str, host: str = config.SERVER_HOST,
                 port: int = config.SERVER_PORT):
        self.uri = f"ws://{host}:{port}"
        self.hello = protocol.hello(difficulty, profile)
        self.state = self.CONNECTING
        self.welcome: dict | None = None
        self.error = ""
        self.outgoing: queue.Queue = queue.Queue()
        self.incoming: queue.Queue = queue.Queue()
        self.sent = 0
        self.received = 0
        self.last_reply_time = time.monotonic()
        self.thread = threading.Thread(target=self._run, name="KI-Server-Verbindung", daemon=True)
        self.thread.start()

    # ----------------------------------------------------- Spiel-Seite
    def send(self, message: dict) -> None:
        self.sent += 1
        self.outgoing.put(message)

    def poll(self, wait: float = 0.0) -> list[dict]:
        """Alle bisher eingetroffenen Antworten (wartet höchstens 'wait' Sekunden auf die erste)."""
        replies = []
        try:
            if wait > 0 and self.sent > self.received:
                replies.append(self.incoming.get(timeout=wait))
            while True:
                replies.append(self.incoming.get_nowait())
        except queue.Empty:
            pass
        return replies

    @property
    def lagging(self) -> bool:
        """Antwortet der Server zu langsam?"""
        behind = self.sent - self.received
        if behind > config.SERVER_MAX_LAG_TICKS:
            return True
        return behind > 0 and time.monotonic() - self.last_reply_time > config.SERVER_TIMEOUT

    def close(self) -> None:
        self.outgoing.put(None)

    # ------------------------------------------------------ Thread-Seite
    def _run(self) -> None:
        from websockets.sync.client import connect
        try:
            with connect(self.uri, open_timeout=config.SERVER_CONNECT_TIMEOUT, close_timeout=0.2,
                         compression=None) as websocket:
                websocket.send(protocol.encode(self.hello))
                self.welcome = protocol.decode(websocket.recv(timeout=config.SERVER_CONNECT_TIMEOUT))
                if self.welcome["type"] != "welcome":
                    raise ConnectionError(self.welcome.get("message", "kein welcome"))
                self.last_reply_time = time.monotonic()
                self.state = self.CONNECTED
                self._loop(websocket)
                self.state = self.CLOSED
        except Exception as error:  # Server aus, abgestürzt, Zeitüberschreitung ...
            self.error = str(error) or type(error).__name__
            self.state = self.FAILED

    def _loop(self, websocket) -> None:
        while True:
            message = self.outgoing.get()
            if message is None:
                return
            websocket.send(protocol.encode(message))
            reply = protocol.decode(websocket.recv(timeout=config.SERVER_TIMEOUT * 4))
            self.received += 1
            self.last_reply_time = time.monotonic()
            self.incoming.put(reply)


class AIController:
    """Steuert den KI-Boxer – über den Server oder offline im Spiel."""

    def __init__(self, difficulty: str, profile: str = config.DEFAULT_PROFILE,
                 use_server: bool = True, port: int = config.SERVER_PORT):
        self.difficulty = difficulty
        self.profile = profile
        self.mode = "VERBINDE" if use_server else "OFFLINE"
        self.connection = ServerConnection(difficulty, profile, port=port) if use_server else None
        self.brain = None              # lokales Gehirn, wird erst bei Bedarf geladen
        self.info = DecisionInfo()     # letzte Gedanken der KI (für F1)
        self.held_action = Action.NONE
        self.pending_opponent_actions: list[Action] = []
        self.finished = False
        self.saved_reply: dict | None = None
        if not use_server:
            self._offline_brain()      # Modell gleich laden, damit der Kampfstart nicht ruckelt

    # ---------------------------------------------------------- pro Tick
    def choose_action(self, engine: Engine, my_index: int = AI_INDEX) -> Action:
        tick = TickInput.from_engine(engine, AI_INDEX, tuple(self.pending_opponent_actions))
        self.pending_opponent_actions.clear()
        if self.mode == "VERBINDE":
            self._check_connection(tick)
        if self.mode == "SERVER":
            action = self._server_action(engine.tick_count, tick)
            if action is not None:
                return action
        if self.mode == "VERBINDE":
            return Action.NONE  # Intro läuft noch, der Server darf sich kurz Zeit lassen
        return self._offline_brain().step(tick)

    def _check_connection(self, tick: TickInput) -> None:
        state = self.connection.state
        if state == ServerConnection.CONNECTED:
            self.mode = "SERVER"
        elif state == ServerConnection.FAILED or tick.fighting:
            # Server nicht erreichbar oder Kampf beginnt ohne Verbindung -> offline spielen
            self._switch_offline()

    def _server_action(self, t: int, tick: TickInput) -> Action | None:
        connection = self.connection
        if connection.state != ServerConnection.CONNECTED or connection.lagging:
            self._switch_offline()
            return None
        connection.send(protocol.tick_message(t, tick))
        replies = [r for r in connection.poll(wait=config.SERVER_REPLY_WAIT) if r["type"] == "action"]
        if not replies:
            return self.held_action if not self.held_action.is_attack else Action.NONE
        actions = [Action(r["action"]) for r in replies]
        if replies[-1].get("info"):
            self.info = DecisionInfo.from_dict(replies[-1]["info"])
        attacks = [a for a in actions if a.is_attack]
        # Kamen mehrere Antworten auf einmal, darf kein Schlag verloren gehen.
        action = attacks[0] if attacks else actions[-1]
        self.held_action = action
        return action

    def _switch_offline(self) -> None:
        if self.mode != "OFFLINE":
            self.mode = "OFFLINE"
            if self.connection is not None:
                self.connection.close()
        self._offline_brain()

    def _offline_brain(self):
        if self.brain is None:
            self.brain = brain_for_difficulty(self.difficulty,
                                              ActionPredictor.load(profile_path(self.profile)))
        self.info = self.brain.info
        return self.brain

    def on_events(self, events: list[GameEvent], engine: Engine) -> None:
        for event in events:
            if event.kind is EventKind.ACTION and event.attacker != AI_INDEX:
                self.pending_opponent_actions.append(event.action)

    # -------------------------------------------------------- Kampfende
    def end_match(self, engine: Engine, save: bool = True) -> None:
        """Kampf vorbei: Server (oder lokales Gehirn) bewertet und speichert das Gelernte."""
        if self.finished:
            return
        self.finished = True
        stats = stats_of(engine, AI_INDEX)
        outcome = outcome_for(engine, AI_INDEX)
        if self.mode == "SERVER" and not save:
            self.connection.close()   # z. B. Smoke-Test: der Server soll nichts speichern
            return
        if self.mode == "SERVER" and not self.connection.lagging:
            self.connection.send(protocol.end_message(outcome, engine.result_reason, stats))
            deadline = time.monotonic() + 1.0   # kurz auf die Bestätigung warten
            while self.saved_reply is None and time.monotonic() < deadline:
                for reply in self.connection.poll(wait=0.05):
                    if reply["type"] == "saved":
                        self.saved_reply = reply
            self.connection.close()
            if self.saved_reply is not None:
                return
            self.mode = "OFFLINE"   # keine Bestätigung -> lieber lokal speichern
        brain = self._offline_brain()
        brain.finish(stats, outcome, engine.result_reason)
        if save:
            brain.predictor.save(profile_path(self.profile))
            if brain.learning:
                brain.agent.save(model_path(self.difficulty))

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
