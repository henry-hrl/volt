"""Tabellarisches Q-Learning.

Die KI führt eine Tabelle Q(Zustand, Aktion): "Wie gut ist es, in diesem Zustand
diese Aktion zu machen?" Am Anfang stehen überall Nullen. Nach jeder Entscheidung
wird der Wert mit der Q-Learning-Formel verbessert:

    Q(s, a) <- Q(s, a) + α · ( r + γ · max Q(s', a') - Q(s, a) )

    s  = Zustand vorher, a = gewählte Aktion, r = Belohnung danach
    s' = neuer Zustand, max Q(s', a') = Wert der besten Aktion im neuen Zustand
    α  = Lernrate (wie stark wir den alten Wert korrigieren)
    γ  = Diskontfaktor (wie wichtig die Zukunft ist)

Entscheiden mit "epsilon-greedy":
    Mit Wahrscheinlichkeit ε wird zufällig ausprobiert (Erkunden),
    sonst wird die Aktion mit dem höchsten Q-Wert genommen (Ausnutzen).

Die Tabelle ist ein Dictionary und wird als lesbare JSON-Datei gespeichert.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from shared import config
from shared.actions import Action


class QAgent:
    def __init__(self, alpha: float = config.Q_ALPHA, gamma: float = config.Q_GAMMA,
                 epsilon: float = 0.1, seed: int | None = None):
        self.alpha = alpha
        self.gamma = gamma
        self.epsilon = epsilon
        self.q: dict[str, dict[str, float]] = {}   # Zustand -> {Aktion: Q-Wert}
        self.episodes = 0                          # Anzahl Trainingskämpfe
        self.rng = random.Random(seed)

    # ------------------------------------------------------------- Abfragen
    def value(self, state: str, action: Action) -> float:
        return self.q.get(state, {}).get(action.value, 0.0)

    def q_values(self, state: str, allowed: tuple[Action, ...]) -> dict[Action, float]:
        return {a: self.value(state, a) for a in allowed}

    def best_action(self, state: str, allowed: tuple[Action, ...]) -> Action:
        """Aktion mit dem höchsten Q-Wert; bei Gleichstand zufällig unter den besten."""
        values = self.q_values(state, allowed)
        best = max(values.values())
        candidates = [a for a in allowed if values[a] == best]
        return self.rng.choice(candidates)

    def choose(self, state: str, allowed: tuple[Action, ...], epsilon: float | None = None) -> Action:
        """Epsilon-greedy: meistens die beste Aktion, manchmal eine zufällige."""
        return self.choose_explained(state, allowed, epsilon)[0]

    def choose_explained(self, state: str, allowed: tuple[Action, ...],
                         epsilon: float | None = None) -> tuple[Action, bool]:
        """Wie choose(), sagt aber zusätzlich, ob zufällig erkundet wurde."""
        eps = self.epsilon if epsilon is None else epsilon
        if self.rng.random() < eps:
            return self.rng.choice(allowed), True
        return self.best_action(state, allowed), False

    # --------------------------------------------------------------- Lernen
    def update(self, state: str, action: Action, reward: float, next_state: str | None,
               next_allowed: tuple[Action, ...] = ()) -> float:
        """Ein Q-Learning-Schritt. next_state=None bedeutet: Kampf vorbei (keine Zukunft).
        Gibt den neuen Q-Wert zurück."""
        old = self.value(state, action)
        future = 0.0
        if next_state is not None and next_allowed:
            future = max(self.value(next_state, a) for a in next_allowed)
        target = reward + self.gamma * future
        new = old + self.alpha * (target - old)
        self.q.setdefault(state, {})[action.value] = new
        return new

    # ------------------------------------------------------------ Speichern
    def to_dict(self) -> dict:
        return {"alpha": self.alpha, "gamma": self.gamma, "epsilon": self.epsilon,
                "episodes": self.episodes, "q": self.q}

    @classmethod
    def from_dict(cls, data: dict) -> "QAgent":
        agent = cls(data.get("alpha", config.Q_ALPHA), data.get("gamma", config.Q_GAMMA),
                    data.get("epsilon", 0.1))
        agent.episodes = data.get("episodes", 0)
        agent.q = {state: dict(values) for state, values in data.get("q", {}).items()}
        return agent

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.to_dict(), indent=1, ensure_ascii=False, sort_keys=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)  # erst fertig schreiben, dann ersetzen -> nie eine halbe Datei

    @classmethod
    def load(cls, path: Path) -> "QAgent":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def load_or_new(cls, path: Path, **kwargs) -> "QAgent":
        path = Path(path)
        return cls.load(path) if path.exists() else cls(**kwargs)


def model_path(difficulty: str) -> Path:
    """Speicherort der Q-Tabelle einer Schwierigkeitsstufe."""
    return config.MODEL_DIR / f"{difficulty}.json"
