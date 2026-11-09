"""Tests für Ausdauer, Runden, Pausen, K.O. und Punktwertung."""

import pytest

from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind, MatchPhase
from shared.fighter import FighterState
from tests.conftest import make_engine, press, run


# ----------------------------------------------------------------- Ausdauer
def regen_after(action: Action) -> float:
    engine = make_engine(distance=100)
    engine.fighters[0].stamina = 50.0
    run(engine, action, Action.NONE, ticks=10)
    return engine.fighters[0].stamina - 50.0


def test_idle_regenerates_fastest():
    idle, walk, guard = regen_after(Action.NONE), regen_after(Action.STEP_BACK), regen_after(Action.BLOCK)
    assert idle > walk > guard > 0
    assert idle == pytest.approx(10 * config.STAMINA_REGEN_IDLE)


def test_no_regeneration_while_attacking():
    engine = make_engine(distance=100)
    press(engine, Action.HOOK)
    after_start = engine.fighters[0].stamina
    run(engine, ticks=5)
    assert engine.fighters[0].stamina == after_start


def test_stamina_never_exceeds_maximum():
    engine = make_engine()
    run(engine, ticks=100)
    assert engine.fighters[0].stamina == config.MAX_STAMINA


# ------------------------------------------------------------------- Runden
@pytest.fixture
def short_rounds(monkeypatch):
    """Runden von 1 Sekunde, damit die Tests schnell sind."""
    monkeypatch.setattr(config, "ROUND_SECONDS", 1)


def test_intro_freezes_fighters():
    engine = Engine(intro_ticks=10)
    start = engine.fighters[0].x
    run(engine, Action.STEP_FORWARD, ticks=9)
    assert engine.phase is MatchPhase.INTRO
    assert engine.fighters[0].x == start
    events = run(engine, ticks=1)
    assert engine.phase is MatchPhase.FIGHTING
    assert EventKind.ROUND_START in [e.kind for e in events]


def test_round_ends_and_break_restores_partially(short_rounds):
    engine = Engine(intro_ticks=0, break_ticks=5)
    left = engine.fighters[0]
    left.hp = 50.0
    left.x = 60.0
    run(engine, ticks=config.TICKS_PER_SECOND)
    assert engine.phase is MatchPhase.ROUND_BREAK
    run(engine, ticks=5)
    assert engine.round == 2
    assert left.hp == pytest.approx(50.0 + 50.0 * config.BREAK_HP_RECOVERY)
    assert left.x == config.START_X_LEFT  # zurück in der Startposition


def test_match_is_decided_on_points_after_last_round(short_rounds):
    engine = make_engine(distance=40)
    press(engine, Action.JAB)  # links landet einen Treffer
    run(engine, ticks=config.ROUNDS * config.TICKS_PER_SECOND)
    assert engine.is_over
    assert engine.round == config.ROUNDS
    assert engine.winner == 0
    assert engine.result_reason == "PUNKTE"


def test_no_damage_means_draw(short_rounds):
    engine = make_engine()
    run(engine, ticks=config.ROUNDS * config.TICKS_PER_SECOND)
    assert engine.is_over and engine.winner is None


def test_knockout_ends_match_immediately():
    engine = make_engine(distance=40)
    engine.fighters[1].hp = 3.0
    press(engine, Action.JAB)
    events = run(engine, ticks=10)
    assert engine.is_over
    assert engine.winner == 0 and engine.result_reason == "KO"
    assert engine.fighters[1].state is FighterState.KO
    assert EventKind.KO in [e.kind for e in events]
    ticks = engine.tick_count
    run(engine, ticks=10)
    assert engine.tick_count == ticks + 10 and engine.fighters[1].hp == 0  # nichts passiert mehr


def test_engine_is_deterministic():
    """Gleiche Eingaben -> exakt gleicher Ablauf. Wichtig fürs Training."""
    pattern = [Action.STEP_FORWARD] * 30 + [Action.JAB, Action.NONE, Action.HOOK] * 20

    def play():
        engine = Engine(intro_ticks=0)
        for i, action in enumerate(pattern * 5):
            engine.step(action, pattern[(i * 7) % len(pattern)])
        return [(f.x, f.hp, f.stamina, f.state) for f in engine.fighters]

    assert play() == play()
