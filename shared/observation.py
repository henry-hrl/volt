"""Was "sieht" die KI? Diskretisierung des Spielzustands.

Die Engine kennt genaue Zahlen (Abstand 41,7 Pixel, 63,2 HP ...). Für eine Q-TABELLE
brauchen wir aber wenige, klar unterscheidbare Zustände. Deshalb werden die Zahlen in
Stufen eingeteilt, z. B. Abstand -> "nah" / "mittel" / "weit".

Je weniger Stufen, desto kleiner die Tabelle und desto schneller lernt die KI.
Je mehr Stufen, desto genauer kann sie unterscheiden. Das ist ein typischer Kompromiss.
"""

from __future__ import annotations

from dataclasses import dataclass

from shared import config
from shared.actions import Action
from shared.engine import Engine
from shared.fighter import Phase

# Grobe Phase des Gegners (7 Werte). Laufen zählt als "idle", K.O. als "hitstun".
PHASE_LABELS = {
    Phase.IDLE: "idle", Phase.WALK: "idle", Phase.STARTUP: "startup", Phase.ACTIVE: "active",
    Phase.RECOVERY: "recovery", Phase.BLOCK: "block", Phase.DUCK: "duck",
    Phase.HITSTUN: "hitstun", Phase.KO: "hitstun",
}

# Vorhergesagte Gegner-Aktion, zusammengefasst zu 5 Gruppen (hält die Q-Tabelle klein).
PREDICTION_GROUPS = {
    Action.JAB: "jab",
    Action.HOOK: "schwer",
    Action.UPPERCUT: "schwer",
    Action.BLOCK: "block",
    Action.DUCK: "duck",
    Action.STEP_FORWARD: "bewegung",
    Action.STEP_BACK: "bewegung",
}
UNKNOWN_PREDICTION = "bewegung"


def distance_bucket(distance: float) -> str:
    if distance <= config.DISTANCE_NEAR:
        return "nah"
    if distance <= config.DISTANCE_MID:
        return "mittel"
    return "weit"


def level(value: float, maximum: float) -> str:
    """Teilt HP oder Ausdauer in drei Stufen ein."""
    share = value / maximum
    if share > config.LEVEL_HIGH:
        return "hoch"
    if share > config.LEVEL_LOW:
        return "mittel"
    return "niedrig"


@dataclass(frozen=True)
class Situation:
    """Momentaufnahme des Kampfes aus Sicht EINES Kämpfers ("ich" und "Gegner")."""

    distance: float
    my_hp: float
    my_stamina: float
    opp_hp: float
    opp_stamina: float
    opp_phase: Phase

    @staticmethod
    def capture(engine: Engine, me_index: int) -> "Situation":
        me, opp = engine.fighters[me_index], engine.opponent(me_index)
        return Situation(engine.distance, me.hp, me.stamina, opp.hp, opp.stamina, opp.phase)


def observation_key(situation: Situation, predicted: Action | None, tactic: str) -> str:
    """Erzeugt den Zustandsschlüssel für die Q-Tabelle, z. B.
    "nah|hp:hoch|ausdauer:mittel|gegner_hp:hoch|gegner:recovery|vorhersage:jab|AGGRESSIV"
    """
    prediction = PREDICTION_GROUPS.get(predicted, UNKNOWN_PREDICTION)
    return "|".join([
        distance_bucket(situation.distance),
        f"hp:{level(situation.my_hp, config.MAX_HP)}",
        f"ausdauer:{level(situation.my_stamina, config.MAX_STAMINA)}",
        f"gegner_hp:{level(situation.opp_hp, config.MAX_HP)}",
        f"gegner:{PHASE_LABELS[situation.opp_phase]}",
        f"vorhersage:{prediction}",
        tactic,
    ])
