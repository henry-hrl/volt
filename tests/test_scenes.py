"""Tests für Menüs und Szenenwechsel (Titel -> Schwierigkeit -> Kampf -> Ergebnis)."""

import os

import pygame
import pytest

from client.app import App
from client.scenes.base import Menu
from client.scenes.fight_scene import FightScene
from client.scenes.menus import DifficultyScene, TitleScene
from client.scenes.stats_scene import StatsScene
from client.scenes.result_scene import ResultScene
from shared import config


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    app = App()
    app.use_server = False   # Tests sprechen nie mit einem echten KI-Server
    return app


def key(scene, k):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k))
    return scene.next_scene


def render(scene, ticks=5):
    """Ein paar Ticks laufen lassen und zeichnen – darf nicht abstürzen."""
    world = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT))
    ui = pygame.Surface((config.INTERNAL_WIDTH * 2, config.INTERNAL_HEIGHT * 2), pygame.SRCALPHA)
    for _ in range(ticks):
        scene.update()
        scene.draw_world(world)
        scene.draw_ui(ui)


def test_menu_navigation_wraps_around():
    menu = Menu([("A", "a"), ("B", "b"), ("C", "c")])
    assert menu.handle_key(pygame.K_UP) is None
    assert menu.selected_key == "c"
    menu.handle_key(pygame.K_s)
    assert menu.handle_key(pygame.K_RETURN) == "a"


def test_title_to_difficulty_to_fight(app):
    title = TitleScene(app)
    render(title)
    difficulty = key(title, pygame.K_RETURN)
    assert isinstance(difficulty, DifficultyScene)
    render(difficulty)
    key(difficulty, pygame.K_DOWN)  # Profi -> Champion
    fight = key(difficulty, pygame.K_RETURN)
    assert isinstance(fight, FightScene)
    assert app.difficulty == "champion"
    render(fight, ticks=120)


@pytest.mark.parametrize("scene_class", [StatsScene])
def test_info_scenes_render_and_return(app, scene_class):
    scene = scene_class(app)
    render(scene)
    assert isinstance(key(scene, pygame.K_ESCAPE), TitleScene)


def test_pause_and_give_up(app):
    fight = FightScene(app)
    key(fight, pygame.K_ESCAPE)
    assert fight.paused
    tick_before = fight.engine.tick_count
    render(fight, ticks=10)
    assert fight.engine.tick_count == tick_before  # Pause hält die Engine an
    key(fight, pygame.K_DOWN)
    assert isinstance(key(fight, pygame.K_RETURN), TitleScene)


def test_match_end_leads_to_result_and_back(app):
    fight = FightScene(app)
    fight.engine.fighters[1].hp = 0.0
    fight.engine._finish(0, "KO", [])
    for _ in range(config.KO_SCENE_DELAY_TICKS):
        fight.update()
    result = fight.next_scene
    assert isinstance(result, ResultScene)
    assert result.headline()[0] == "SIEG!"
    render(result)
    rematch = key(result, pygame.K_RETURN)
    assert isinstance(rematch, FightScene)
    result.next_scene = None
    key(result, pygame.K_DOWN)
    assert isinstance(key(result, pygame.K_RETURN), TitleScene)


def test_player_keys_reach_the_fighter(app):
    fight = FightScene(app)
    fight.engine.phase_timer = 1  # Intro überspringen
    fight.update()
    key(fight, pygame.K_j)
    fight.update()
    assert fight.engine.fighters[0].current_attack is not None


def test_champion_saves_what_it_learned(app):
    """Nach dem Kampf speichert der Champion sein Modell und das Spielerprofil."""
    from ai.predictor import profile_path
    from ai.q_agent import model_path
    from shared.actions import Action
    app.difficulty = "champion"
    fight = FightScene(app)
    engine = fight.engine
    engine.phase_timer = 1
    fight.player_input.press(Action.JAB)
    for _ in range(30):          # ein paar Ticks boxen, damit die KI Entscheidungen trifft
        fight.update()
    engine._finish(0, "KO", [])  # Kampf beenden
    fight.update()
    assert fight.match_finished and fight.ai.brain.agent.episodes == 1
    assert model_path("champion").exists()
    assert profile_path().exists()


def test_title_menu_has_no_separate_controls_entry(app):
    title = TitleScene(app)
    labels = [label for label, _ in title.menu.items]
    assert "STEUERUNG" not in labels and "EINSTELLUNGEN" in labels
    from client.scenes.settings_scene import SettingsScene
    assert "STEUERUNG" in SettingsScene.LABELS.values()   # Steuerung steckt in den Einstellungen
