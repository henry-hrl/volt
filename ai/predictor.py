"""Markov-/N-Gramm-Vorhersage: Was macht der Spieler als Nächstes?

Idee (wie die Wortvorschläge auf dem Handy):
  Wir zählen, welche Aktion der Spieler nach seinen letzten Aktionen gemacht hat.
  Beispiel: Nach "JAB, JAB" kam 6-mal "HAKEN" und 2-mal "DUCKEN".
  -> Wahrscheinlichkeit für HAKEN = 6 / 8 = 75 %.

Das ist eine Markov-Kette:
  * Ordnung 1: Die nächste Aktion hängt nur von der LETZTEN Aktion ab.
  * Ordnung 2: Sie hängt von den letzten ZWEI Aktionen ab (genauer, braucht aber mehr Daten).

"Back-off": Gibt es für die letzten zwei Aktionen noch zu wenig Beobachtungen, nehmen wir
die Statistik für nur die letzte Aktion. Reicht auch die nicht, die Gesamthäufigkeiten.

Gezählt werden nur echte Entscheidungen (Schlag, Block, Ducken, Schritt), nicht "nichts tun".
"""

from __future__ import annotations

import json
from pathlib import Path

from shared import config
from shared.actions import Action

TRACKED_ACTIONS = (Action.JAB, Action.HOOK, Action.UPPERCUT, Action.BLOCK, Action.DUCK,
                   Action.STEP_FORWARD, Action.STEP_BACK)


class ActionPredictor:
    def __init__(self):
        self.order1: dict[str, dict[str, int]] = {}   # letzte Aktion -> {nächste: Anzahl}
        self.order2: dict[str, dict[str, int]] = {}   # "vorletzte>letzte" -> {nächste: Anzahl}
        self.totals: dict[str, int] = {}              # Gesamthäufigkeit jeder Aktion
        self.history: list[str] = []                  # letzte zwei Aktionen

    # ------------------------------------------------------------- Lernen
    def observe(self, action: Action) -> None:
        """Merkt sich eine neue Aktion des Spielers und zählt die Übergänge mit."""
        if action not in TRACKED_ACTIONS:
            return
        name = action.value
        if len(self.history) >= 1:
            self._count(self.order1, self.history[-1], name)
        if len(self.history) >= 2:
            self._count(self.order2, self._context2(), name)
        self.totals[name] = self.totals.get(name, 0) + 1
        self.history = (self.history + [name])[-2:]

    @staticmethod
    def _count(table: dict, context: str, name: str) -> None:
        counts = table.setdefault(context, {})
        counts[name] = counts.get(name, 0) + 1

    def _context2(self) -> str:
        return f"{self.history[-2]}>{self.history[-1]}"

    def reset_history(self) -> None:
        """Neuer Kampf: Die Statistik bleibt, nur die "letzten Aktionen" werden vergessen."""
        self.history = []

    # ------------------------------------------------------------ Vorhersage
    def _best_counts(self) -> tuple[dict[str, int], str]:
        """Wählt die genaueste Statistik, für die es genug Daten gibt (Back-off)."""
        minimum = config.PREDICTOR_MIN_COUNT
        if len(self.history) >= 2:
            counts = self.order2.get(self._context2(), {})
            if sum(counts.values()) >= minimum:
                return counts, "ordnung 2"
        if self.history:
            counts = self.order1.get(self.history[-1], {})
            if sum(counts.values()) >= minimum:
                return counts, "ordnung 1"
        return self.totals, "gesamt"

    def probabilities(self) -> dict[Action, float]:
        """Wahrscheinlichkeit jeder Aktion (mit Laplace-Glättung, Summe = 1)."""
        counts, _ = self._best_counts()
        alpha = config.PREDICTOR_SMOOTHING
        total = sum(counts.values()) + alpha * len(TRACKED_ACTIONS)
        return {a: (counts.get(a.value, 0) + alpha) / total for a in TRACKED_ACTIONS}

    def predict(self) -> tuple[Action | None, float]:
        """Wahrscheinlichste nächste Aktion und ihre Wahrscheinlichkeit.
        Ohne jede Beobachtung: (None, 0.0) – die KI weiß noch nichts über den Spieler."""
        if not self.totals:
            return None, 0.0
        probs = self.probabilities()
        best = max(TRACKED_ACTIONS, key=lambda a: probs[a])  # bei Gleichstand: erste in der Liste
        return best, probs[best]

    @property
    def source(self) -> str:
        """Welche Statistik gerade benutzt wird (für die Anzeige)."""
        return self._best_counts()[1]

    # ------------------------------------------------------------ Speichern
    def to_dict(self) -> dict:
        return {"order1": self.order1, "order2": self.order2, "totals": self.totals}

    @classmethod
    def from_dict(cls, data: dict) -> "ActionPredictor":
        predictor = cls()
        predictor.order1 = data.get("order1", {})
        predictor.order2 = data.get("order2", {})
        predictor.totals = data.get("totals", {})
        return predictor

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "ActionPredictor":
        path = Path(path)
        if not path.exists():
            return cls()
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def profile_path(profile: str = config.DEFAULT_PROFILE) -> Path:
    """Speicherort der Statistik eines Spielerprofils."""
    return config.PROFILE_DIR / f"{profile}.json"
