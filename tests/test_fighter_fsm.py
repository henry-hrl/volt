"""Tests für den Kämpfer-Automaten (Übergangstabelle und Phasen)."""

from shared import config
from shared.actions import Action
from shared.fighter import (ACTIONABLE_STATES, TIMER_TARGETS, TRANSITIONS, Event, Fighter,
                            FighterState, Phase)


def new_fighter() -> Fighter:
    return Fighter(0, 100, facing=+1)


def run_timer(fighter: Fighter, ticks: int) -> None:
    for _ in range(ticks):
        fighter.tick_timer()


def test_every_actionable_state_reacts_to_every_action():
    for state in ACTIONABLE_STATES:
        for action in Action:
            assert (state, action) in TRANSITIONS


def test_every_timed_state_has_timer_transition():
    for state in TIMER_TARGETS:
        assert (state, Event.TIMER_DONE) in TRANSITIONS


def test_ko_is_final_until_round_reset():
    exits = {trigger for (state, trigger) in TRANSITIONS if state is FighterState.KO}
    assert exits == {Event.ROUND_RESET}


def test_jab_runs_through_startup_active_recovery():
    f = new_fighter()
    jab = config.ATTACKS["JAB"]
    assert f.handle(Action.JAB)
    assert f.state is FighterState.JAB_STARTUP
    run_timer(f, jab["startup"])
    assert f.state is FighterState.JAB_ACTIVE
    run_timer(f, jab["active"])
    assert f.state is FighterState.JAB_RECOVERY
    run_timer(f, jab["recovery"])
    assert f.state is FighterState.IDLE


def test_whiff_is_counted_when_active_phase_ends_without_hit():
    f = new_fighter()
    f.handle(Action.JAB)
    run_timer(f, config.ATTACKS["JAB"]["startup"] + config.ATTACKS["JAB"]["active"])
    assert f.stats.whiffs == 1


def test_inputs_are_ignored_during_attack():
    f = new_fighter()
    f.handle(Action.HOOK)
    assert not f.can_act
    assert not f.handle(Action.BLOCK)
    assert f.state is FighterState.HOOK_STARTUP


def test_hit_interrupts_attack_and_sets_hitstun_duration():
    f = new_fighter()
    f.handle(Action.UPPERCUT)
    f.handle(Event.HIT, duration=12)
    assert f.state is FighterState.HITSTUN
    assert f.phase is Phase.HITSTUN
    run_timer(f, 11)
    assert f.state is FighterState.HITSTUN
    run_timer(f, 1)
    assert f.state is FighterState.IDLE


def test_attack_costs_stamina():
    f = new_fighter()
    f.handle(Action.JAB)
    assert f.stamina == config.MAX_STAMINA - config.ATTACKS["JAB"]["stamina_cost"]
    assert f.stats.punches_thrown == 1


def test_exhausted_attack_is_slower():
    f = new_fighter()
    f.stamina = 0.0
    f.handle(Action.JAB)
    assert f.attack_exhausted
    expected = round(config.ATTACKS["JAB"]["startup"] * config.EXHAUSTED_TIME_FACTOR)
    assert f.state_timer == expected


def test_block_and_duck_are_held_states():
    f = new_fighter()
    f.handle(Action.BLOCK)
    assert f.state is FighterState.BLOCK and f.can_act
    f.handle(Action.DUCK)
    assert f.state is FighterState.DUCK
    f.handle(Action.NONE)
    assert f.state is FighterState.IDLE
