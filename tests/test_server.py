"""Tests für Protokoll, KI-Server, Netzwerk-Fallback und Trainer."""

import asyncio
import csv
import json
import socket
import threading
import time

import pytest

from ai.brain import TickInput
from ai.q_agent import QAgent, model_path
from client.net import AIController, ServerConnection
from server import trainer
from server.server import Session, serve
from shared import config, protocol
from shared.actions import Action
from shared.engine import Engine
from shared.fighter import Phase
from shared.observation import Situation
from tests.conftest import make_engine, press, run


# ---------------------------------------------------------------- Protokoll
def sample_tick(fighting=True) -> TickInput:
    situation = Situation(41.5, 80.0, 55.0, 64.0, 30.0, Phase.ACTIVE, Action.HOOK) if fighting else None
    return TickInput(fighting, True, situation, (12.0, 20.0, 3.0, 1.0, 2.0, 0.0), (Action.JAB,))


def test_tick_message_roundtrip():
    message = protocol.decode(protocol.encode(protocol.tick_message(512, sample_tick())))
    assert message["type"] == "tick" and message["t"] == 512
    assert protocol.tick_input_from_message(message) == sample_tick()


def test_invalid_messages_are_rejected():
    with pytest.raises(protocol.ProtocolError):
        protocol.decode("kein json")
    with pytest.raises(protocol.ProtocolError):
        protocol.decode('{"type": "unbekannt"}')
    with pytest.raises(protocol.ProtocolError):
        protocol.tick_input_from_message({"type": "tick", "fighting": True})


# ------------------------------------------------------- Server-Logik (ohne Netz)
def test_session_needs_hello_first():
    assert Session().handle({"type": "tick"})["type"] == "error"
    assert Session().handle({"type": "hello", "difficulty": "gibtsnicht"})["type"] == "error"


def test_session_plays_and_learns_live():
    session = Session()
    welcome = session.handle(protocol.hello("champion", "testprofil"))
    assert welcome["type"] == "welcome" and welcome["learn_live"] is True
    engine = make_engine()
    replies = []
    for t in range(60):
        tick = TickInput.from_engine(engine, 1, (Action.JAB,) if t == 5 else ())
        reply = session.handle(protocol.decode(protocol.encode(protocol.tick_message(t, tick))))
        replies.append(reply)
        engine.step(Action.NONE, Action(reply["action"]))
    assert all(r["type"] == "action" for r in replies)
    assert replies[-1]["info"]["tactic"] in ("AGGRESSIV", "DEFENSIV", "KONTER", "ERHOLEN")
    saved = session.handle(protocol.end_message("niederlage", "KO", (0, 30, 0, 0, 1, 0)))
    assert saved == {"type": "saved", "episodes": 1, "learned": True}
    assert model_path("champion").exists()                         # Q-Tabelle gespeichert
    assert (config.PROFILE_DIR / "testprofil.json").exists()       # Vorhersage gespeichert
    with (config.LOG_DIR / "live_kaempfe.csv").open(encoding="utf-8") as file:
        assert list(csv.DictReader(file))[0]["ergebnis_ki"] == "niederlage"


def test_session_without_live_learning_keeps_model():
    QAgent(epsilon=0.1).save(model_path("profi"))
    before = model_path("profi").read_text(encoding="utf-8")
    session = Session()
    session.handle(protocol.hello("profi", "x"))
    session.handle(protocol.end_message("sieg", "KO", (30, 0, 0, 0, 0, 0)))
    assert model_path("profi").read_text(encoding="utf-8") == before


# --------------------------------------------------- echter Server im Thread
@pytest.fixture
def running_server():
    """Startet den KI-Server auf einem freien Port in einem Hintergrund-Thread."""
    loop = asyncio.new_event_loop()
    ready, holder = threading.Event(), {}

    async def main():
        holder["stop"] = asyncio.Event()
        started = asyncio.Event()
        task = asyncio.create_task(serve(port=0, ready=started, stop=holder["stop"]))
        await started.wait()
        ready.set()
        await task

    thread = threading.Thread(target=lambda: loop.run_until_complete(main()), daemon=True)
    thread.start()
    assert ready.wait(5)
    yield serve.port
    loop.call_soon_threadsafe(holder["stop"].set)
    thread.join(5)


def wait_for(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def test_game_plays_through_server(running_server):
    controller = AIController("champion", use_server=True, port=running_server)
    assert wait_for(lambda: controller.connection.state == ServerConnection.CONNECTED)
    engine = Engine(intro_ticks=1, break_ticks=0)
    for _ in range(300):
        action = controller.choose_action(engine)
        events = engine.step(Action.STEP_FORWARD, action)
        controller.on_events(events, engine)
    assert controller.mode == "SERVER"
    assert controller.info.tactic                      # Gedanken kommen vom Server
    engine.fighters[1].hp = 0.0
    engine._finish(0, "KO", [])
    controller.end_match(engine)
    assert controller.saved_reply is not None and controller.saved_reply["episodes"] == 1


def test_falls_back_to_offline_without_server():
    with socket.socket() as sock:              # einen sicher freien Port finden
        sock.bind(("localhost", 0))
        free_port = sock.getsockname()[1]
    controller = AIController("profi", use_server=True, port=free_port)
    engine = Engine(intro_ticks=0)
    controller.choose_action(engine)            # Kampf läuft schon -> sofort offline
    assert controller.mode == "OFFLINE"
    run_actions = [controller.choose_action(engine) for _ in range(30)]
    assert all(isinstance(a, Action) for a in run_actions)


def test_switches_offline_when_server_stops_answering(running_server, monkeypatch):
    controller = AIController("profi", use_server=True, port=running_server)
    assert wait_for(lambda: controller.connection.state == ServerConnection.CONNECTED)
    engine = Engine(intro_ticks=0)
    controller.choose_action(engine)
    assert controller.mode == "SERVER"
    monkeypatch.setattr(ServerConnection, "lagging", property(lambda self: True))
    controller.choose_action(engine)
    assert controller.mode == "OFFLINE"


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
