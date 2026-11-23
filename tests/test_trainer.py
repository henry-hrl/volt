"""Tests für Volt im Spiel (AIPlayer) und für das Training (server/trainer.py)."""

import csv
import json

from ai.q_agent import QAgent, model_path
from client.ai_player import AIPlayer
from server import trainer
from shared import config
from shared.actions import Action
from tests.conftest import make_engine


# ------------------------------------------------------------------- Volt im Spiel
def test_ai_plays_in_the_game_and_saves_after_the_fight():
    ai = AIPlayer("champion")
    engine = make_engine(distance=40)
    for _ in range(120):
        action = ai.choose_action(engine)
        assert isinstance(action, Action)
        events = engine.step(Action.JAB, action)
        ai.on_events(events, engine)
    engine._finish(0, "KO", [])
    ai.end_match(engine)
    assert model_path("champion").exists()                     # Champion lernt live mit
    rows = list(csv.DictReader((config.LOG_DIR / "live_kaempfe.csv").open(encoding="utf-8")))
    assert rows[-1]["stufe"] == "champion" and rows[-1]["ergebnis_ki"] == "niederlage"
    ai.end_match(engine)                                       # zweimal: nur einmal gespeichert
    assert len(list(csv.DictReader((config.LOG_DIR / "live_kaempfe.csv").open(encoding="utf-8")))) == 1


def test_smoke_test_saves_nothing():
    ai = AIPlayer("profi")
    engine = make_engine()
    engine._finish(1, "KO", [])
    ai.end_match(engine, save=False)
    assert not (config.LOG_DIR / "live_kaempfe.csv").exists()
    assert not model_path("profi").exists()


def test_only_the_champion_learns_live():
    ai = AIPlayer("anfaenger")
    engine = make_engine()
    engine._finish(1, "KO", [])
    ai.end_match(engine)
    assert not model_path("anfaenger").exists()               # Anfänger lernt nicht live
    assert (config.LOG_DIR / "live_kaempfe.csv").exists()


# ------------------------------------------------------------------- Trainer
def test_curriculum_phases_add_up():
    phases = trainer.build_phases("profi", 1000, continue_training=False)
    assert [p.name for p in phases] == ["zufall", "aggressiv", "defensiv", "dauerfeuer", "ducker"]
    assert sum(p.episodes for p in phases) == 1000
    champion = trainer.build_phases("champion", 1000, continue_training=False)
    assert [p.name for p in champion] == ["zufall", "aggressiv", "adaptiv"]
    assert sum(p.episodes for p in champion) == 1000
    assert [p.name for p in trainer.build_phases("champion", 50, True)] == ["adaptiv"]
    assert [p.name for p in trainer.build_phases("anfaenger", 50, True)] == ["gemischt"]
    assert trainer.plan_bots("anfaenger") == ["zufall", "aggressiv"]


def test_each_difficulty_is_trained_on_its_own(monkeypatch):
    monkeypatch.setattr(trainer, "PRINT_EVERY", 10)
    summary = trainer.train("anfaenger", 6, eval_matches=1)
    assert model_path("anfaenger").exists()
    assert not model_path("champion").exists()          # andere Stufen bleiben unberührt
    assert json.loads(model_path("anfaenger").read_text(encoding="utf-8"))["epsilon"] == 0.30
    assert summary["reaktionszeit"] == config.DIFFICULTIES["anfaenger"]["reaction_ticks"]
    assert len(trainer.read_log("anfaenger")) == 6
    assert trainer.curve_path("anfaenger").exists()
    trainer.train("anfaenger", 3, continue_training=True, eval_matches=1, plot=False)
    assert QAgent.load(model_path("anfaenger")).episodes == 9
    assert len(trainer.read_log("anfaenger")) == 9      # Weitertrainieren hängt an


def test_champion_training_is_adaptive_and_keeps_the_best(monkeypatch):
    monkeypatch.setattr(trainer, "PRINT_EVERY", 10)
    monkeypatch.setattr(trainer, "BEST_CHECK_EVERY", 8)
    monkeypatch.setattr(trainer, "BEST_CHECK_MATCHES", 1)
    strengths = iter([0.9, 0.2, 0.1])          # erster Stand (nach 8 Kämpfen) ist der beste
    monkeypatch.setattr(trainer, "check_strength", lambda agent, reaction: next(strengths))
    trainer.train("champion", 16, eval_matches=1, plot=False)
    rows = trainer.read_log("champion")
    assert len(rows) == 16 and rows[-1]["phase"] == "adaptiv"
    assert QAgent.load(model_path("champion")).episodes == 8      # bester Zwischenstand behalten
    # Weitertrainieren: ist der Ausgangsstand besser als alles Neue, bleibt er
    strengths = iter([0.95, 0.3, 0.2])
    monkeypatch.setattr(trainer, "check_strength", lambda agent, reaction: next(strengths))
    trainer.train("champion", 16, continue_training=True, eval_matches=1, plot=False)
    assert QAgent.load(model_path("champion")).episodes == 8
    summaries = json.loads(trainer.summary_path().read_text(encoding="utf-8"))
    assert "champion" in summaries
