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

# Name der Schläge in den Zustandsschlüsseln. Wichtig: Haken und Uppercut müssen
# unterscheidbar sein – gegen den Haken hilft Ducken, gegen den Uppercut ist Ducken falsch!
ATTACK_NAMES = {Action.JAB: "jab", Action.HOOK: "haken", Action.UPPERCUT: "uppercut"}

# Vorhergesagte Gegner-Aktion, zusammengefasst zu 6 Gruppen (hält die Q-Tabelle klein).
PREDICTION_GROUPS = {
    Action.JAB: "jab",
    Action.HOOK: "haken",
    Action.UPPERCUT: "uppercut",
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
    opp_attack: Action | None = None   # welchen Schlag der Gegner gerade ausführt (oder None)

    @staticmethod
    def capture(engine: Engine, me_index: int) -> "Situation":
        me, opp = engine.fighters[me_index], engine.opponent(me_index)
        return Situation(engine.distance, me.hp, me.stamina, opp.hp, opp.stamina, opp.phase,
                         opp.current_attack)


def opponent_label(situation: Situation) -> str:
    """Phase des Gegners; beim Ausholen und Zuschlagen mit Schlagart, z. B. "startup_uppercut"."""
    label = PHASE_LABELS[situation.opp_phase]
    if situation.opp_phase in (Phase.STARTUP, Phase.ACTIVE) and situation.opp_attack in ATTACK_NAMES:
        label += "_" + ATTACK_NAMES[situation.opp_attack]
    return label


def observation_key(situation: Situation, predicted: Action | None, tactic: str) -> str:
    """Erzeugt den Zustandsschlüssel für die Q-Tabelle, z. B.
    "nah|ausdauer:mittel|gegner:startup_haken|vorhersage:jab|AGGRESSIV"
    """
    prediction = PREDICTION_GROUPS.get(predicted, UNKNOWN_PREDICTION)
    # Die HP stehen bewusst NICHT im Schlüssel: Den HP-Unterschied berücksichtigt schon der
    # taktische Automat (Signal RUECKSTAND -> DEFENSIV). So bleibt die Tabelle klein
    # (3 x 3 x 11 x 6 x 4 = 2376 mögliche Zustände) und die KI lernt viel schneller.
    return "|".join([
        distance_bucket(situation.distance),
        f"ausdauer:{level(situation.my_stamina, config.MAX_STAMINA)}",
        f"gegner:{opponent_label(situation)}",
        f"vorhersage:{prediction}",
        tactic,
    ])
