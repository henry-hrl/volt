"""Tests für Pixel-Schrift, Sprites und Effekte (ohne sichtbares Fenster)."""

import os

import pygame
import pytest

from client.render import palette as pal
from client.render.effects import Effects
from client.render.pixel_font import GLYPH_HEIGHT, GLYPH_WIDTH, GLYPHS, PixelFont, normalize, text_size
from client.render.sprites import (ALL_FRAMES, SPRITE_HEIGHT, SPRITE_WIDTH, STATE_FRAMES, SpriteBank,
                                   frame_name)
from shared.actions import Action
from shared.engine import EventKind, GameEvent
from shared.fighter import FighterState
from tests.conftest import make_engine


@pytest.fixture(autouse=True)
def headless_pygame(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    yield


# ------------------------------------------------------------------ Schrift
def test_palette_has_16_colors():
    assert len(set(pal.PALETTE)) == 16


def test_every_glyph_is_5x7():
    for char, rows in GLYPHS.items():
        assert len(rows) == GLYPH_HEIGHT, char
        assert all(len(row) == GLYPH_WIDTH for row in rows), char


def test_text_is_normalized_to_uppercase_with_umlauts():
    assert normalize("Runde ä!") == "RUNDE Ä!"
    assert normalize("@") == "?"


def test_text_size_single_and_multiline():
    assert text_size("AB") == (11, 7)
    assert text_size("AB\nC", scale=2) == (22, 34)
    assert PixelFont().render("AB", scale=2).get_size() == (22, 14)


# ------------------------------------------------------------------ Sprites
def test_every_fighter_state_has_a_frame():
    for state in FighterState:
        assert state in STATE_FRAMES
        assert frame_name(state, anim_tick=0) in ALL_FRAMES


def test_idle_animation_changes_over_time():
    names = {frame_name(FighterState.IDLE, tick) for tick in range(60)}
    assert names == {"idle_0", "idle_1"}


@pytest.mark.parametrize("skin", ["player", "ai"])
def test_all_frames_can_be_drawn(skin):
    bank = SpriteBank(asset_dir=None)
    for name in ALL_FRAMES:
        image = bank.frame(skin, name)
        assert image.get_size() == (SPRITE_WIDTH, SPRITE_HEIGHT)
        assert pygame.mask.from_surface(image).count() > 200  # es ist wirklich etwas gemalt


def test_flipped_and_flash_frames():
    bank = SpriteBank(asset_dir=None)
    normal = bank.frame("player", "jab_active", facing=1)
    flipped = bank.frame("player", "jab_active", facing=-1)
    assert pygame.mask.from_surface(normal).count() == pygame.mask.from_surface(flipped).count()
    flash = bank.frame("player", "jab_active", flash=True)
    x, y = pygame.mask.from_surface(normal).outline()[0]  # irgendein sichtbarer Pixel
    assert flash.get_at((x, y))[:3] == pal.WHITE           # ist im Blitz-Bild weiß


def test_png_files_replace_generated_sprites(tmp_path):
    folder = tmp_path / "player"
    folder.mkdir()
    custom = pygame.Surface((SPRITE_WIDTH, SPRITE_HEIGHT), pygame.SRCALPHA)
    custom.fill((*pal.GREEN, 255))
    pygame.image.save(custom, str(folder / "idle_0.png"))
    bank = SpriteBank(asset_dir=tmp_path)
    assert bank.frame("player", "idle_0").get_at((5, 5))[:3] == pal.GREEN
    assert bank.frame("player", "idle_1").get_at((5, 5))[3] == 0  # ohne PNG: gezeichnet


# ------------------------------------------------------------------ Effekte
def hit_event(action=Action.UPPERCUT, counter=False, damage=15.0):
    return GameEvent(EventKind.HIT, attacker=0, defender=1, action=action, damage=damage, counter=counter)


def test_hard_hit_shakes_and_stops():
    effects = Effects(seed=1)
    effects.on_events([hit_event()], make_engine())
    assert effects.shake_ticks > 0 and effects.hitstop > 0
    assert effects.flash_ticks[1] > 0 and effects.particles


def test_jab_does_not_shake():
    effects = Effects(seed=1)
    effects.on_events([hit_event(Action.JAB, damage=4.0)], make_engine())
    assert effects.shake_ticks == 0 and effects.hitstop == 0


def test_counter_shows_text_and_effects_fade_out():
    effects = Effects(seed=1)
    effects.on_events([hit_event(counter=True)], make_engine())
    assert any(t.text == "KONTER!" for t in effects.texts)
    for _ in range(100):
        effects.update()
    assert not effects.particles and not effects.texts
    assert effects.shake_ticks == effects.hitstop == 0
    assert effects.shake_offset() == (0, 0)


def test_knockout_flashes_screen():
    effects = Effects(seed=1)
    effects.on_events([GameEvent(EventKind.KO, 0, 1, Action.HOOK)], make_engine())
    assert effects.screen_flash > 0 and effects.excitement == 1.0
