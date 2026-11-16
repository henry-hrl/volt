"""Einfache, fest programmierte Gegner ("Scripted Bots").

Sie lernen nichts. Sie dienen als Trainingspartner für das Self-Play-Training
(Curriculum: zufall -> aggressiv -> defensiv -> dauerfeuer -> ducker -> reaktiv -> Self-Play).

Jeder Bot entscheidet nur alle paar Ticks neu (config.BOT_DECISION_TICKS) und hält
seine Entscheidung dazwischen fest. So "zappelt" er nicht jeden Tick herum.
Zufall kommt aus einem eigenen random.Random mit Startwert (seed), damit Tests
und Trainingsläufe reproduzierbar sind.
"""

from __future__ import annotations

import random
from collections import deque

from shared import config
from shared.actions import Action, attack_spec
from shared.engine import Engine
from shared.fighter import Phase


class ScriptedBot:
    """Grundgerüst: kümmert sich um den Entscheidungstakt. Unterklassen wählen die Aktion."""

    name = "Bot"

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.current_action = Action.NONE
        self.ticks_until_decision = 0
        # Was der Bot vom Gegner sieht – mit menschlicher Reaktionszeit (siehe seen_opponent)
        self._seen: deque = deque(maxlen=config.BOT_REACTION_TICKS + 1)

    def choose_action(self, engine: Engine, my_index: int) -> Action:
        """Wird jeden Tick aufgerufen und liefert die Eingabe für den eigenen Kämpfer."""
        me = engine.fighters[my_index]
        opponent = engine.opponent(my_index)
        self._seen.append((opponent.phase, opponent.current_attack))
        self.ticks_until_decision -= 1
        if self.ticks_until_decision <= 0 and me.can_act:
            self.current_action = self.decide(engine, my_index)
            self.ticks_until_decision = config.BOT_DECISION_TICKS
        action = self.current_action
        if action.is_attack:
            # Ein Schlag wird nur einmal ausgelöst, danach wieder "nichts tun".
            self.current_action = Action.NONE
        return action

    def decide(self, engine: Engine, my_index: int) -> Action:
        raise NotImplementedError

    # Gleiche Schnittstelle wie das KI-Gehirn (ai/brain.py); Bots lernen nichts.
    def on_events(self, events, engine: Engine) -> None:
        pass

    def end_match(self, engine: Engine) -> None:
        pass

    # Hilfsfunktionen für alle Bots
    def seen_opponent(self) -> tuple:
        """(Phase, Schlag) des Gegners, so wie der Bot sie mit Reaktionszeit wahrnimmt.
        Ohne Verzögerung wären reagierende Bots übermenschlich schnell – und die KI würde
        im Training gegen sie nur lernen, dass Angreifen sinnlos ist."""
        return self._seen[0] if self._seen else (Phase.IDLE, None)

    @staticmethod
    def in_reach(engine: Engine, attack: Action) -> bool:
        return engine.distance <= attack_spec(attack).reach


class RandomBot(ScriptedBot):
    """Wählt jede Aktion gleich wahrscheinlich. Der leichteste Gegner."""

    name = "Zufall"

    def decide(self, engine: Engine, my_index: int) -> Action:
        return self.rng.choice(list(Action))


class AggressiveBot(ScriptedBot):
    """Läuft auf den Gegner zu und schlägt viel. Blockt fast nie."""

    name = "Aggressiv"

    def decide(self, engine: Engine, my_index: int) -> Action:
        me = engine.fighters[my_index]
        if not self.in_reach(engine, Action.JAB):
            return Action.STEP_FORWARD
        if me.stamina < 15 and self.rng.random() < 0.5:
            return Action.STEP_BACK
        options = [Action.JAB, Action.JAB, Action.HOOK]
        if self.in_reach(engine, Action.UPPERCUT):
            options.append(Action.UPPERCUT)
        if not self.in_reach(engine, Action.HOOK):
            options.append(Action.STEP_FORWARD)
        return self.rng.choice(options)


class DefensiveBot(ScriptedBot):
    """Hält Abstand, blockt und duckt viel und kontert, wenn der Gegner sich verausgabt."""

    name = "Defensiv"

    def decide(self, engine: Engine, my_index: int) -> Action:
        phase, attack = self.seen_opponent()
        # Gegner in der Recovery-Phase = Lücke -> kontern!
        if phase is Phase.RECOVERY and self.in_reach(engine, Action.HOOK):
            return Action.HOOK
        # Gegner holt aus -> abwehren (gegen Uppercut hilft nur Block, nicht Ducken)
        if phase in (Phase.STARTUP, Phase.ACTIVE):
            if attack is Action.UPPERCUT:
                return Action.BLOCK
            return self.rng.choice([Action.BLOCK, Action.DUCK])
        if engine.distance < 36:
            return self.rng.choice([Action.STEP_BACK, Action.BLOCK, Action.JAB])
        if engine.distance > 60:
            return Action.STEP_FORWARD
        return self.rng.choice([Action.NONE, Action.BLOCK, Action.STEP_FORWARD])


class SpamBot(ScriptedBot):
    """"Dauerfeuer": sucht sich pro Kampf EINEN Lieblingsschlag aus und schlägt fast nur den.
    So spielen Anfänger oft – die KI muss lernen, das zu bestrafen (ausweichen, kontern)."""

    name = "Dauerfeuer"

    def __init__(self, seed: int | None = None):
        super().__init__(seed)
        self.favourite = self.rng.choice([Action.JAB, Action.HOOK, Action.UPPERCUT])

    def decide(self, engine: Engine, my_index: int) -> Action:
        if not self.in_reach(engine, self.favourite):
            return Action.STEP_FORWARD
        if self.rng.random() < 0.1:
            return Action.JAB
        return self.favourite


class ReactiveBot(ScriptedBot):
    """"Reaktiv": spielt wie ein geübter Mensch – weicht dem Ausholen des Gegners aus
    und kontert sofort, wenn der Gegner nach einem Schlag offen ist."""

    name = "Reaktiv"

    def decide(self, engine: Engine, my_index: int) -> Action:
        phase, attack = self.seen_opponent()
        if phase is Phase.RECOVERY and self.in_reach(engine, Action.JAB):
            return Action.JAB  # schnellster Schlag, damit der Konter noch rechtzeitig kommt
        if phase is Phase.STARTUP:
            return Action.BLOCK if attack is Action.UPPERCUT else Action.DUCK
        if not self.in_reach(engine, Action.JAB):
            return Action.STEP_FORWARD
        return self.rng.choice([Action.JAB, Action.JAB, Action.NONE])


class DuckerBot(ScriptedBot):
    """"Ducker": duckt sich fast die ganze Zeit (Jab und Haken gehen dann ins Leere) und
    schlägt aus der Hocke mit dem Uppercut zu. Die KI muss lernen: gegen Ducken hilft nur
    der Uppercut – und dafür muss man nah genug herankommen."""

    name = "Ducker"

    def decide(self, engine: Engine, my_index: int) -> Action:
        phase, attack = self.seen_opponent()
        if phase is Phase.STARTUP and attack is Action.UPPERCUT:
            return Action.BLOCK   # gegen den Uppercut hilft Ducken nicht
        if engine.distance > 50:
            return Action.STEP_FORWARD
        if self.in_reach(engine, Action.UPPERCUT) and self.rng.random() < 0.3:
            return Action.UPPERCUT
        return Action.DUCK


BOT_TYPES = {
    "zufall": RandomBot,
    "aggressiv": AggressiveBot,
    "defensiv": DefensiveBot,
    "dauerfeuer": SpamBot,
    "reaktiv": ReactiveBot,
    "ducker": DuckerBot,
}
