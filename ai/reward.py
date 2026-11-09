"""Belohnung (Reward): Wie gut war die letzte Entscheidung der KI?

Nach jeder Entscheidung schauen wir, was seitdem passiert ist:
  + verursachter Schaden, - erlittener Schaden,
  + geblockte und ausgewichene Schläge, - Schläge ins Leere (verschwendete Ausdauer).
Am Kampfende gibt es einen großen Bonus (Sieg) bzw. Malus (Niederlage).
Die Gewichte stehen in config.REWARD.
"""

from __future__ import annotations

from shared import config
from shared.engine import Engine


class RewardTracker:
    """Merkt sich die Statistik beim letzten Aufruf und berechnet die Differenz."""

    def __init__(self, me_index: int):
        self.me_index = me_index
        self._last = None

    def _snapshot(self, engine: Engine) -> tuple:
        me = engine.fighters[self.me_index].stats
        return me.damage_dealt, me.damage_taken, me.blocks, me.dodges, me.whiffs

    def reset(self, engine: Engine) -> None:
        self._last = self._snapshot(engine)

    def step_reward(self, engine: Engine) -> float:
        """Belohnung für alles, was seit dem letzten Aufruf passiert ist."""
        now = self._snapshot(engine)
        if self._last is None:
            self._last = now
            return 0.0
        dealt, taken, blocks, dodges, whiffs = (n - l for n, l in zip(now, self._last))
        self._last = now
        w = config.REWARD
        return (w["damage_dealt"] * dealt + w["damage_taken"] * taken + w["block"] * blocks
                + w["dodge"] * dodges + w["whiff"] * whiffs)

    def final_reward(self, engine: Engine) -> float:
        """Bonus/Malus für das Kampfergebnis (0 bei Unentschieden)."""
        if engine.winner is None:
            return 0.0
        won = engine.winner == self.me_index
        if engine.result_reason == "KO":
            return config.REWARD["win_ko"] if won else config.REWARD["lose_ko"]
        return config.REWARD["win_points"] if won else config.REWARD["lose_points"]
