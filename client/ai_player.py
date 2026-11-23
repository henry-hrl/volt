"""Volt im Kampf gegen den Menschen – direkt im Spiel.

Das Gehirn (ai/brain.py) läuft im Spiel selbst: jeden Tick eine Beobachtung rein, eine Aktion
raus. Nach dem Kampf:
  * bewertet die KI ihre letzte Entscheidung mit dem Ergebnis,
  * speichert sie, was sie gelernt hat (Champion: Q-Tabelle, alle Stufen: Vorhersage-Statistik
    über das Spielerprofil),
  * kommt eine Zeile ins Kampf-Protokoll (server/logs/live_kaempfe.csv) für die KI-Statistik.
Zusätzlich schickt die Kampf-Szene den Kampf an den Mehrspieler-Server, wo der Champion aus allen
Kämpfen weiterlernt (client/champion_sync.py, server/live_training.py).
"""

from __future__ import annotations

import csv
import datetime

from ai.brain import TickInput, brain_for_difficulty
from ai.predictor import ActionPredictor, profile_path
from ai.q_agent import model_path
from ai.reward import outcome_for, stats_of
from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind, GameEvent

AI_INDEX = 1  # Die KI boxt immer rechts


class AIPlayer:
    """Steuert den KI-Boxer (rechts) mit dem Modell der gewählten Schwierigkeitsstufe."""

    def __init__(self, difficulty: str, profile: str = config.DEFAULT_PROFILE):
        self.difficulty = difficulty
        self.profile = profile
        self.brain = brain_for_difficulty(difficulty, ActionPredictor.load(profile_path(profile)))
        self.pending_opponent_actions: list[Action] = []
        self.finished = False

    @property
    def info(self):
        """Was die KI zuletzt "gedacht" hat (für die DEBUG-Ansicht)."""
        return self.brain.info

    def choose_action(self, engine: Engine, my_index: int = AI_INDEX) -> Action:
        tick = TickInput.from_engine(engine, AI_INDEX, tuple(self.pending_opponent_actions))
        self.pending_opponent_actions.clear()
        return self.brain.step(tick)

    def on_events(self, events: list[GameEvent], engine: Engine) -> None:
        for event in events:
            if event.kind is EventKind.ACTION and event.attacker != AI_INDEX:
                self.pending_opponent_actions.append(event.action)

    def end_match(self, engine: Engine, save: bool = True) -> None:
        """Kampf vorbei: bewerten und (außer im Smoke-Test) Gelerntes speichern."""
        if self.finished:
            return
        self.finished = True
        stats, outcome = stats_of(engine, AI_INDEX), outcome_for(engine, AI_INDEX)
        self.brain.finish(stats, outcome, engine.result_reason)
        if not save:
            return
        self.brain.predictor.save(profile_path(self.profile))
        if self.brain.learning:
            self.brain.agent.save(model_path(self.difficulty))
        write_live_log(self.difficulty, outcome, engine.result_reason, stats)

    def close(self) -> None:
        """Nichts zu schließen – gibt es, damit die Kampf-Szene einheitlich aufräumen kann."""


def write_live_log(difficulty: str, outcome: str, reason: str, stats: tuple[float, ...]) -> None:
    """Eine Zeile pro Kampf gegen einen Menschen (für die KI-Statistik)."""
    path = config.LOG_DIR / "live_kaempfe.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if new_file:
            writer.writerow(["zeit", "stufe", "ergebnis_ki", "grund", "schaden_ki", "schaden_spieler"])
        writer.writerow([datetime.datetime.now().isoformat(timespec="seconds"), difficulty, outcome,
                         reason, round(stats[0], 1), round(stats[1], 1)])
