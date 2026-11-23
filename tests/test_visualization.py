"""Tests für Automaten-Ansicht (F1), Statistik-Daten und den Statistik-Bildschirm."""

import csv
import json
import os

import pygame
import pytest

from ai.brain import Brain, DecisionInfo
from ai.predictor import ActionPredictor, profile_path
from ai.q_agent import QAgent, model_path
from ai.scripted_bots import AggressiveBot
from ai.tactical_fsm import Tactic, TacticalFSM
from ai.training import play_match
from client import stats_data
from client.fsm_view import EDGES, NODE_POSITIONS, FsmView, _describe_state
from client.render.charts import draw_line_chart
from client.render.pixel_font import PixelFont
from shared import config
from shared.actions import Action
from shared.fighter import Phase
from shared.observation import Situation
from shared.statistics import rolling_mean
from tests.conftest import make_engine


@pytest.fixture(autouse=True)
def headless(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()


def ui_surface():
    return pygame.Surface((640, 360), pygame.SRCALPHA)


# ------------------------------------------------------------ Automaten-Ansicht
def test_graph_shows_every_transition_of_the_table():
    assert len(EDGES) == 9
    assert set(NODE_POSITIONS) == set(Tactic)


def test_fsm_remembers_last_transition():
    fsm = TacticalFSM()
    fsm.update(Situation(40, 100, 100, 100, 100, Phase.RECOVERY))
    assert fsm.last_transition == (Tactic.AGGRESSIV, Tactic.KONTER)


def test_brain_reports_transition_and_prediction_details():
    brain = Brain(QAgent(seed=2), epsilon=0.2, reaction_ticks=4)
    play_match(AggressiveBot(seed=3), brain)
    info = brain.info
    assert info.transitions and ">" in info.last_transition
    assert sum(info.prediction_probs.values()) == pytest.approx(1.0)


def test_used_transition_flashes_then_fades():
    view = FsmView(PixelFont())
    view.update(DecisionInfo(transitions={"AGGRESSIV>KONTER": 1}))
    assert "AGGRESSIV>KONTER" in view.flash
    for _ in range(100):
        view.update(DecisionInfo(transitions={"AGGRESSIV>KONTER": 1}))
    assert view.flash == {}


def test_state_key_is_explained_in_words():
    lines = _describe_state("nah|ausdauer:mittel|gegner:startup_haken|vorhersage:jab|KONTER")
    assert lines == ["ABSTAND: nah   AUSDAUER: mittel", "GEGNER: startup_haken",
                     "VORHERSAGE-GRUPPE: jab"]
    assert _describe_state("") == ["(NOCH KEINE ENTSCHEIDUNG)"]


def test_fsm_view_draws_with_and_without_data():
    view, engine = FsmView(PixelFont()), make_engine()
    view.draw(ui_surface(), DecisionInfo(), engine, ("DU", "VOLT"))
    info = DecisionInfo(tactic="KONTER", signal="LUECKE", last_transition="AGGRESSIV>KONTER",
                        state_key="nah|ausdauer:hoch|gegner:recovery|vorhersage:jab|KONTER",
                        q_values={Action.JAB: 2.0, Action.HOOK: -1.0}, chosen=Action.JAB,
                        predicted=Action.DUCK, predicted_probability=0.6,
                        prediction_probs={Action.DUCK: 0.6, Action.JAB: 0.4},
                        transitions={"AGGRESSIV>KONTER": 2})
    view.update(info)
    view.draw(ui_surface(), info, engine, ("DU", "VOLT"))


# ---------------------------------------------------------------- Statistik
def test_rolling_mean():
    assert rolling_mean([0, 1, 1, 0], 2) == [0.0, 0.5, 1.0, 0.5]
    assert rolling_mean([], 5) == []


def write_training_csv(rows):
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (config.LOG_DIR / "training_champion.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["episode", "phase", "gegner", "ergebnis", "grund", "belohnung", "ticks",
                         "epsilon", "zustaende"])
        writer.writerows(rows)


def test_training_log_is_read_with_phases():
    write_training_csv([[1, "zufall", "zufall", "sieg", "KO", 50, 900, 0.3, 10],
                        [2, "zufall", "zufall", "niederlage", "KO", -20, 900, 0.3, 12],
                        [3, "selbst", "ki_2", "sieg", "PUNKTE", 30, 900, 0.1, 15]])
    log = stats_data.load_training_log()
    assert log.episodes == [1, 2, 3] and log.wins == [1.0, 0.0, 1.0]
    assert log.phases == [(1, "zufall"), (3, "selbst")]


def test_missing_files_give_empty_statistics():
    assert stats_data.load_training_log().empty
    assert stats_data.load_summary() == {}
    assert stats_data.load_live_stats().matches == 0
    assert stats_data.model_overview()["champion"] == (0, 0)
    assert stats_data.favourite_player_action() == (None, 0.0)


def test_models_live_matches_and_player_profile():
    agent = QAgent()
    agent.episodes = 42
    agent.update("s", Action.JAB, 1.0, None)
    agent.save(model_path("champion"))
    from client.ai_player import write_live_log
    write_live_log("champion", "sieg", "KO", (30, 10, 0, 0, 0))
    write_live_log("champion", "niederlage", "PUNKTE", (10, 30, 0, 0, 0))
    predictor = ActionPredictor()
    for action in (Action.JAB, Action.JAB, Action.DUCK):
        predictor.observe(action)
    predictor.save(profile_path())
    assert stats_data.model_overview()["champion"] == (42, 1)
    live = stats_data.load_live_stats()
    assert (live.matches, live.ai_wins, live.player_wins) == (2, 1, 1)
    assert stats_data.favourite_player_action() == (Action.JAB, pytest.approx(2 / 3))


def test_stats_scene_draws_with_data():
    from client.app import App
    from client.scenes.stats_scene import StatsScene
    write_training_csv([[i, "zufall" if i < 50 else "selbst", "x", "sieg" if i % 3 else "niederlage",
                         "KO", i - 50, 900, 0.2, 10] for i in range(1, 201)])
    config.LOG_DIR.joinpath("training_summary.json").write_text(
        json.dumps({"champion": {"siegquote_gegen_bots": {"zufall": 1.0}}}), encoding="utf-8")
    pygame.display.set_mode((320, 180))
    scene = StatsScene(App())
    assert len(scene.win_curve) == 200
    assert scene.summary["siegquote_gegen_bots"] == {"zufall": 1.0}
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d))   # Stufe wechseln
    assert scene.stufe == "anfaenger" and scene.log.empty
    scene.draw_world(pygame.Surface((320, 180)))
    scene.draw_ui(ui_surface())


def test_chart_handles_tiny_and_flat_data():
    font = PixelFont()
    rect = pygame.Rect(16, 60, 300, 80)
    draw_line_chart(ui_surface(), font, rect, [1], [5.0], (0, 10), (255, 255, 255), "T", [0, 10])
    draw_line_chart(ui_surface(), font, rect, [1, 2, 3], [5.0, 5.0, 5.0], (0, 10), (255, 255, 255),
                    "T", [0, 10], [(1, "zufall"), (2, "aggressiv")], phase_labels=True)
