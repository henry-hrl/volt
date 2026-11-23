"""Aus aufgezeichneten Kämpfen lernen ("Wiederholung").

Die Engine ist deterministisch: Kennt man die Eingaben beider Boxer in jedem Tick, lässt sich
ein Kampf exakt nachspielen. Ein Kampf wird deshalb nur als Folge von Aktionen gespeichert –
zusammengefasst ("6 Ticks NICHTS, 1 Tick JAB, 40 Ticks VOR ..."), das macht ihn sehr klein.

Beim Nachspielen sieht der Champion jede Situation so, wie er sie selbst im Kampf sehen würde
(mit seiner Reaktionszeit, seinem taktischen Automaten und seiner Vorhersage). Statt selbst zu
wählen, nimmt er aber die Aktion, die der Boxer WIRKLICH gemacht hat, und verbessert mit der
Belohnung, die daraus folgte, seinen Q-Wert. Q-Learning darf das: Es lernt aus jedem echten
Übergang (Zustand -> Aktion -> Belohnung -> nächster Zustand), egal wer die Aktion gewählt hat.
So lernt der Champion aus beiden Seiten eines Kampfs – von Menschen und von der KI.
"""

from __future__ import annotations

from ai.brain import Brain
from ai.q_agent import QAgent
from shared import config
from shared.actions import Action
from shared.engine import Engine

ACTIONS = list(Action)
CODES = {action: index for index, action in enumerate(ACTIONS)}
MAX_TICKS = 20_000          # länger dauert kein Kampf (3 Runden + Pausen sind gut 9000 Ticks)


# ------------------------------------------------------------------ Aufzeichnung
def encode(actions: list[Action]) -> list[list[int]]:
    """[NONE, NONE, JAB, NONE] -> [[0, 2], [3, 1], [0, 1]]  (Aktion als Zahl, Anzahl Ticks)."""
    runs: list[list[int]] = []
    for action in actions:
        code = CODES[action]
        if runs and runs[-1][0] == code:
            runs[-1][1] += 1
        else:
            runs.append([code, 1])
    return runs


def decode(runs) -> list[Action]:
    """Umkehrung von encode – prüft dabei, dass nur Unsinniges abgelehnt wird."""
    actions: list[Action] = []
    for run in runs:
        code, count = int(run[0]), int(run[1])
        if not 0 <= code < len(ACTIONS) or count <= 0 or len(actions) + count > MAX_TICKS:
            raise ValueError("Ungültige Aufzeichnung")
        actions.extend([ACTIONS[code]] * count)
    return actions


class Recorder:
    """Merkt sich die Eingaben beider Boxer, Tick für Tick (für Spiel und Server)."""

    def __init__(self):
        self.actions: tuple[list[Action], list[Action]] = ([], [])

    def add(self, left: Action, right: Action) -> None:
        if len(self.actions[0]) < MAX_TICKS:
            self.actions[0].append(left)
            self.actions[1].append(right)

    def record(self, engine: Engine, source: str) -> dict:
        """Die fertige Aufzeichnung: Eingaben + Ergebnis (zum Prüfen beim Nachspielen)."""
        return {"source": source, "left": encode(self.actions[0]), "right": encode(self.actions[1]),
                "result": summary(engine)}


def summary(engine: Engine) -> dict:
    return {"ticks": engine.tick_count, "winner": engine.winner, "reason": engine.result_reason,
            "hp": [round(f.hp, 3) for f in engine.fighters]}


# ------------------------------------------------------------------ Nachspielen
class DemoLearner(Brain):
    """Ein Gehirn, das zuschaut: Situation wie die KI sehen, aber die echte Aktion nehmen."""

    def __init__(self, agent: QAgent, me_index: int, actions: list[Action], reaction_ticks: int):
        super().__init__(agent, epsilon=0.0, reaction_ticks=reaction_ticks, learning=True,
                         me_index=me_index)
        self.recorded = actions
        self.now = 0
        self.learned = 0

    def intent(self) -> Action:
        """Was der Boxer ab jetzt vorhatte: die erste Eingabe im nächsten Entscheidungsfenster."""
        window = self.recorded[self.now:self.now + config.AI_DECISION_TICKS]
        return next((action for action in window if action is not Action.NONE), Action.NONE)

    def _decide(self, stats, situation) -> None:
        from ai.tactical_fsm import allowed_actions_for
        from shared.observation import observation_key
        tactic = self.tactical.update(situation)
        allowed = allowed_actions_for(tactic, situation)
        predicted, _ = self.predictor.predict()
        key = observation_key(situation, predicted, tactic.value)
        reward = self.rewards.step_reward(stats)
        if self.prev_key is not None:
            self.match_reward += reward
            self.agent.update(self.prev_key, self.prev_action, reward, key, allowed)
            self.learned += 1
        action = self.intent()
        # Nur Züge merken, die die KI in dieser Lage überhaupt wählen dürfte
        self.prev_key, self.prev_action = (key, action) if action in allowed else (None, None)
        self.current_action = action
        self.ticks_until_decision = config.AI_DECISION_TICKS
        self.delay = self.reaction_ticks


def replay(left: list[Action], right: list[Action], agent: QAgent | None = None,
           reaction_ticks: int = 14) -> tuple[Engine, int]:
    """Spielt einen Kampf nach. Mit 'agent' lernt der Champion dabei aus beiden Boxern.
    Gibt die Engine (Endstand) und die Zahl der gelernten Übergänge zurück."""
    if len(left) != len(right):
        raise ValueError("Ungültige Aufzeichnung")
    engine = Engine()
    learners = [DemoLearner(agent, i, actions, reaction_ticks)
                for i, actions in enumerate((left, right))] if agent is not None else []
    for tick, actions in enumerate(zip(left, right)):
        for learner in learners:
            learner.now = tick
            learner.choose_action(engine)
        events = engine.step(*actions)
        for learner in learners:
            learner.on_events(events, engine)
        if engine.is_over:
            break
    for learner in learners:
        learner.end_match(engine)
    return engine, sum(learner.learned for learner in learners)


def verify(record: dict) -> tuple[list[Action], list[Action]]:
    """Prüft eine Aufzeichnung: Kommt beim Nachspielen genau das gemeldete Ergebnis heraus?
    So können kaputte oder ausgedachte Daten den Champion nicht verderben."""
    left, right = decode(record.get("left", [])), decode(record.get("right", []))
    engine, _ = replay(left, right)
    if not engine.is_over or summary(engine) != record.get("result"):
        raise ValueError("Aufzeichnung passt nicht zum Ergebnis")
    return left, right
