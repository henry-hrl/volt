"""Tests für den Chiptune-Sound, den KI-Reflex und die neuen Trainingsgegner."""

import os

import numpy as np
import pygame
import pytest

from ai.brain import Brain, TickInput
from ai.tactical_fsm import ALLOWED_ACTIONS, Tactic, allowed_actions_for
from ai.q_agent import QAgent
from ai.scripted_bots import ReactiveBot, SpamBot
from client import audio
from shared import config
from shared.actions import Action
from shared.engine import Engine
from shared.fighter import Phase
from shared.observation import Situation
from tests.conftest import make_engine, run


# --------------------------------------------------------------------- Sound
def test_note_frequencies():
    assert audio.note_freq("A4") == pytest.approx(440.0)
    assert audio.note_freq("C5") == pytest.approx(523.25, abs=0.01)
    assert audio.note_freq("A2") == pytest.approx(110.0)
    assert audio.note_freq("-") == 0.0


def test_all_effects_are_short_and_not_too_loud():
    effects = audio.make_effects()
    for name in ("hit_light", "hit_heavy", "counter", "block", "dodge", "swing", "bell", "bell_end",
                 "ko", "crowd", "menu_move", "menu_select"):
        wave = effects[name]
        assert np.isfinite(wave).all(), name
        assert 0 < len(wave) < audio.RATE * 3, name          # höchstens 3 Sekunden
        assert np.abs(wave).max() < 1.6, name                 # kaum Übersteuerung


def test_menu_music_is_a_loop_of_some_seconds():
    music = audio.make_menu_music()
    assert 5 * audio.RATE < len(music) < 30 * audio.RATE


def test_square_wave_has_the_right_pitch():
    wave = audio.square(441, 1.0)
    rising_edges = np.sum((wave[1:] > 0) & (wave[:-1] < 0))
    assert rising_edges == pytest.approx(441, abs=2)


def test_audio_works_with_dummy_driver(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_AUDIODRIVER", "dummy")
    pygame.mixer.quit()
    sound = audio.init()
    try:
        assert sound.enabled
        audio.play("hit_heavy")
        sound.set_music("menu")
        assert sound.toggle_mute() is True
        audio.play("bell")                      # stumm: darf nichts tun und nicht abstürzen
        assert sound.toggle_mute() is False
        sound.set_music(None)
    finally:
        audio._instance = None
        pygame.mixer.quit()


def test_play_without_audio_does_nothing():
    audio._instance = None
    audio.play("hit_light")


# --------------------------------------------------------------------- Reflex
def tick(phase: Phase) -> TickInput:
    return TickInput(True, True, Situation(40, 100, 100, 100, 100, phase), (0, 0, 0, 0, 0, 0))


def test_brain_reacts_when_opponent_starts_a_punch():
    brain = Brain(QAgent(seed=1), reaction_ticks=3)
    brain.delay = 3                           # ohne zufällige Schwankung (für den Test)
    for _ in range(3 + config.AI_REACTION_JITTER):
        brain.step(tick(Phase.IDLE))
    brain.ticks_until_decision = 100          # regulärer Entscheidungstakt weit weg
    decisions = brain.decisions
    for _ in range(3):                        # Gegner holt aus – sichtbar erst nach 3 Ticks
        brain.step(tick(Phase.STARTUP))
        assert brain.decisions == decisions
    brain.step(tick(Phase.STARTUP))
    assert brain.decisions == decisions + 1   # Reflex: sofort neu entscheiden


# ------------------------------------------------------------------ neue Bots
def test_spam_bot_keeps_its_favourite_punch():
    bot = SpamBot(seed=4)
    engine = make_engine(distance=30)
    choices = [bot.decide(engine, 0) for _ in range(50)]
    assert choices.count(bot.favourite) > 35


def test_reactive_bot_reacts_with_human_delay():
    bot = ReactiveBot(seed=1)
    engine = make_engine(distance=36)
    for _ in range(5):
        bot.choose_action(engine, 0)              # Gegner steht ruhig
    engine.step(Action.NONE, Action.HOOK)         # Gegner holt aus
    bot.choose_action(engine, 0)
    assert bot.decide(engine, 0) is not Action.DUCK   # sieht das Ausholen noch nicht
    for _ in range(config.BOT_REACTION_TICKS):
        bot.choose_action(engine, 0)
    assert bot.decide(engine, 0) is Action.DUCK       # jetzt schon -> ducken


def test_reactive_bot_counters_an_opening():
    bot = ReactiveBot(seed=1)
    engine = make_engine(distance=36)
    bot._seen.append((Phase.RECOVERY, Action.HOOK))
    assert bot.decide(engine, 0) is Action.JAB


# ---------------------------------------------------------- Reichweiten-Filter
def test_reach_filter_removes_punches_that_cannot_hit():
    far = Situation(120, 100, 100, 100, 100, Phase.IDLE)
    assert allowed_actions_for(Tactic.AGGRESSIV, far) == (Action.STEP_FORWARD,)
    assert allowed_actions_for(Tactic.KONTER, far) == (Action.STEP_FORWARD,)
    mid = Situation(44, 100, 100, 100, 100, Phase.IDLE)
    allowed = allowed_actions_for(Tactic.AGGRESSIV, mid)
    assert Action.JAB in allowed and Action.HOOK not in allowed and Action.UPPERCUT not in allowed
    assert Action.DUCK in allowed
    near = Situation(30, 100, 100, 100, 100, Phase.IDLE)
    assert set(allowed_actions_for(Tactic.AGGRESSIV, near)) == set(ALLOWED_ACTIONS[Tactic.AGGRESSIV])


def test_ai_walks_to_an_opponent_waiting_in_the_corner():
    """Der Spieler bleibt in seiner Ecke stehen: Volt muss zu ihm kommen und treffen."""
    brain = Brain(QAgent(seed=1), epsilon=0.0, reaction_ticks=8, learning=False)
    engine = Engine(intro_ticks=0)
    engine.fighters[0].x = config.RING_LEFT
    closest = engine.distance
    for _ in range(600):
        engine.step(Action.NONE, brain.choose_action(engine, 1))
        closest = min(closest, engine.distance)
    assert closest < 48                    # ist bis in Schlagweite herangekommen ...
    assert engine.fighters[1].stats.punches_landed > 0   # ... und hat getroffen
