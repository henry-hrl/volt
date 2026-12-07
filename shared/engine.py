"""Die Kampf-Engine: alle Regeln des Boxkampfs, komplett OHNE Grafik.

Warum ohne Grafik?
  * Training und Mehrspieler-Server rechnen dieselben Regeln tausendfach pro Sekunde
    im Hintergrund durch, ganz ohne Fenster.
  * Die Regeln lassen sich mit automatischen Tests prüfen.

Warum deterministisch und "tick-basiert"?
  Die Engine rechnet in festen Schritten (60 Ticks pro Sekunde). Gleiche Eingaben
  führen IMMER zum gleichen Ergebnis. Es gibt hier keinen Zufall und keine echte Uhrzeit.

Ablauf eines Kampf-Ticks (Methode _fight_tick):
  1. Timer der Kämpfer herunterzählen (Startup -> Active -> Recovery ...)
  2. Eingaben anwenden (nur wenn der Kämpfer handlungsfähig ist)
  3. Bewegung ausführen
  4. Treffer prüfen und auswerten
  5. Ausdauer regenerieren, Rundenzeit herunterzählen
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from shared import config
from shared.actions import Action, attack_spec
from shared.fighter import Event, Fighter, FighterState, Phase


class MatchPhase(Enum):
    """Der Ablauf eines ganzen Kampfes ist selbst ein kleiner Automat."""

    INTRO = "INTRO"              # "RUNDE x" wird angezeigt, niemand kann sich bewegen
    FIGHTING = "FIGHTING"        # Es wird geboxt
    ROUND_BREAK = "ROUND_BREAK"  # Pause zwischen zwei Runden
    MATCH_OVER = "MATCH_OVER"    # Kampf entschieden (K.O. oder Punkte)


class EventKind(Enum):
    """Arten von Ereignissen, über die die Engine den Client informiert (für Effekte/Sound)."""

    ACTION = "ACTION"              # Ein Kämpfer hat per Eingabe eine NEUE Aktion begonnen
    ATTACK_START = "ATTACK_START"
    HIT = "HIT"
    BLOCK = "BLOCK"
    DODGE = "DODGE"
    GUARD_BREAK = "GUARD_BREAK"    # Deckung gebrochen (zu wenig Ausdauer zum Blocken)
    KO = "KO"
    ROUND_START = "ROUND_START"
    ROUND_END = "ROUND_END"
    MATCH_END = "MATCH_END"


@dataclass
class GameEvent:
    """Ein Ereignis aus einem Tick, z. B. "Kämpfer 0 trifft Kämpfer 1 mit Haken für 9 Schaden"."""

    kind: EventKind
    attacker: int | None = None
    defender: int | None = None
    action: Action | None = None
    damage: float = 0.0
    counter: bool = False


class Engine:
    """Simuliert einen kompletten Kampf über mehrere Runden."""

    def __init__(self, intro_ticks: int = config.INTRO_TICKS,
                 break_ticks: int = config.ROUND_BREAK_TICKS):
        # intro_ticks/break_ticks lassen sich verkürzen, z. B. für schnelles Training.
        self.intro_ticks = intro_ticks
        self.break_ticks = break_ticks
        self.fighters = (
            Fighter(0, config.START_X_LEFT, facing=+1),
            Fighter(1, config.START_X_RIGHT, facing=-1),
        )
        self.tick_count = 0
        self.round = 1
        self.round_ticks_left = config.ROUND_SECONDS * config.TICKS_PER_SECOND
        self.phase = MatchPhase.INTRO
        self.phase_timer = intro_ticks
        self.winner: int | None = None   # 0, 1 oder None (unentschieden / noch offen)
        self.result_reason = ""          # "KO" oder "PUNKTE"
        # Power-ups (server/powerups.py): Schadensfaktor je Angreifer, Schild je Verteidiger.
        # Ohne Power-ups bleiben sie neutral – Training und Nachspielen ändern sich nicht.
        self.damage_factor = [1.0, 1.0]
        self.shield = [0.0, 0.0]
        if intro_ticks <= 0:
            self.phase = MatchPhase.FIGHTING

    # ------------------------------------------------------------------ Abfragen
    @property
    def distance(self) -> float:
        """Abstand der Körpermitten beider Kämpfer."""
        return abs(self.fighters[1].x - self.fighters[0].x)

    @property
    def is_over(self) -> bool:
        return self.phase is MatchPhase.MATCH_OVER

    @property
    def seconds_left(self) -> int:
        """Restzeit der Runde in ganzen Sekunden (aufgerundet, wie eine Ringuhr)."""
        tps = config.TICKS_PER_SECOND
        return (self.round_ticks_left + tps - 1) // tps

    def opponent(self, index: int) -> Fighter:
        return self.fighters[1 - index]

    # ------------------------------------------------------------- Hauptschritt
    def step(self, action_left: Action, action_right: Action) -> list[GameEvent]:
        """Rechnet genau einen Tick weiter und liefert die Ereignisse dieses Ticks."""
        self.tick_count += 1
        events: list[GameEvent] = []
        if self.phase is MatchPhase.INTRO:
            self._countdown(events, self._start_fighting)
        elif self.phase is MatchPhase.FIGHTING:
            self._fight_tick((action_left, action_right), events)
        elif self.phase is MatchPhase.ROUND_BREAK:
            self._countdown(events, self._start_next_round)
        return events

    def _countdown(self, events: list[GameEvent], when_done) -> None:
        """Zählt den Timer der Match-Phase herunter und ruft danach when_done auf."""
        self.phase_timer -= 1
        if self.phase_timer <= 0:
            when_done(events)

    def _start_fighting(self, events: list[GameEvent]) -> None:
        self.phase = MatchPhase.FIGHTING
        events.append(GameEvent(EventKind.ROUND_START))

    def _start_next_round(self, events: list[GameEvent]) -> None:
        self.round += 1
        self.round_ticks_left = config.ROUND_SECONDS * config.TICKS_PER_SECOND
        for fighter in self.fighters:
            fighter.reset_for_round()
        self.phase = MatchPhase.INTRO
        self.phase_timer = self.intro_ticks
        if self.intro_ticks <= 0:
            self._start_fighting(events)

    # --------------------------------------------------------------- Kampf-Tick
    def _fight_tick(self, actions: tuple[Action, Action], events: list[GameEvent]) -> None:
        for fighter in self.fighters:
            fighter.tick_timer()
        for fighter, action in zip(self.fighters, actions):
            self._apply_input(fighter, action, events)
        self._move_fighters()
        self._resolve_hits(events)
        if self.is_over:
            return  # K.O. -> Kampf sofort vorbei
        for fighter in self.fighters:
            fighter.regenerate_stamina()
        self.round_ticks_left -= 1
        if self.round_ticks_left <= 0:
            self._end_round(events)

    def _apply_input(self, fighter: Fighter, action: Action, events: list[GameEvent]) -> None:
        """Gibt die Eingabe an den Automaten des Kämpfers weiter."""
        if not fighter.can_act:
            return
        if not fighter.handle(action):
            return  # nichts geändert (z. B. Block wird weiter gehalten)
        # ACTION-Ereignisse nutzt die KI, um das Verhalten des Gegners zu lernen.
        events.append(GameEvent(EventKind.ACTION, attacker=fighter.index, action=action))
        if action.is_attack:
            events.append(GameEvent(EventKind.ATTACK_START, attacker=fighter.index, action=action))

    def _move_fighters(self) -> None:
        """Bewegt laufende Kämpfer. Seile und der Gegner begrenzen die Bewegung."""
        for fighter in self.fighters:
            if fighter.state is FighterState.WALK_FORWARD:
                fighter.x += fighter.facing * config.WALK_SPEED
            elif fighter.state is FighterState.WALK_BACK:
                fighter.x -= fighter.facing * config.WALK_BACK_SPEED
            self._clamp_position(fighter)

    def _clamp_position(self, fighter: Fighter) -> None:
        """Hält einen Kämpfer im Ring und auf Mindestabstand zum Gegner."""
        other = self.opponent(fighter.index)
        if fighter.index == 0:   # Kämpfer 0 steht immer links
            low, high = config.RING_LEFT, other.x - config.MIN_DISTANCE
        else:
            low, high = other.x + config.MIN_DISTANCE, config.RING_RIGHT
        fighter.x = max(low, min(high, fighter.x))

    # ----------------------------------------------------------------- Treffer
    def _resolve_hits(self, events: list[GameEvent]) -> None:
        """Prüft für beide Kämpfer, ob ihr Schlag gerade trifft.

        Beide Schläge werden mit dem Zustand VOR der Auswertung geprüft. Dadurch
        ist es egal, wer zuerst ausgewertet wird: Schlagen beide im selben Tick zu,
        treffen sich beide (ein "Trade").
        """
        defender_phases = [f.phase for f in self.fighters]
        hits = []
        for attacker in self.fighters:
            defender = self.opponent(attacker.index)
            if (attacker.phase is Phase.ACTIVE and not attacker.attack_has_hit
                    and self.distance <= attack_spec(attacker.current_attack).reach):
                hits.append((attacker, defender, attacker.current_attack,
                             defender_phases[defender.index]))
        for attacker, defender, attack, defender_phase in hits:
            self._apply_hit(attacker, defender, attack, defender_phase, events)

    def _apply_hit(self, attacker: Fighter, defender: Fighter, attack: Action,
                   defender_phase: Phase, events: list[GameEvent]) -> None:
        """Wertet einen Schlag nach dem Konter-System (Schere-Stein-Papier) aus."""
        spec = attack_spec(attack)
        attacker.attack_has_hit = True  # Ein Schlag kann nur einmal treffen
        if defender_phase is Phase.KO:
            return

        # Ducken weicht Jab und Haken komplett aus.
        if defender_phase is Phase.DUCK and attack in (Action.JAB, Action.HOOK):
            defender.stats.dodges += 1
            attacker.stats.punches_dodged += 1
            events.append(GameEvent(EventKind.DODGE, attacker.index, defender.index, attack))
            return

        damage = spec.damage
        if attacker.attack_exhausted:
            damage *= config.EXHAUSTED_DAMAGE_FACTOR

        # Block: nur ein kleiner Teil des Schadens kommt durch, kostet aber Ausdauer.
        # Ohne genug Ausdauer bricht die Deckung, dann trifft der Schlag voll.
        block_cost = spec.stamina_cost * config.BLOCK_STAMINA_SHARE
        guard_broken = defender_phase is Phase.BLOCK and defender.stamina < block_cost
        if guard_broken:
            events.append(GameEvent(EventKind.GUARD_BREAK, attacker.index, defender.index, attack))
        if defender_phase is Phase.BLOCK and not guard_broken:
            damage *= spec.block_factor
            defender.stamina = max(0.0, defender.stamina - block_cost)
            defender.stats.blocks += 1
            self._deal_damage(attacker, defender, damage)
            self._push_back(defender, config.BLOCK_PUSHBACK)
            events.append(GameEvent(EventKind.BLOCK, attacker.index, defender.index, attack, damage))
            if defender.hp <= 0:
                self._knockout(attacker, defender, attack, events)
            else:
                defender.handle(Event.BLOCKED_HIT)
            return

        # Voller Treffer
        if defender_phase is Phase.DUCK and attack is Action.UPPERCUT:
            damage *= config.DUCK_UPPERCUT_FACTOR
        counter = defender_phase is Phase.RECOVERY
        if counter:
            damage *= config.COUNTER_DAMAGE_FACTOR
            attacker.stats.counters += 1
        attacker.stats.punches_landed += 1
        self._deal_damage(attacker, defender, damage)
        self._push_back(defender, config.HIT_PUSHBACK)
        events.append(GameEvent(EventKind.HIT, attacker.index, defender.index, attack, damage, counter))
        if defender.hp <= 0:
            self._knockout(attacker, defender, attack, events)
        else:
            defender.handle(Event.HIT, duration=spec.hitstun)

    def _deal_damage(self, attacker: Fighter, defender: Fighter, damage: float) -> None:
        # Power-ups (nur im Mehrspieler mit Power-ups, sonst neutral): KRAFT und SCHILD
        damage *= self.damage_factor[attacker.index]
        shield = self.shield[defender.index]
        if shield > 0:
            absorbed = min(shield, damage)
            self.shield[defender.index] = shield - absorbed
            damage -= absorbed
        defender.hp = max(0.0, defender.hp - damage)
        attacker.stats.damage_dealt += damage
        defender.stats.damage_taken += damage

    def _push_back(self, defender: Fighter, amount: float) -> None:
        defender.x -= defender.facing * amount  # weg vom Gegner
        self._clamp_position(defender)

    def _knockout(self, attacker: Fighter, defender: Fighter, attack: Action,
                  events: list[GameEvent]) -> None:
        defender.handle(Event.KNOCKOUT)
        events.append(GameEvent(EventKind.KO, attacker.index, defender.index, attack))
        if self.is_over:
            # Beide haben sich im selben Tick K.O. geschlagen -> unentschieden.
            self.winner = None
            self.result_reason = "DOPPEL-KO"
            return
        self._finish(attacker.index, "KO", events)

    # ------------------------------------------------------------------ Runden
    def _end_round(self, events: list[GameEvent]) -> None:
        events.append(GameEvent(EventKind.ROUND_END))
        if self.round < config.ROUNDS:
            self.phase = MatchPhase.ROUND_BREAK
            self.phase_timer = self.break_ticks
            if self.break_ticks <= 0:
                self._start_next_round(events)
        else:
            self._finish(self._points_winner(), "PUNKTE", events)

    def _points_winner(self) -> int | None:
        """Nach Punkten gewinnt, wer insgesamt mehr Schaden verursacht hat."""
        left, right = (f.stats.damage_dealt for f in self.fighters)
        if abs(left - right) < 1e-9:
            return None
        return 0 if left > right else 1

    def _finish(self, winner: int | None, reason: str, events: list[GameEvent]) -> None:
        self.phase = MatchPhase.MATCH_OVER
        self.winner = winner
        self.result_reason = reason
        events.append(GameEvent(EventKind.MATCH_END, attacker=winner))
