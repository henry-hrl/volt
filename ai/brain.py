"""Das "Gehirn" der KI: verbindet taktischen Automaten, Vorhersage und Q-Learning.

Ablauf einer Entscheidung (alle paar Ticks, wenn der eigene Boxer handlungsfähig ist):

  1. Situation ansehen – aber mit Reaktionszeit (die KI sieht den Kampf leicht verspätet,
     wie ein Mensch; sonst wäre sie unfair schnell).
  2. Taktischer Automat:  Situation -> Signale -> neuer taktischer Zustand
                          (AGGRESSIV / DEFENSIV / KONTER / ERHOLEN)
  3. Vorhersage:          Was macht der Gegner vermutlich als Nächstes?
  4. Zustandsschlüssel:   Abstand, HP, Ausdauer, Gegner-Phase, Vorhersage, Taktik
  5. Lernen:              Belohnung seit der letzten Entscheidung -> Q-Wert verbessern
  6. Wählen:              beste erlaubte Aktion laut Q-Tabelle (epsilon-greedy)

Das Gehirn hat dieselbe Schnittstelle wie die Scripted Bots (choose_action, on_events,
end_match). Dadurch kann man im Training Bots und Gehirne beliebig gegeneinander antreten lassen.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from ai.predictor import ActionPredictor
from ai.q_agent import QAgent
from ai.reward import RewardTracker
from ai.tactical_fsm import TacticalFSM
from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind, GameEvent, MatchPhase
from shared.observation import Situation, observation_key


@dataclass
class DecisionInfo:
    """Was die KI bei ihrer letzten Entscheidung "gedacht" hat (für die Anzeige mit F1)."""

    tactic: str = "AGGRESSIV"
    signal: str = ""
    state_key: str = ""
    q_values: dict = field(default_factory=dict)   # Action -> Q-Wert der erlaubten Aktionen
    chosen: Action = Action.NONE
    explored: bool = False                          # zufällig gewählt (Erkunden)?
    predicted: Action | None = None
    predicted_probability: float = 0.0
    prediction_source: str = ""
    last_reward: float = 0.0


class Brain:
    def __init__(self, agent: QAgent, predictor: ActionPredictor | None = None,
                 epsilon: float | None = None, reaction_ticks: int = 10, learning: bool = True,
                 me_index: int = 1):
        self.agent = agent
        self.predictor = predictor or ActionPredictor()
        self.epsilon = agent.epsilon if epsilon is None else epsilon
        self.reaction_ticks = reaction_ticks
        self.learning = learning
        self.me_index = me_index
        self.tactical = TacticalFSM()
        self.rewards = RewardTracker(me_index)
        self.info = DecisionInfo()
        self.decisions = 0
        self.match_reward = 0.0
        self.reset_match()

    def reset_match(self) -> None:
        """Vor jedem neuen Kampf aufrufen."""
        self.tactical.reset()
        self.predictor.reset_history()
        self.history: deque[Situation] = deque(maxlen=self.reaction_ticks + 1)
        self.current_action = Action.NONE
        self.ticks_until_decision = 0
        self.prev_key: str | None = None
        self.prev_action: Action | None = None
        self.rewards = RewardTracker(self.me_index)
        self.match_reward = 0.0

    # -------------------------------------------------------- Schnittstelle
    def on_events(self, events: list[GameEvent], engine: Engine) -> None:
        """Neue Aktionen des GEGNERS werden an die Vorhersage weitergegeben."""
        for event in events:
            if event.kind is EventKind.ACTION and event.attacker != self.me_index:
                self.predictor.observe(event.action)

    def choose_action(self, engine: Engine, my_index: int | None = None) -> Action:
        """Wird jeden Tick aufgerufen und liefert die Eingabe für den eigenen Boxer."""
        if my_index is not None:
            self.me_index = my_index
            self.rewards.me_index = my_index
        if engine.phase is not MatchPhase.FIGHTING:
            return Action.NONE
        self.history.append(Situation.capture(engine, self.me_index))
        self.ticks_until_decision -= 1
        if self.ticks_until_decision <= 0 and engine.fighters[self.me_index].can_act:
            self._decide(engine, self.history[0])  # history[0] = Situation vor der Reaktionszeit
        action = self.current_action
        if action.is_attack:
            self.current_action = Action.NONE  # Schläge nur einmal auslösen
        return action

    def end_match(self, engine: Engine) -> None:
        """Kampf vorbei: letzte Entscheidung mit dem Endergebnis bewerten."""
        if self.prev_key is not None:
            reward = self.rewards.step_reward(engine) + self.rewards.final_reward(engine)
            self.match_reward += reward
            if self.learning:
                self.agent.update(self.prev_key, self.prev_action, reward, None)
        if self.learning:
            self.agent.episodes += 1
        self.prev_key = None

    # -------------------------------------------------------- Entscheidung
    def _decide(self, engine: Engine, situation: Situation) -> None:
        tactic = self.tactical.update(situation)
        allowed = self.tactical.allowed_actions
        predicted, probability = self.predictor.predict()
        key = observation_key(situation, predicted, tactic.value)

        reward = self.rewards.step_reward(engine)
        if self.prev_key is not None:
            self.match_reward += reward
            if self.learning:
                self.agent.update(self.prev_key, self.prev_action, reward, key, allowed)

        action, explored = self.agent.choose_explained(key, allowed, self.epsilon)
        self.info = DecisionInfo(
            tactic=tactic.value,
            signal=self.tactical.last_signal.value if self.tactical.last_signal else "",
            state_key=key, q_values=self.agent.q_values(key, allowed), chosen=action,
            explored=explored, predicted=predicted, predicted_probability=probability,
            prediction_source=self.predictor.source, last_reward=reward)
        self.prev_key, self.prev_action = key, action
        self.current_action = action
        self.ticks_until_decision = config.AI_DECISION_TICKS
        self.decisions += 1


def brain_for_difficulty(difficulty: str, predictor: ActionPredictor | None = None) -> Brain:
    """Lädt das Modell einer Schwierigkeitsstufe (oder ein leeres) und stellt das Gehirn ein."""
    from ai.q_agent import model_path
    settings = config.DIFFICULTIES[difficulty]
    agent = QAgent.load_or_new(model_path(difficulty), epsilon=settings["epsilon"])
    return Brain(agent, predictor, epsilon=settings["epsilon"],
                 reaction_ticks=settings["reaction_ticks"], learning=settings["learn_live"])
