"""Der Kämpfer als endlicher Automat (Ebene 1 der Automaten im Projekt).

Ein endlicher Automat besteht aus:
  * einer endlichen Menge von ZUSTÄNDEN       -> FighterState
  * einer Menge von EINGABEN (Auslösern)       -> Action (Tasten/KI) und Event (Timer, Treffer)
  * einer ÜBERGANGSFUNKTION                    -> die Tabelle TRANSITIONS
  * einem STARTZUSTAND                         -> FighterState.IDLE

Die Übergangsfunktion ist bewusst eine Tabelle (Dictionary) und KEINE Kette aus
if-Abfragen. So kann man sie ausdrucken, als Diagramm zeichnen und im Unterricht
mit der formalen Definition eines Automaten vergleichen:
    δ(Zustand, Eingabe) = Folgezustand
Gibt es für (Zustand, Eingabe) keinen Eintrag, passiert nichts (der Kämpfer
ist z. B. mitten im Schlag und kann nicht reagieren).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from shared import config
from shared.actions import ATTACK_ACTIONS, Action, attack_spec


class FighterState(Enum):
    """Alle Zustände des Kämpfer-Automaten."""

    IDLE = "IDLE"
    WALK_FORWARD = "WALK_FORWARD"
    WALK_BACK = "WALK_BACK"
    BLOCK = "BLOCK"
    DUCK = "DUCK"
    JAB_STARTUP = "JAB_STARTUP"
    JAB_ACTIVE = "JAB_ACTIVE"
    JAB_RECOVERY = "JAB_RECOVERY"
    HOOK_STARTUP = "HOOK_STARTUP"
    HOOK_ACTIVE = "HOOK_ACTIVE"
    HOOK_RECOVERY = "HOOK_RECOVERY"
    UPPERCUT_STARTUP = "UPPERCUT_STARTUP"
    UPPERCUT_ACTIVE = "UPPERCUT_ACTIVE"
    UPPERCUT_RECOVERY = "UPPERCUT_RECOVERY"
    HITSTUN = "HITSTUN"
    KO = "KO"


class Event(Enum):
    """Auslöser, die NICHT vom Spieler kommen, sondern von der Engine."""

    TIMER_DONE = "TIMER_DONE"      # Die Dauer des aktuellen Zustands ist abgelaufen
    HIT = "HIT"                    # Von einem Schlag getroffen (nicht geblockt)
    BLOCKED_HIT = "BLOCKED_HIT"    # Einen Schlag geblockt
    KNOCKOUT = "KNOCKOUT"          # Lebenspunkte auf 0
    ROUND_RESET = "ROUND_RESET"    # Neue Runde beginnt


class Phase(Enum):
    """Grobe Phase eines Zustands. Die KI "sieht" später nur diese Phase."""

    IDLE = "idle"
    WALK = "walk"
    STARTUP = "startup"
    ACTIVE = "active"
    RECOVERY = "recovery"
    BLOCK = "block"
    DUCK = "duck"
    HITSTUN = "hitstun"
    KO = "ko"


# ---------------------------------------------------------------------------
# Die Übergangstabelle wird aus drei kleinen, gut lesbaren Teiltabellen gebaut.
# ---------------------------------------------------------------------------

# 1) Zustände, in denen der Kämpfer auf Eingaben reagiert ("handlungsfähig").
ACTIONABLE_STATES = (
    FighterState.IDLE,
    FighterState.WALK_FORWARD,
    FighterState.WALK_BACK,
    FighterState.BLOCK,
    FighterState.DUCK,
)

# 2) Welche Eingabe führt aus einem handlungsfähigen Zustand wohin?
INPUT_TARGETS = {
    Action.NONE: FighterState.IDLE,
    Action.STEP_FORWARD: FighterState.WALK_FORWARD,
    Action.STEP_BACK: FighterState.WALK_BACK,
    Action.BLOCK: FighterState.BLOCK,
    Action.DUCK: FighterState.DUCK,
    Action.JAB: FighterState.JAB_STARTUP,
    Action.HOOK: FighterState.HOOK_STARTUP,
    Action.UPPERCUT: FighterState.UPPERCUT_STARTUP,
}

# 3) Zeitgesteuerte Zustände: Wohin geht es, wenn der Timer abläuft?
TIMER_TARGETS = {
    FighterState.JAB_STARTUP: FighterState.JAB_ACTIVE,
    FighterState.JAB_ACTIVE: FighterState.JAB_RECOVERY,
    FighterState.JAB_RECOVERY: FighterState.IDLE,
    FighterState.HOOK_STARTUP: FighterState.HOOK_ACTIVE,
    FighterState.HOOK_ACTIVE: FighterState.HOOK_RECOVERY,
    FighterState.HOOK_RECOVERY: FighterState.IDLE,
    FighterState.UPPERCUT_STARTUP: FighterState.UPPERCUT_ACTIVE,
    FighterState.UPPERCUT_ACTIVE: FighterState.UPPERCUT_RECOVERY,
    FighterState.UPPERCUT_RECOVERY: FighterState.IDLE,
    FighterState.HITSTUN: FighterState.IDLE,
}


def _build_transition_table() -> dict:
    """Setzt die vollständige Übergangsfunktion δ(Zustand, Eingabe) zusammen."""
    table = {}
    # Eingaben wirken nur in handlungsfähigen Zuständen.
    for state in ACTIONABLE_STATES:
        for action, target in INPUT_TARGETS.items():
            table[(state, action)] = target
    # Timer-Übergänge (Startup -> Active -> Recovery -> Idle, Hitstun -> Idle).
    for state, target in TIMER_TARGETS.items():
        table[(state, Event.TIMER_DONE)] = target
    # Treffer und K.O. wirken in jedem Zustand außer K.O.
    for state in FighterState:
        if state is not FighterState.KO:
            table[(state, Event.HIT)] = FighterState.HITSTUN
            table[(state, Event.KNOCKOUT)] = FighterState.KO
        table[(state, Event.ROUND_RESET)] = FighterState.IDLE
    # Ein geblockter Schlag lässt den Kämpfer im Block.
    table[(FighterState.BLOCK, Event.BLOCKED_HIT)] = FighterState.BLOCK
    return table


TRANSITIONS: dict = _build_transition_table()


# Zuordnung Zustand -> (Phase, zugehöriger Schlag oder None)
STATE_INFO = {
    FighterState.IDLE: (Phase.IDLE, None),
    FighterState.WALK_FORWARD: (Phase.WALK, None),
    FighterState.WALK_BACK: (Phase.WALK, None),
    FighterState.BLOCK: (Phase.BLOCK, None),
    FighterState.DUCK: (Phase.DUCK, None),
    FighterState.JAB_STARTUP: (Phase.STARTUP, Action.JAB),
    FighterState.JAB_ACTIVE: (Phase.ACTIVE, Action.JAB),
    FighterState.JAB_RECOVERY: (Phase.RECOVERY, Action.JAB),
    FighterState.HOOK_STARTUP: (Phase.STARTUP, Action.HOOK),
    FighterState.HOOK_ACTIVE: (Phase.ACTIVE, Action.HOOK),
    FighterState.HOOK_RECOVERY: (Phase.RECOVERY, Action.HOOK),
    FighterState.UPPERCUT_STARTUP: (Phase.STARTUP, Action.UPPERCUT),
    FighterState.UPPERCUT_ACTIVE: (Phase.ACTIVE, Action.UPPERCUT),
    FighterState.UPPERCUT_RECOVERY: (Phase.RECOVERY, Action.UPPERCUT),
    FighterState.HITSTUN: (Phase.HITSTUN, None),
    FighterState.KO: (Phase.KO, None),
}


@dataclass
class FighterStats:
    """Zähler für den Ergebnisbildschirm (und später für die KI-Belohnung)."""

    punches_thrown: int = 0
    punches_landed: int = 0
    damage_dealt: float = 0.0
    damage_taken: float = 0.0
    blocks: int = 0
    dodges: int = 0
    whiffs: int = 0
    counters: int = 0
    punches_dodged: int = 0    # eigene Schläge, denen der Gegner ausgewichen ist

    @property
    def accuracy(self) -> float:
        """Trefferquote zwischen 0 und 1."""
        if self.punches_thrown == 0:
            return 0.0
        return self.punches_landed / self.punches_thrown


class Fighter:
    """Ein Boxer: Position, Lebenspunkte, Ausdauer und sein aktueller Automaten-Zustand."""

    def __init__(self, index: int, x: float, facing: int):
        self.index = index        # 0 = links (Spieler), 1 = rechts (KI)
        self.start_x = x
        self.x = float(x)
        self.facing = facing      # +1 = schaut nach rechts, -1 = nach links
        self.hp = config.MAX_HP
        self.stamina = config.MAX_STAMINA
        self.state = FighterState.IDLE
        # Abgeleitete Werte des Zustands. Sie werden beim Zustandswechsel EINMAL berechnet
        # (statt in jedem Tick neu nachgeschlagen) -> das Training läuft deutlich schneller.
        self.phase = Phase.IDLE                   # grobe Phase (siehe STATE_INFO)
        self.current_attack: Action | None = None  # Schlag des aktuellen Zustands oder None
        self.can_act = True                        # nimmt der Kämpfer gerade Eingaben an?
        self.state_timer = 0      # Verbleibende Ticks im aktuellen zeitgesteuerten Zustand
        self.attack_has_hit = False   # Hat der aktuelle Schlag schon getroffen/wurde er abgewehrt?
        self.attack_exhausted = False  # Wurde der aktuelle Schlag ohne genug Ausdauer ausgeführt?
        self.stats = FighterStats()

    # ------------------------------------------------------------- Übergänge
    def handle(self, trigger, duration: int | None = None) -> bool:
        """Wendet die Übergangsfunktion an.

        trigger  : eine Action (Eingabe) oder ein Event (Timer, Treffer ...)
        duration : nur für HITSTUN nötig, weil die Dauer vom Schlag abhängt.
        Rückgabe : True, wenn ein Übergang stattgefunden hat.
        """
        target = TRANSITIONS.get((self.state, trigger))
        if target is None:
            return False  # Kein Eintrag in der Tabelle -> Eingabe wird ignoriert
        if target is self.state and trigger not in (Event.HIT, Event.ROUND_RESET):
            return False  # Bleibt im selben Zustand (z. B. weiter blocken)
        self._enter(target, duration)
        return True

    def _enter(self, new_state: FighterState, duration: int | None) -> None:
        """Betritt einen Zustand und setzt den passenden Timer."""
        self.state = new_state
        phase, attack = STATE_INFO[new_state]
        self.phase, self.current_attack = phase, attack
        self.can_act = new_state in ACTIONABLE_STATES

        if phase is Phase.STARTUP:
            self._start_attack(attack)
        if phase is Phase.RECOVERY and not self.attack_has_hit:
            self.stats.whiffs += 1  # Aktive Phase vorbei, ohne irgendetwas zu treffen
        self.state_timer = self._duration_for(new_state, duration)

    def _start_attack(self, attack: Action) -> None:
        """Bezahlt Ausdauer für einen neuen Schlag und merkt sich, ob man erschöpft ist."""
        spec = attack_spec(attack)
        self.attack_has_hit = False
        self.attack_exhausted = self.stamina < spec.stamina_cost
        self.stamina = max(0.0, self.stamina - spec.stamina_cost)
        self.stats.punches_thrown += 1

    def _duration_for(self, state: FighterState, duration: int | None) -> int:
        """Wie lange bleibt der Kämpfer in diesem Zustand? 0 = unbegrenzt."""
        if state is FighterState.HITSTUN:
            return duration or 1
        phase, attack = STATE_INFO[state]
        if attack is None:
            return 0
        spec = attack_spec(attack)
        ticks = {Phase.STARTUP: spec.startup, Phase.ACTIVE: spec.active,
                 Phase.RECOVERY: spec.recovery}[phase]
        # Aktive Phase bleibt gleich lang, damit erschöpfte Schläge nicht öfter treffen.
        if self.attack_exhausted and phase is not Phase.ACTIVE:
            ticks = round(ticks * config.EXHAUSTED_TIME_FACTOR)
        return ticks

    def tick_timer(self) -> bool:
        """Zählt den Timer herunter. Läuft er ab, wird TIMER_DONE ausgelöst."""
        if self.state_timer <= 0:
            return False
        self.state_timer -= 1
        if self.state_timer == 0:
            return self.handle(Event.TIMER_DONE)
        return False

    # ---------------------------------------------------------------- Ausdauer
    def regenerate_stamina(self) -> None:
        """Ausdauer erholt sich je nach Zustand unterschiedlich schnell."""
        phase = self.phase
        if phase is Phase.IDLE:
            regen = config.STAMINA_REGEN_IDLE
        elif phase is Phase.WALK:
            regen = config.STAMINA_REGEN_MOVING
        elif phase is Phase.BLOCK or phase is Phase.DUCK:
            regen = config.STAMINA_REGEN_GUARD
        else:
            return  # Während Schlägen und Hitstun keine Erholung
        if self.stamina < config.MAX_STAMINA:
            self.stamina = min(config.MAX_STAMINA, self.stamina + regen)

    # ------------------------------------------------------------------ Runden
    def reset_for_round(self) -> None:
        """Neue Runde: zurück in die Ecke, teilweise Erholung von HP und Ausdauer."""
        self.x = float(self.start_x)
        self.hp += (config.MAX_HP - self.hp) * config.BREAK_HP_RECOVERY
        self.stamina += (config.MAX_STAMINA - self.stamina) * config.BREAK_STAMINA_RECOVERY
        self.attack_has_hit = False
        self.attack_exhausted = False
        self.handle(Event.ROUND_RESET)


ATTACK_STATES = tuple(s for s in FighterState if STATE_INFO[s][1] in ATTACK_ACTIONS)
