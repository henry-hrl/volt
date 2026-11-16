"""Tests für die KI: Q-Learning, Vorhersage, taktischer Automat, Beobachtung, Reward, Brain."""

import json

import pytest

from ai.brain import Brain
from ai.predictor import ActionPredictor
from ai.q_agent import QAgent
from ai.reward import RewardTracker, stats_of
from ai.scripted_bots import AggressiveBot, RandomBot
from ai.tactical_fsm import ALLOWED_ACTIONS, TRANSITIONS, Tactic, TacticalFSM
from ai.training import play_match, train_against
from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind
from shared.fighter import Phase
from shared.observation import Situation, distance_bucket, level, observation_key
from tests.conftest import make_engine, press, run


# ------------------------------------------------------------- Q-Learning
def test_q_update_worked_example():
    """Das Rechenbeispiel aus der Doku:
    Q(s,a)=0, r=2, max Q(s',·)=10, α=0,5, γ=0,9
    -> Ziel = 2 + 0,9·10 = 11 -> neuer Wert = 0 + 0,5·(11 - 0) = 5,5"""
    agent = QAgent(alpha=0.5, gamma=0.9)
    agent.q["s2"] = {"JAB": 10.0, "BLOCK": -3.0}
    new = agent.update("s1", Action.HOOK, 2.0, "s2", (Action.JAB, Action.BLOCK))
    assert new == pytest.approx(5.5)
    assert agent.value("s1", Action.HOOK) == pytest.approx(5.5)


def test_q_update_at_match_end_has_no_future():
    agent = QAgent(alpha=0.5, gamma=0.9)
    agent.q["s1"] = {"JAB": 4.0}
    assert agent.update("s1", Action.JAB, 30.0, None) == pytest.approx(4.0 + 0.5 * (30.0 - 4.0))


def test_greedy_choice_takes_best_allowed_action():
    agent = QAgent(seed=1)
    agent.q["s"] = {"JAB": 1.0, "HOOK": 5.0, "BLOCK": 9.0}
    assert agent.choose("s", (Action.JAB, Action.HOOK), epsilon=0.0) is Action.HOOK


def test_epsilon_one_explores_all_actions():
    agent = QAgent(seed=1)
    allowed = (Action.JAB, Action.HOOK, Action.BLOCK)
    chosen = {agent.choose("s", allowed, epsilon=1.0) for _ in range(200)}
    assert chosen == set(allowed)


def test_q_table_roundtrip_as_json(tmp_path):
    agent = QAgent(alpha=0.2, epsilon=0.05)
    agent.update("nah|x", Action.JAB, 3.0, None)
    agent.episodes = 7
    path = tmp_path / "modell.json"
    agent.save(path)
    data = json.loads(path.read_text(encoding="utf-8"))  # lesbares JSON
    assert data["q"]["nah|x"]["JAB"] == pytest.approx(0.6)
    loaded = QAgent.load(path)
    assert loaded.q == agent.q and loaded.episodes == 7 and loaded.alpha == 0.2


# ---------------------------------------------------------------- Vorhersage
def test_predictor_without_data_knows_nothing():
    assert ActionPredictor().predict() == (None, 0.0)


def test_predictor_learns_alternating_pattern(monkeypatch):
    monkeypatch.setattr(config, "PREDICTOR_MIN_COUNT", 3)
    predictor = ActionPredictor()
    for _ in range(4):
        predictor.observe(Action.JAB)
        predictor.observe(Action.HOOK)
    # Nach "JAB, HOOK" kam 3-mal "JAB": (3 + 0,5) / (3 + 0,5·7) = 3,5 / 6,5
    action, probability = predictor.predict()
    assert action is Action.JAB
    assert probability == pytest.approx(3.5 / 6.5)
    assert predictor.source == "ordnung 2"
    assert sum(predictor.probabilities().values()) == pytest.approx(1.0)


def test_predictor_backs_off_with_little_data(monkeypatch):
    monkeypatch.setattr(config, "PREDICTOR_MIN_COUNT", 3)
    predictor = ActionPredictor()
    for action in (Action.DUCK, Action.DUCK, Action.JAB):
        predictor.observe(action)
    assert predictor.source == "gesamt"
    assert predictor.predict()[0] is Action.DUCK


def test_predictor_ignores_doing_nothing():
    predictor = ActionPredictor()
    predictor.observe(Action.NONE)
    assert predictor.totals == {}


def test_predictor_roundtrip(tmp_path):
    predictor = ActionPredictor()
    for action in (Action.JAB, Action.BLOCK, Action.JAB):
        predictor.observe(action)
    predictor.save(tmp_path / "p.json")
    loaded = ActionPredictor.load(tmp_path / "p.json")
    assert loaded.to_dict() == predictor.to_dict()
    assert ActionPredictor.load(tmp_path / "fehlt.json").totals == {}


# --------------------------------------------------------- Taktischer Automat
def situation(**changes) -> Situation:
    values = dict(distance=40.0, my_hp=100.0, my_stamina=100.0, opp_hp=100.0, opp_stamina=100.0,
                  opp_phase=Phase.IDLE)
    values.update(changes)
    return Situation(**values)


def test_tactical_table_is_consistent():
    for (state, _signal), target in TRANSITIONS.items():
        assert state in Tactic and target in Tactic
    for tactic in Tactic:
        assert ALLOWED_ACTIONS[tactic]


def test_low_stamina_leads_to_recovery_until_stamina_is_back():
    fsm = TacticalFSM()
    assert fsm.update(situation(my_stamina=10)) is Tactic.ERHOLEN
    assert fsm.update(situation(my_stamina=40)) is Tactic.ERHOLEN   # Hysterese: noch nicht genug
    assert fsm.update(situation(my_stamina=60)) is Tactic.AGGRESSIV
    assert set(fsm.allowed_actions) >= {Action.JAB}


def test_opening_leads_to_counter_and_back():
    fsm = TacticalFSM()
    assert fsm.update(situation(opp_phase=Phase.RECOVERY)) is Tactic.KONTER
    assert set(fsm.allowed_actions) <= {Action.JAB, Action.HOOK, Action.UPPERCUT, Action.STEP_FORWARD}
    assert fsm.update(situation()) is Tactic.AGGRESSIV
    assert fsm.transition_counts[(Tactic.AGGRESSIV, Tactic.KONTER)] == 1


def test_falling_behind_makes_defensive():
    fsm = TacticalFSM()
    assert fsm.update(situation(my_hp=50, opp_hp=90)) is Tactic.DEFENSIV
    assert fsm.update(situation(my_hp=60, opp_hp=90)) is Tactic.DEFENSIV
    assert fsm.update(situation(my_hp=88, opp_hp=90)) is Tactic.AGGRESSIV


# -------------------------------------------------------------- Beobachtung
def test_discretization():
    assert distance_bucket(30) == "nah"
    assert distance_bucket(45) == "mittel"
    assert distance_bucket(80) == "weit"
    assert level(90, 100) == "hoch" and level(50, 100) == "mittel" and level(10, 100) == "niedrig"


def test_observation_key_is_readable():
    key = observation_key(situation(opp_phase=Phase.RECOVERY), Action.HOOK, "KONTER")
    assert key == "mittel|ausdauer:hoch|gegner:recovery|vorhersage:haken|KONTER"


def test_observation_tells_hook_and_uppercut_apart():
    hook = observation_key(situation(opp_phase=Phase.STARTUP, opp_attack=Action.HOOK), None, "DEFENSIV")
    upper = observation_key(situation(opp_phase=Phase.STARTUP, opp_attack=Action.UPPERCUT),
                            Action.UPPERCUT, "DEFENSIV")
    assert "gegner:startup_haken" in hook and "gegner:startup_uppercut" in upper
    assert "vorhersage:uppercut" in upper


def test_engine_reports_new_actions_once():
    engine = make_engine()
    events = press(engine, Action.BLOCK)
    assert [e.action for e in events if e.kind is EventKind.ACTION] == [Action.BLOCK]
    events = run(engine, Action.BLOCK, ticks=5)
    assert not [e for e in events if e.kind is EventKind.ACTION]  # Halten ist keine neue Aktion


# -------------------------------------------------------------------- Reward
def test_reward_for_hit_and_ko():
    engine = make_engine(distance=40)
    tracker = RewardTracker()
    tracker.step_reward(stats_of(engine, 0))   # Startwerte merken
    press(engine, Action.JAB)
    run(engine, ticks=10)
    assert tracker.step_reward(stats_of(engine, 0)) == pytest.approx(config.ATTACKS["JAB"]["damage"])
    assert RewardTracker.final_reward("sieg", "KO") == config.REWARD["win_ko"]
    assert RewardTracker.final_reward("niederlage", "KO") == config.REWARD["lose_ko"]
    assert RewardTracker.final_reward("sieg", "PUNKTE") == config.REWARD["win_points"]
    assert RewardTracker.final_reward("unentschieden", "PUNKTE") == 0.0


# --------------------------------------------------------------------- Brain
def test_decision_info_survives_json():
    from ai.brain import DecisionInfo
    info = DecisionInfo(tactic="KONTER", q_values={Action.JAB: 1.25, Action.HOOK: -2.0},
                        chosen=Action.JAB, predicted=Action.DUCK, predicted_probability=0.62,
                        transitions={"AGGRESSIV>KONTER": 3}, last_transition="AGGRESSIV>KONTER",
                        prediction_probs={Action.DUCK: 0.62, Action.JAB: 0.38})
    again = DecisionInfo.from_dict(json.loads(json.dumps(info.to_dict())))
    assert again == info

def test_brain_waits_during_intro():
    engine = Engine(intro_ticks=10)
    brain = Brain(QAgent(seed=1))
    assert brain.choose_action(engine, 1) is Action.NONE
    assert brain.decisions == 0


def test_brain_only_uses_allowed_actions_and_learns():
    agent = QAgent(seed=3)
    brain = Brain(agent, epsilon=0.3, reaction_ticks=5)
    engine = play_match(AggressiveBot(seed=1), brain)
    assert engine.is_over
    assert brain.decisions > 10
    assert agent.q and agent.episodes == 1
    for state, values in agent.q.items():
        tactic = Tactic(state.split("|")[-1])
        assert {Action(a) for a in values} <= set(ALLOWED_ACTIONS[tactic])


def test_brain_without_learning_keeps_table():
    agent = QAgent(seed=3)
    brain = Brain(agent, epsilon=0.3, learning=False)
    play_match(RandomBot(seed=2), brain)
    assert agent.q == {} and agent.episodes == 0


def test_brain_reaction_delay_buffer():
    brain = Brain(QAgent(seed=1), reaction_ticks=7)
    engine = make_engine()
    for _ in range(20):
        brain.choose_action(engine, 1)
        engine.step(Action.NONE, Action.NONE)
    # aktuelle Situation + 7 Ticks Verzögerung + Platz für die Schwankung der Reaktionszeit
    assert len(brain.history) == 8 + config.AI_REACTION_JITTER
    assert 7 - config.AI_REACTION_JITTER <= brain.delay <= 7 + config.AI_REACTION_JITTER


def test_brain_attacks_ducking_opponent_only_with_uppercut():
    from ai.tactical_fsm import allowed_actions_for
    ducking = situation(distance=30, opp_phase=Phase.DUCK)
    allowed = allowed_actions_for(Tactic.AGGRESSIV, ducking)
    assert Action.UPPERCUT in allowed
    assert Action.JAB not in allowed and Action.HOOK not in allowed
    farther = situation(distance=44, opp_phase=Phase.DUCK)   # Uppercut reicht nicht -> näher ran
    assert Action.STEP_FORWARD in allowed_actions_for(Tactic.KONTER, farther)
    assert Action.JAB not in allowed_actions_for(Tactic.KONTER, farther)


def test_brain_feeds_predictor_with_opponent_actions():
    brain = Brain(QAgent(seed=1))
    engine = make_engine()
    events = press(engine, Action.JAB, Action.BLOCK)
    brain.on_events(events, engine)
    brain.choose_action(engine, 1)                # geht mit dem nächsten Tick an die Vorhersage
    assert brain.predictor.totals == {"JAB": 1}   # nur der Gegner (links), nicht die KI selbst


def test_short_training_run_fills_q_table():
    agent = QAgent(seed=5)
    results = train_against(agent, "zufall", episodes=3)
    assert len(results) == 3 and agent.episodes == 3 and len(agent.q) > 20
