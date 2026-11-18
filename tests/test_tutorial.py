"""Tests für das Tutorial: Schritte, Ziele, Überspringen, erster Start."""

import argparse
import json
import os

import pygame
import pytest

from client import mouse
from client.app import App
from client.main import first_scene
from client.scenes.menus import TitleScene
from client.scenes.tutorial_scene import TutorialScene, build_steps
from client.settings import Settings
from shared import config
from tests.test_online_ui import key, render


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    application = App()
    application.use_server = False
    return application


def keycode(control: str) -> int:
    return pygame.key.key_code(config.CONTROLS[control])


def down(scene, control):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=keycode(control), unicode="", mod=0))


def up(scene, control):
    scene.handle_event(pygame.event.Event(pygame.KEYUP, key=keycode(control), unicode="", mod=0))


def play_step(scene, max_ticks=1500):
    """Ein einfacher "Spieler", der die Aufgabe des aktuellen Schritts erledigt."""
    start = scene.index
    step = scene.step
    held = None
    walking = False
    for tick in range(max_ticks):
        if scene.index != start or scene.next_scene is not None:
            break
        if step.goal == "enter":
            key(scene, pygame.K_RETURN)
        elif step.goal == "near" and held is None:
            down(scene, "STEP_FORWARD")
            held = "STEP_FORWARD"
        elif step.goal == "hit":
            far = scene.engine.distance > 30
            if far and not walking:                 # hingehen (Taste halten)
                down(scene, "STEP_FORWARD")
                walking = True
            elif not far and walking:
                up(scene, "STEP_FORWARD")
                walking = False
            elif not far and tick % 20 == 0:        # zuschlagen
                down(scene, step.action.value)
                up(scene, step.action.value)
        elif step.goal == "dodge" and held is None:
            down(scene, "DUCK")
            held = "DUCK"
        elif step.goal == "block" and held is None:
            down(scene, "BLOCK")
            held = "BLOCK"
        scene.update()
    if held:
        up(scene, held)
    if walking:
        up(scene, "STEP_FORWARD")
    assert scene.index != start or scene.next_scene is not None, f"Schritt '{step.title}' nicht geschafft"


def test_steps_show_the_own_keys(monkeypatch):
    monkeypatch.setitem(config.CONTROLS, "JAB", "space")
    text = " ".join(line for step in build_steps() for line in step.lines)
    assert "LEERTASTE: JAB" in text and f"JE {config.ROUND_SECONDS} SEKUNDEN" in text


def test_tutorial_can_be_played_through(app):
    scene = TutorialScene(app)
    for _ in range(len(scene.steps)):
        play_step(scene)
        render(scene, ticks=1)
    assert isinstance(scene.next_scene, TitleScene)
    assert app.settings.tutorial_done
    assert json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))["tutorial_done"] is True


def test_nobody_is_knocked_out_and_the_clock_stands_still(app):
    scene = TutorialScene(app)
    scene.index = 2                                 # Jab-Schritt
    scene.engine.fighters[1].hp = 5
    scene.update()
    assert scene.engine.fighters[1].hp == config.MAX_HP and not scene.engine.is_over
    left = scene.engine.round_ticks_left
    for _ in range(100):
        scene.update()
    assert scene.engine.round_ticks_left == left


def test_tutorial_can_be_skipped_with_escape_or_the_button(app):
    scene = TutorialScene(app)
    render(scene, ticks=1)
    key(scene, pygame.K_ESCAPE)
    assert isinstance(scene.next_scene, TitleScene) and app.settings.tutorial_done
    app.settings.tutorial_done = False
    scene = TutorialScene(app)
    mouse.begin_frame(scene)
    render(scene, ticks=1)
    skip = next(s for s in mouse.spots() if s.keys == (pygame.K_ESCAPE,))
    for event in mouse.translate(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                                    pos=(skip.rect.centerx * 2, skip.rect.centery * 2)),
                                 scene, (1280, 720)):
        scene.handle_event(event)
    assert isinstance(scene.next_scene, TitleScene)


def test_space_does_not_skip_info_steps(app):
    scene = TutorialScene(app)
    down(scene, "BLOCK")                            # Leertaste = Blocken, nicht "weiter"
    down(scene, "JAB")
    assert scene.index == 0
    key(scene, pygame.K_RETURN)
    assert scene.index == 1


def test_first_start_opens_the_tutorial(app):
    args = argparse.Namespace(smoke=False, scene="title")
    assert isinstance(first_scene(app, args), TutorialScene)      # neue Spieler: Tutorial
    app.settings.tutorial_done = True
    assert isinstance(first_scene(app, args), TitleScene)


def test_existing_players_are_not_sent_to_the_tutorial():
    assert not Settings.load().tutorial_done                       # ganz neu: keine Datei
    config.SETTINGS_FILE.write_text(json.dumps({"player_name": "MAX"}), encoding="utf-8")
    assert Settings.load().tutorial_done                           # alte Datei: schon bekannt


def test_title_menu_offers_the_tutorial(app):
    title = TitleScene(app)
    labels = [label for label, _ in title.menu.items]
    title.menu.selected = labels.index("TUTORIAL")
    key(title, pygame.K_RETURN)
    assert isinstance(title.next_scene, TutorialScene)
