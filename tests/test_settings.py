"""Tests für Einstellungen (Lautstärke, Tasten, DEBUG) und die verkleinerbare DEBUG-Ansicht."""

import json
import os

import pygame
import pytest

from ai.brain import DecisionInfo
from client.app import App
from client.fsm_view import FsmView
from client.render.pixel_font import PixelFont
from client.scenes.fight_scene import FightScene, build_key_map
from client.scenes.settings_scene import KeybindScene, SettingsScene
from client.settings import Settings
from shared import config
from tests.conftest import make_engine


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    application = App()
    application.use_server = False
    return application


def key(scene, k):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k))


# ------------------------------------------------------------------ Settings
def test_defaults_without_file(app):
    settings = Settings.load()
    assert settings.debug_at_start is False                 # DEBUG standardmäßig aus
    assert settings.controls["DEBUG"] == "f1"


def test_settings_roundtrip_and_apply(app):
    settings = Settings.load()
    settings.sound_volume = 0.3
    settings.debug_size = "klein"
    settings.bind("JAB", "u")
    settings.save()
    loaded = Settings.load()
    assert loaded.sound_volume == 0.3 and loaded.debug_size == "klein"
    loaded.apply()
    assert config.SOUND_VOLUME == 0.3 and config.CONTROLS["JAB"] == "u"
    assert build_key_map()[pygame.K_u] == "JAB"            # neue Kämpfe nutzen die neue Taste


def test_broken_settings_file_falls_back_to_defaults(app):
    config.SETTINGS_FILE.write_text(json.dumps({"sound_volume": "laut", "debug_size": "riesig",
                                                "controls": {"JAB": "gibtsnicht", "FOO": "x"}}),
                                    encoding="utf-8")
    settings = Settings.load()
    assert settings.sound_volume == config.SOUND_VOLUME
    assert settings.debug_size in config.DEBUG_SIZES
    assert settings.controls["JAB"] == "j" and "FOO" not in settings.controls


def test_binding_a_used_key_swaps_the_keys(app):
    settings = Settings()
    swapped = settings.bind("JAB", "k")          # k war der Haken
    assert swapped == "HOOK"
    assert settings.controls["JAB"] == "k" and settings.controls["HOOK"] == "j"
    with pytest.raises(ValueError):
        settings.bind("JAB", "f11")              # Vollbild-Taste ist reserviert


def test_reset_restores_defaults(app):
    settings = Settings()
    settings.music_volume = 0.0
    settings.bind("DUCK", "x")
    settings.reset()
    assert settings.music_volume == config.MUSIC_VOLUME and settings.controls["DUCK"] == "s"


# ------------------------------------------------------------- Bildschirme
def test_settings_scene_changes_volume_and_saves(app):
    scene = SettingsScene(app)
    key(scene, pygame.K_d)                       # Farbe: blau -> rot
    assert app.settings.player_color == "rot"
    key(scene, pygame.K_s)
    key(scene, pygame.K_d)                       # Effekte +10 %
    assert app.settings.sound_volume == pytest.approx(0.7)
    assert json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))["sound_volume"] == 0.7
    for _ in range(3):
        key(scene, pygame.K_s)                   # runter zu DEBUG-GRÖSSE
    key(scene, pygame.K_a)
    assert app.settings.debug_size == "klein" and config.DEBUG_SIZE == "klein"
    key(scene, pygame.K_s)                       # STEUERUNG
    key(scene, pygame.K_RETURN)
    assert isinstance(scene.next_scene, KeybindScene)


def test_keybind_scene_captures_the_next_key(app):
    scene = KeybindScene(app)
    key(scene, pygame.K_RETURN)                  # erste Steuerung (Schritt zurück) neu belegen
    assert scene.captures_keys
    key(scene, pygame.K_m)                       # M war "Ton an/aus" -> wird getauscht
    assert not scene.captures_keys
    assert app.settings.controls["STEP_BACK"] == "m" and app.settings.controls["MUTE"] == "a"
    assert "GETAUSCHT" in scene.message
    key(scene, pygame.K_RETURN)
    key(scene, pygame.K_ESCAPE)                  # Abbrechen ändert nichts
    assert app.settings.controls["STEP_BACK"] == "m"


def test_debug_view_is_hidden_by_default(app):
    assert FightScene(app).show_states is False


@pytest.mark.parametrize("size", list(config.DEBUG_SIZES))
def test_debug_view_draws_in_every_size(size):
    pygame.init()
    screen = pygame.Surface((1280, 720))
    FsmView(PixelFont()).draw_scaled(screen, DecisionInfo(), make_engine(), ("DU", "VOLT"), size)
    # Panel oben links beginnt immer an derselben Stelle, wird aber je nach Größe kleiner
    assert screen.get_at((10, 126))[:3] != (0, 0, 0)
