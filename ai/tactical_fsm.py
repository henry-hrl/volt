"""Der taktische Automat der KI (Ebene 2).

Der Kämpfer-Automat (Ebene 1) sagt, WAS ein Boxer gerade körperlich tut.
Dieser Automat entscheidet, WELCHE STRATEGIE die KI gerade verfolgt:

    AGGRESSIV  – nach vorne gehen und schlagen
    DEFENSIV   – Abstand halten, blocken, ausweichen
    KONTER     – der Gegner hat eine Lücke: sofort zuschlagen
    ERHOLEN    – Ausdauer ist fast leer: zurückgehen und durchatmen

Eingaben des Automaten sind "Signale", die aus der Kampfsituation berechnet werden
(z. B. AUSDAUER_NIEDRIG). Die Übergangsfunktion ist wieder eine Tabelle:
    δ(Zustand, Signal) = Folgezustand

Jeder Zustand erlaubt nur bestimmte Aktionen, und ein Reichweiten-Filter streicht Schläge,
die den Gegner gar nicht erreichen können. Das Q-Learning wählt dann die beste Aktion
INNERHALB dieser Auswahl. So arbeiten Automat, Regeln und Lernen zusammen.
"""

from __future__ import annotations

from enum import Enum

from shared import config
from shared.actions import ATTACK_ACTIONS, Action, attack_spec
from shared.fighter import Phase
from shared.observation import Situation


class Tactic(Enum):
    AGGRESSIV = "AGGRESSIV"
    DEFENSIV = "DEFENSIV"
    KONTER = "KONTER"
    ERHOLEN = "ERHOLEN"


class Signal(Enum):
    """Eingaben des taktischen Automaten, berechnet aus der Situation."""

    AUSDAUER_NIEDRIG = "AUSDAUER_NIEDRIG"   # eigene Ausdauer fast leer
    AUSDAUER_OK = "AUSDAUER_OK"             # eigene Ausdauer wieder gut gefüllt
    LUECKE = "LUECKE"                       # Gegner in Recovery oder Hitstun
    KEINE_LUECKE = "KEINE_LUECKE"
    RUECKSTAND = "RUECKSTAND"               # deutlich weniger HP als der Gegner
    AUFGEHOLT = "AUFGEHOLT"                 # HP wieder etwa gleich (oder mehr)


# Erklärung der Signale in Worten (für die Automaten-Ansicht)
SIGNAL_TEXT = {
    Signal.AUSDAUER_NIEDRIG: "AUSDAUER FAST LEER",
    Signal.AUSDAUER_OK: "AUSDAUER WIEDER AUFGEFÜLLT",
    Signal.LUECKE: "GEGNER HAT EINE LÜCKE",
    Signal.KEINE_LUECKE: "LÜCKE IST ZU",
    Signal.RUECKSTAND: "DEUTLICH WENIGER HP",
    Signal.AUFGEHOLT: "HP WIEDER AUFGEHOLT",
}

# Reihenfolge, in der die Signale geprüft werden: das erste passende gewinnt.
SIGNAL_PRIORITY = (Signal.AUSDAUER_NIEDRIG, Signal.LUECKE, Signal.KEINE_LUECKE,
                   Signal.AUSDAUER_OK, Signal.RUECKSTAND, Signal.AUFGEHOLT)

# Die Übergangstabelle δ(Zustand, Signal) -> Folgezustand
TRANSITIONS = {
    (Tactic.AGGRESSIV, Signal.AUSDAUER_NIEDRIG): Tactic.ERHOLEN,
    (Tactic.AGGRESSIV, Signal.LUECKE): Tactic.KONTER,
    (Tactic.AGGRESSIV, Signal.RUECKSTAND): Tactic.DEFENSIV,
    (Tactic.DEFENSIV, Signal.AUSDAUER_NIEDRIG): Tactic.ERHOLEN,
    (Tactic.DEFENSIV, Signal.LUECKE): Tactic.KONTER,
    (Tactic.DEFENSIV, Signal.AUFGEHOLT): Tactic.AGGRESSIV,
    (Tactic.KONTER, Signal.AUSDAUER_NIEDRIG): Tactic.ERHOLEN,
    (Tactic.KONTER, Signal.KEINE_LUECKE): Tactic.AGGRESSIV,
    (Tactic.ERHOLEN, Signal.AUSDAUER_OK): Tactic.AGGRESSIV,
}

# Erlaubte Aktionen pro taktischem Zustand
ALLOWED_ACTIONS = {
    Tactic.AGGRESSIV: (Action.STEP_FORWARD, Action.JAB, Action.HOOK, Action.UPPERCUT, Action.DUCK),
    Tactic.DEFENSIV: (Action.STEP_BACK, Action.BLOCK, Action.DUCK, Action.JAB, Action.NONE),
    Tactic.KONTER: (Action.JAB, Action.HOOK, Action.UPPERCUT, Action.STEP_FORWARD),
    Tactic.ERHOLEN: (Action.STEP_BACK, Action.BLOCK, Action.NONE),
}


def allowed_actions_for(tactic: Tactic, situation: Situation) -> tuple[Action, ...]:
    """Erlaubte Aktionen des Zustands, zusätzlich gefiltert nach dem Abstand ("Reichweiten-Filter"):
      * Ein Schlag ist nur erlaubt, wenn der Gegner in seiner Reichweite ist
        (sonst wäre es ein Schlag ins Leere).
      * Ducken ist nur sinnvoll, wenn der Gegner nah genug ist, um überhaupt zu treffen.
      * Duckt sich der Gegner, gehen Jab und Haken über ihn hinweg – dann hilft nur der Uppercut
        (er trifft geduckte Gegner sogar doppelt). Ist der zu weit weg, geht die KI näher heran.
    Bleibt nichts übrig (z. B. AGGRESSIV, aber der Gegner steht weit weg), geht die KI auf ihn zu."""
    tolerance = config.AI_REACH_TOLERANCE
    longest_reach = max(attack_spec(a).reach for a in ATTACK_ACTIONS)
    allowed = []
    for action in ALLOWED_ACTIONS[tactic]:
        if action.is_attack and situation.distance > attack_spec(action).reach + tolerance:
            continue
        if situation.opp_phase is Phase.DUCK and action in (Action.JAB, Action.HOOK):
            continue
        if action is Action.DUCK and situation.distance > longest_reach + tolerance:
            continue
        allowed.append(action)
    if situation.opp_phase is Phase.DUCK and Action.UPPERCUT not in allowed             and tactic in (Tactic.AGGRESSIV, Tactic.KONTER) and Action.STEP_FORWARD not in allowed:
        allowed.append(Action.STEP_FORWARD)   # näher ran, um den Uppercut anzubringen
    if not allowed:
        allowed = [Action.STEP_FORWARD] if tactic in (Tactic.AGGRESSIV, Tactic.KONTER) else [Action.NONE]
    return tuple(allowed)


def active_signals(situation: Situation) -> set[Signal]:
    """Berechnet, welche Signale in der aktuellen Situation gelten."""
    signals = set()
    if situation.my_stamina < config.TACTIC_LOW_STAMINA:
        signals.add(Signal.AUSDAUER_NIEDRIG)
    if situation.my_stamina >= config.TACTIC_STAMINA_OK:
        signals.add(Signal.AUSDAUER_OK)
    if situation.opp_phase in (Phase.RECOVERY, Phase.HITSTUN):
        signals.add(Signal.LUECKE)
    else:
        signals.add(Signal.KEINE_LUECKE)
    if situation.my_hp + config.TACTIC_BEHIND_HP < situation.opp_hp:
        signals.add(Signal.RUECKSTAND)
    if situation.my_hp + config.TACTIC_CAUGHT_UP_HP >= situation.opp_hp:
        signals.add(Signal.AUFGEHOLT)
    return signals


class TacticalFSM:
    """Hält den aktuellen taktischen Zustand und zählt, wie oft welcher Übergang genutzt wurde."""

    def __init__(self, start: Tactic = Tactic.AGGRESSIV):
        self.state = start
        self.transition_counts: dict[tuple[Tactic, Tactic], int] = {}
        self.last_signal: Signal | None = None
        self.last_transition: tuple[Tactic, Tactic] | None = None

    def update(self, situation: Situation) -> Tactic:
        """Prüft die Signale der Reihe nach und führt den ersten passenden Übergang aus."""
        signals = active_signals(situation)
        for signal in SIGNAL_PRIORITY:
            if signal in signals and (self.state, signal) in TRANSITIONS:
                target = TRANSITIONS[(self.state, signal)]
                key = (self.state, target)
                self.transition_counts[key] = self.transition_counts.get(key, 0) + 1
                self.last_signal = signal
                self.last_transition = key
                self.state = target
                break
        return self.state

    @property
    def allowed_actions(self) -> tuple[Action, ...]:
        return ALLOWED_ACTIONS[self.state]

    def reset(self) -> None:
        """Neuer Kampf: zurück zum Startzustand (die Zähler bleiben für die Anzeige)."""
        self.state = Tactic.AGGRESSIV
