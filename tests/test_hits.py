"""Tests für Treffer, Block, Ducken und Konter (das Schere-Stein-Papier-Prinzip)."""

import pytest

from shared import config
from shared.actions import Action
from shared.engine import EventKind
from shared.fighter import FighterState
from tests.conftest import make_engine, press, run

A = config.ATTACKS


def attack_until_done(engine, attack, defender_action=Action.NONE):
    """Linker Kämpfer schlägt einmal, rechter hält die angegebene Aktion."""
    events = press(engine, attack, defender_action)
    spec = A[attack.value]
    events += run(engine, Action.NONE, defender_action, spec["startup"] + spec["active"] + 1)
    return events


def kinds(events):
    return [e.kind for e in events]


def test_jab_hits_in_reach():
    engine = make_engine(distance=40)
    events = attack_until_done(engine, Action.JAB)
    right = engine.fighters[1]
    assert right.hp == pytest.approx(config.MAX_HP - A["JAB"]["damage"])
    assert EventKind.HIT in kinds(events)
    assert right.state is FighterState.HITSTUN


def test_jab_misses_out_of_reach():
    engine = make_engine(distance=A["JAB"]["reach"] + 10)
    attack_until_done(engine, Action.JAB)
    assert engine.fighters[1].hp == config.MAX_HP
    assert engine.fighters[0].stats.whiffs == 1


@pytest.mark.parametrize("attack", [Action.JAB, Action.HOOK])
def test_duck_dodges_jab_and_hook(attack):
    engine = make_engine(distance=30)
    events = attack_until_done(engine, attack, defender_action=Action.DUCK)
    assert engine.fighters[1].hp == config.MAX_HP
    assert EventKind.DODGE in kinds(events)
    assert engine.fighters[1].stats.dodges == 1


def test_uppercut_hits_ducking_opponent_double():
    engine = make_engine(distance=30)
    attack_until_done(engine, Action.UPPERCUT, defender_action=Action.DUCK)
    expected = A["UPPERCUT"]["damage"] * config.DUCK_UPPERCUT_FACTOR
    assert engine.fighters[1].hp == pytest.approx(config.MAX_HP - expected)


@pytest.mark.parametrize("attack", [Action.JAB, Action.HOOK, Action.UPPERCUT])
def test_block_reduces_damage_and_costs_stamina(attack):
    engine = make_engine(distance=30)
    events = attack_until_done(engine, attack, defender_action=Action.BLOCK)
    right = engine.fighters[1]
    spec = A[attack.value]
    assert right.hp == pytest.approx(config.MAX_HP - spec["damage"] * spec["block_factor"])
    block_cost = spec["stamina_cost"] * config.BLOCK_STAMINA_SHARE
    assert right.stamina < config.MAX_STAMINA - block_cost + 1.0
    assert right.state is FighterState.BLOCK  # bleibt in der Deckung
    assert EventKind.BLOCK in kinds(events)


def test_counter_hit_during_recovery_deals_extra_damage():
    # Rechts schlägt einen Uppercut ins Leere (zu weit weg) und ist danach in der Recovery.
    engine = make_engine(distance=40)
    press(engine, Action.NONE, Action.UPPERCUT)
    up = A["UPPERCUT"]
    run(engine, ticks=up["startup"] + up["active"])
    assert engine.fighters[1].state is FighterState.UPPERCUT_RECOVERY
    # Jetzt kontert links mit einem Jab.
    attack_until_done(engine, Action.JAB)
    expected = A["JAB"]["damage"] * config.COUNTER_DAMAGE_FACTOR
    assert engine.fighters[1].hp == pytest.approx(config.MAX_HP - expected)
    assert engine.fighters[0].stats.counters == 1


def test_simultaneous_jabs_trade():
    engine = make_engine(distance=40)
    press(engine, Action.JAB, Action.JAB)
    run(engine, ticks=A["JAB"]["startup"] + 1)
    left, right = engine.fighters
    assert left.hp == right.hp == pytest.approx(config.MAX_HP - A["JAB"]["damage"])


def test_hit_pushes_defender_back():
    engine = make_engine(distance=40)
    attack_until_done(engine, Action.JAB)
    assert engine.distance == pytest.approx(40 + config.HIT_PUSHBACK)


def test_hitstun_blocks_inputs():
    engine = make_engine(distance=40)
    attack_until_done(engine, Action.JAB)
    right = engine.fighters[1]
    assert right.state is FighterState.HITSTUN
    press(engine, Action.NONE, Action.BLOCK)
    assert right.state is FighterState.HITSTUN


def test_punch_hits_only_once():
    engine = make_engine(distance=40)
    attack_until_done(engine, Action.HOOK)
    assert engine.fighters[0].stats.punches_landed == 1


def test_exhausted_punch_is_weaker():
    engine = make_engine(distance=40)
    engine.fighters[0].stamina = 0.0
    press(engine, Action.JAB)
    run(engine, ticks=30)
    expected = A["JAB"]["damage"] * config.EXHAUSTED_DAMAGE_FACTOR
    assert engine.fighters[1].hp == pytest.approx(config.MAX_HP - expected)


def test_fighters_cannot_walk_through_each_other():
    engine = make_engine(distance=40)
    run(engine, Action.STEP_FORWARD, Action.STEP_FORWARD, ticks=100)
    assert engine.distance == pytest.approx(config.MIN_DISTANCE)


def test_ropes_stop_walking_back():
    engine = make_engine(distance=40)
    run(engine, Action.STEP_BACK, Action.STEP_BACK, ticks=400)
    assert engine.fighters[0].x == config.RING_LEFT
    assert engine.fighters[1].x == config.RING_RIGHT


def test_guard_breaks_without_stamina():
    engine = make_engine(distance=30)
    engine.fighters[1].stamina = 1.0   # zu wenig, um einen Haken zu blocken
    events = attack_until_done(engine, Action.HOOK, defender_action=Action.BLOCK)
    assert engine.fighters[1].hp == pytest.approx(config.MAX_HP - A["HOOK"]["damage"])
    assert EventKind.GUARD_BREAK in kinds(events)
    assert engine.fighters[1].state is FighterState.HITSTUN
