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

Das Gehirn braucht NICHT die ganze Engine, sondern pro Tick nur eine kleine
"TickInput"-Nachricht. Deshalb kann es genauso im Spiel (offline) wie auf dem
KI-Server laufen: Der Client schickt dem Server einfach diese Nachricht.

Für Training und Spiel gibt es zusätzlich dieselbe Schnittstelle wie bei den Scripted Bots
(choose_action, on_events, end_match), die die TickInput-Nachricht selbst aus der Engine baut.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from ai.predictor import ActionPredictor
from ai.q_agent import QAgent
from ai.reward import RewardTracker, outcome_for, stats_of
from ai.tactical_fsm import TacticalFSM, allowed_actions_for
from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind, GameEvent, MatchPhase
from shared.observation import Situation, observation_key


@dataclass
class TickInput:
    """Alles, was die KI in einem Tick wissen muss."""

    fighting: bool                       # läuft gerade eine Runde?
    can_act: bool                        # kann der eigene Boxer eine Eingabe annehmen?
    situation: Situation | None          # Momentaufnahme aus Sicht der KI
    stats: tuple[float, ...]             # eigene Zähler (für die Belohnung)
    opponent_actions: tuple[Action, ...] = ()   # neue Aktionen des Gegners seit dem letzten Tick

    @staticmethod
    def from_engine(engine: Engine, me_index: int,
                    opponent_actions: tuple[Action, ...] = ()) -> "TickInput":
        fighting = engine.phase is MatchPhase.FIGHTING
        return TickInput(fighting, engine.fighters[me_index].can_act,
                         Situation.capture(engine, me_index) if fighting else None,
                         stats_of(engine, me_index), opponent_actions)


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
    transitions: dict = field(default_factory=dict)  # "AGGRESSIV>KONTER" -> Anzahl
    last_transition: str = ""                        # z. B. "AGGRESSIV>KONTER"
    prediction_probs: dict = field(default_factory=dict)  # Action -> Wahrscheinlichkeit

    def to_dict(self) -> dict:
        """Als JSON-taugliches Dictionary (für den Versand vom Server zum Client)."""
        return {
            "tactic": self.tactic, "signal": self.signal, "state_key": self.state_key,
            "q_values": {a.value: round(v, 3) for a, v in self.q_values.items()},
            "chosen": self.chosen.value, "explored": self.explored,
            "predicted": self.predicted.value if self.predicted else None,
            "predicted_probability": round(self.predicted_probability, 3),
            "prediction_source": self.prediction_source,
            "last_reward": round(self.last_reward, 3), "transitions": self.transitions,
            "last_transition": self.last_transition,
            "prediction_probs": {a.value: round(p, 3) for a, p in self.prediction_probs.items()},
        }

    @staticmethod
    def from_dict(data: dict) -> "DecisionInfo":
        return DecisionInfo(
            tactic=data.get("tactic", "AGGRESSIV"), signal=data.get("signal", ""),
            state_key=data.get("state_key", ""),
            q_values={Action(a): v for a, v in data.get("q_values", {}).items()},
            chosen=Action(data.get("chosen", "NONE")), explored=data.get("explored", False),
            predicted=Action(data["predicted"]) if data.get("predicted") else None,
            predicted_probability=data.get("predicted_probability", 0.0),
            prediction_source=data.get("prediction_source", ""),
            last_reward=data.get("last_reward", 0.0), transitions=data.get("transitions", {}),
            last_transition=data.get("last_transition", ""),
            prediction_probs={Action(a): p for a, p in data.get("prediction_probs", {}).items()})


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
        self.info = DecisionInfo()
        self.decisions = 0
        self.reset_match()

    def reset_match(self) -> None:
        """Vor jedem neuen Kampf aufrufen."""
        self.tactical.reset()
        self.predictor.reset_history()
        self.history: deque[Situation] = deque(
            maxlen=self.reaction_ticks + config.AI_REACTION_JITTER + 1)
        self.delay = self.reaction_ticks   # aktuelle Reaktionszeit (schwankt leicht)
        self.current_action = Action.NONE
        self.ticks_until_decision = 0
        self.prev_key: str | None = None
        self.prev_action: Action | None = None
        self.rewards = RewardTracker()
        self.match_reward = 0.0
        self.pending_opponent_actions: list[Action] = []
        self.last_stats: tuple[float, ...] | None = None
        self.last_seen_phase = None   # zuletzt gesehene Phase des Gegners (für den Reflex)

    # ------------------------------------------------- Kern: ein Tick
    def step(self, tick: TickInput) -> Action:
        """Verarbeitet einen Tick und liefert die Aktion für den eigenen Boxer."""
        for action in tick.opponent_actions:
            self.predictor.observe(action)
        self.last_stats = tick.stats
        if not tick.fighting:
            return Action.NONE
        self.history.append(tick.situation)
        # Was die KI gerade "sieht": die Situation von vor 'delay' Ticks (Reaktionszeit)
        seen = self.history[max(0, len(self.history) - 1 - self.delay)]
        reflex = self.last_seen_phase is not None and seen.opp_phase is not self.last_seen_phase
        self.last_seen_phase = seen.opp_phase
        self.ticks_until_decision -= 1
        if (self.ticks_until_decision <= 0 or reflex) and tick.can_act:
            self._decide(tick.stats, seen)
        action = self.current_action
        if action.is_attack:
            self.current_action = Action.NONE  # Schläge nur einmal auslösen
        return action

    def finish(self, stats: tuple[float, ...], outcome: str, reason: str) -> None:
        """Kampf vorbei: letzte Entscheidung mit dem Endergebnis bewerten.
        outcome aus Sicht der KI: "sieg", "niederlage" oder "unentschieden"."""
        if self.prev_key is not None:
            reward = self.rewards.step_reward(stats) + RewardTracker.final_reward(outcome, reason)
            self.match_reward += reward
            if self.learning:
                self.agent.update(self.prev_key, self.prev_action, reward, None)
        if self.learning:
            self.agent.episodes += 1
        self.prev_key = None

    # --------------------------------------- Schnittstelle wie bei den Bots
    def on_events(self, events: list[GameEvent], engine: Engine) -> None:
        """Neue Aktionen des GEGNERS merken; sie gehen mit dem nächsten Tick an die Vorhersage."""
        for event in events:
            if event.kind is EventKind.ACTION and event.attacker != self.me_index:
                self.pending_opponent_actions.append(event.action)

    def choose_action(self, engine: Engine, my_index: int | None = None) -> Action:
        """Wird jeden Tick aufgerufen und liefert die Eingabe für den eigenen Boxer."""
        if my_index is not None:
            self.me_index = my_index
        tick = TickInput.from_engine(engine, self.me_index, tuple(self.pending_opponent_actions))
        self.pending_opponent_actions.clear()
        return self.step(tick)

    def end_match(self, engine: Engine) -> None:
        self.finish(stats_of(engine, self.me_index), outcome_for(engine, self.me_index),
                    engine.result_reason)

    # -------------------------------------------------------- Entscheidung
    def _decide(self, stats: tuple[float, ...], situation: Situation) -> None:
        tactic = self.tactical.update(situation)
        allowed = allowed_actions_for(tactic, situation)
        predicted, probability = self.predictor.predict()
        key = observation_key(situation, predicted, tactic.value)

        reward = self.rewards.step_reward(stats)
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
            prediction_source=self.predictor.source, last_reward=reward,
            transitions={f"{a.value}>{b.value}": n
                         for (a, b), n in self.tactical.transition_counts.items()},
            last_transition=("{}>{}".format(*(t.value for t in self.tactical.last_transition))
                             if self.tactical.last_transition else ""),
            prediction_probs=self.predictor.probabilities() if predicted else {})
        self.prev_key, self.prev_action = key, action
        self.current_action = action
        self.ticks_until_decision = config.AI_DECISION_TICKS
        self.decisions += 1
        # Nächste Reaktionszeit leicht zufällig: Menschen reagieren auch nicht immer gleich schnell.
        jitter = config.AI_REACTION_JITTER
        self.delay = max(0, self.reaction_ticks + self.agent.rng.randint(-jitter, jitter))


def brain_for_difficulty(difficulty: str, predictor: ActionPredictor | None = None) -> Brain:
    """Lädt das Modell einer Schwierigkeitsstufe (oder ein leeres) und stellt das Gehirn ein."""
    from ai.q_agent import model_path
    settings = config.DIFFICULTIES[difficulty]
    agent = QAgent.load_or_new(model_path(difficulty), epsilon=settings["epsilon"])
    return Brain(agent, predictor, epsilon=settings["epsilon"],
                 reaction_ticks=settings["reaction_ticks"], learning=settings["learn_live"])
