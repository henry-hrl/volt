"""Liest die Daten für den Statistik-Bildschirm aus den Dateien von Spiel und Training.

  server/logs/training_<stufe>.csv  – eine Zeile pro Trainingskampf (vom Trainer)
  server/logs/training_summary.json – Siegquoten jeder Stufe gegen die Bots
  server/logs/live_kaempfe.csv      – eine Zeile pro Kampf gegen einen Menschen (vom Spiel)
  server/models/<stufe>.json        – die Q-Tabellen (Anzahl Kämpfe und Zustände)
  server/models/profiles/*.json     – Vorhersage-Statistik des Spielers

Fehlt eine Datei, gibt es einfach leere Werte – der Bildschirm zeigt dann einen Hinweis.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field

from ai.predictor import profile_path
from ai.q_agent import model_path
from shared import config
from shared.actions import Action


@dataclass
class TrainingLog:
    episodes: list[int] = field(default_factory=list)
    wins: list[float] = field(default_factory=list)       # 1 = Sieg, 0 = sonst
    rewards: list[float] = field(default_factory=list)
    phases: list[tuple[int, str]] = field(default_factory=list)  # (erste Episode, Phase)

    @property
    def empty(self) -> bool:
        return not self.episodes


def load_training_log(stufe: str = "champion") -> TrainingLog:
    log = TrainingLog()
    path = config.LOG_DIR / f"training_{stufe}.csv"
    if not path.exists():
        return log
    with path.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            try:
                episode = int(row["episode"])
                log.wins.append(1.0 if row["ergebnis"] == "sieg" else 0.0)
                log.rewards.append(float(row["belohnung"]))
            except (KeyError, ValueError):
                continue  # kaputte Zeile überspringen
            log.episodes.append(episode)
            if not log.phases or log.phases[-1][1] != row["phase"]:
                log.phases.append((episode, row["phase"]))
    return log


def load_summary(stufe: str = "champion") -> dict:
    """Zusammenfassung des letzten Trainings einer Stufe (leer, wenn es keins gibt)."""
    path = config.LOG_DIR / "training_summary.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entry = data.get(stufe, {})
    return entry if isinstance(entry, dict) else {}


@dataclass
class LiveStats:
    matches: int = 0
    ai_wins: int = 0
    player_wins: int = 0

    @property
    def ai_win_rate(self) -> float:
        return self.ai_wins / self.matches if self.matches else 0.0


def load_live_stats() -> LiveStats:
    stats = LiveStats()
    path = config.LOG_DIR / "live_kaempfe.csv"
    if not path.exists():
        return stats
    with path.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            stats.matches += 1
            stats.ai_wins += row.get("ergebnis_ki") == "sieg"
            stats.player_wins += row.get("ergebnis_ki") == "niederlage"
    return stats


def model_overview() -> dict[str, tuple[int, int]]:
    """Stufe -> (Trainingskämpfe, Zustände in der Q-Tabelle). Fehlende Modelle: (0, 0)."""
    overview = {}
    for difficulty in config.DIFFICULTIES:
        try:
            data = json.loads(model_path(difficulty).read_text(encoding="utf-8"))
            overview[difficulty] = (data.get("episodes", 0), len(data.get("q", {})))
        except (OSError, ValueError):
            overview[difficulty] = (0, 0)
    return overview


def favourite_player_action(profile: str = config.DEFAULT_PROFILE) -> tuple[Action | None, float]:
    """Die Aktion, die der Spieler insgesamt am häufigsten macht, und ihr Anteil."""
    try:
        totals = json.loads(profile_path(profile).read_text(encoding="utf-8")).get("totals", {})
    except (OSError, ValueError):
        return None, 0.0
    if not totals:
        return None, 0.0
    name, count = max(totals.items(), key=lambda item: item[1])
    return Action(name), count / sum(totals.values())
