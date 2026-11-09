"""Die Aktionen, die ein Kämpfer wählen kann.

Spieler (Tastatur) und KI benutzen genau dieselben Aktionen. Das ist wichtig,
damit die KI keine "Sonderrechte" hat und dieselben Regeln für beide gelten.
"""

from dataclasses import dataclass
from enum import Enum

from shared import config


class Action(Enum):
    """Eingabe eines Kämpfers für einen Tick (die "Eingabe" des Automaten)."""

    NONE = "NONE"                  # Nichts tun / stehen bleiben
    STEP_FORWARD = "STEP_FORWARD"  # Schritt zum Gegner hin
    STEP_BACK = "STEP_BACK"        # Schritt vom Gegner weg
    JAB = "JAB"
    HOOK = "HOOK"
    UPPERCUT = "UPPERCUT"
    BLOCK = "BLOCK"
    DUCK = "DUCK"

    @property
    def is_attack(self) -> bool:
        """True für Schläge (Jab, Haken, Uppercut)."""
        return self in ATTACK_ACTIONS


ATTACK_ACTIONS = (Action.JAB, Action.HOOK, Action.UPPERCUT)

# Deutsche Anzeigenamen (für HUD, KI-Anzeige und Statistik)
ACTION_LABELS = {
    Action.NONE: "WARTEN",
    Action.STEP_FORWARD: "VOR",
    Action.STEP_BACK: "ZURÜCK",
    Action.JAB: "JAB",
    Action.HOOK: "HAKEN",
    Action.UPPERCUT: "UPPERCUT",
    Action.BLOCK: "BLOCKEN",
    Action.DUCK: "DUCKEN",
}


@dataclass(frozen=True)
class AttackSpec:
    """Eigenschaften eines Schlags, gelesen aus config.ATTACKS."""

    startup: int
    active: int
    recovery: int
    damage: float
    reach: float
    stamina_cost: float
    block_factor: float
    hitstun: int


def attack_spec(action: Action) -> AttackSpec:
    """Liefert die Werte eines Schlags aus der Konfiguration.

    Wird bei jedem Aufruf frisch gelesen, damit Änderungen in config.py
    (z. B. in Tests) sofort wirken.
    """
    if not action.is_attack:
        raise ValueError(f"{action} ist kein Schlag")
    return AttackSpec(**config.ATTACKS[action.value])
