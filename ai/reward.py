"""Belohnung (Reward): Wie gut war die letzte Entscheidung der KI?

Nach jeder Entscheidung schauen wir, was seitdem passiert ist:
  + verursachter Schaden, - erlittener Schaden,
  + geblockte und ausgewichene Schläge, - Schläge ins Leere (verschwendete Ausdauer),
  - eigene Schläge, unter denen der Gegner weggeduckt ist.
Am Kampfende gibt es einen großen Bonus (Sieg) bzw. Malus (Niederlage).
Die Gewichte stehen in config.REWARD.

Die Belohnung wird nur aus Zählern berechnet (nicht aus der Engine selbst). Deshalb
kann sie auch der KI-Server ausrechnen, dem der Client diese Zähler schickt.
"""

from __future__ import annotations

from shared import config
from shared.engine import Engine

# Reihenfolge der Zähler im Tupel "stats"
STAT_FIELDS = ("damage_dealt", "damage_taken", "blocks", "dodges", "whiffs", "punches_dodged")
OUTCOMES = ("sieg", "niederlage", "unentschieden")


def stats_of(engine: Engine, index: int) -> tuple[float, ...]:
    """Die Zähler eines Kämpfers als Tupel (für Reward und Netzwerk)."""
    stats = engine.fighters[index].stats
    return tuple(float(getattr(stats, name)) for name in STAT_FIELDS)


def outcome_for(engine: Engine, index: int) -> str:
    """Kampfergebnis aus Sicht eines Kämpfers: "sieg", "niederlage" oder "unentschieden"."""
    if engine.winner is None:
        return "unentschieden"
    return "sieg" if engine.winner == index else "niederlage"


class RewardTracker:
    """Merkt sich die Zähler beim letzten Aufruf und berechnet die Differenz."""

    def __init__(self):
        self._last: tuple[float, ...] | None = None

    def step_reward(self, stats: tuple[float, ...]) -> float:
        """Belohnung für alles, was seit dem letzten Aufruf passiert ist."""
        if self._last is None:
            self._last = stats
            return 0.0
        dealt, taken, blocks, dodges, whiffs, dodged = (
            now - last for now, last in zip(stats, self._last))
        self._last = stats
        w = config.REWARD
        return (w["damage_dealt"] * dealt + w["damage_taken"] * taken + w["block"] * blocks
                + w["dodge"] * dodges + w["whiff"] * whiffs + w["punch_dodged"] * dodged)

    @staticmethod
    def final_reward(outcome: str, reason: str) -> float:
        """Bonus/Malus für das Kampfergebnis (0 bei Unentschieden)."""
        if outcome == "unentschieden":
            return 0.0
        won = outcome == "sieg"
        if reason == "KO":
            return config.REWARD["win_ko"] if won else config.REWARD["lose_ko"]
        return config.REWARD["win_points"] if won else config.REWARD["lose_points"]
