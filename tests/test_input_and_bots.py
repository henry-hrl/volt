"""Tests für die Tastatur-Übersetzung, die Scripted Bots und den Smoke-Test."""

import os

import pytest

from ai.scripted_bots import BOT_TYPES
from client.input_handler import PlayerInput
from shared import config
from shared.actions import Action
from shared.engine import Engine


# ------------------------------------------------------------------ Eingabe
def test_buffered_attack_fires_when_fighter_can_act():
    player = PlayerInput()
    player.press(Action.JAB)
    assert player.next_action(can_act=False) is Action.NONE
    assert player.next_action(can_act=True) is Action.JAB
    assert player.next_action(can_act=True) is Action.NONE  # nur einmal


def test_buffered_attack_expires():
    player = PlayerInput()
    player.press(Action.HOOK)
    for _ in range(config.INPUT_BUFFER_TICKS):
        player.next_action(can_act=False)
    assert player.next_action(can_act=True) is Action.NONE


def test_held_keys_priority():
    player = PlayerInput()
    player.press(Action.STEP_FORWARD)
    assert player.next_action(True) is Action.STEP_FORWARD
    player.press(Action.DUCK)
    assert player.next_action(True) is Action.DUCK
    player.press(Action.BLOCK)
    assert player.next_action(True) is Action.BLOCK
    player.release(Action.BLOCK)
    player.release(Action.DUCK)
    player.press(Action.STEP_BACK)
    assert player.next_action(True) is Action.NONE  # vor + zurück heben sich auf


# --------------------------------------------------------------------- Bots
def play_bot_match(left_name, right_name, seed):
    engine = Engine(intro_ticks=0, break_ticks=0)
    left, right = BOT_TYPES[left_name](seed), BOT_TYPES[right_name](seed + 1)
    for _ in range(config.ROUNDS * config.ROUND_SECONDS * config.TICKS_PER_SECOND + 10):
        if engine.is_over:
            break
        engine.step(left.choose_action(engine, 0), right.choose_action(engine, 1))
    return engine


@pytest.mark.parametrize("left", list(BOT_TYPES))
@pytest.mark.parametrize("right", list(BOT_TYPES))
def test_bot_matches_finish(left, right):
    engine = play_bot_match(left, right, seed=3)
    assert engine.is_over


def test_bots_are_reproducible_with_seed():
    a = play_bot_match("aggressiv", "zufall", seed=7)
    b = play_bot_match("aggressiv", "zufall", seed=7)
    assert a.tick_count == b.tick_count
    assert [f.hp for f in a.fighters] == [f.hp for f in b.fighters]


def test_aggressive_bot_lands_punches():
    engine = play_bot_match("aggressiv", "zufall", seed=1)
    assert engine.fighters[0].stats.punches_landed > 0


# ---------------------------------------------------------------- Smoke-Test
def test_game_smoke_runs_without_window(monkeypatch):
    """Startet das echte Spiel ohne sichtbares Fenster (Dummy-Videotreiber)."""
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    monkeypatch.setitem(os.environ, "SDL_AUDIODRIVER", "dummy")
    from client.main import run
    assert run(["--smoke", "--seconds", "0.5"]) == 0
