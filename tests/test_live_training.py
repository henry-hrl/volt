"""Tests: Der Champion lernt auf dem Server aus echten Kämpfen (Aufzeichnen, Prüfen, Lernen,
Veröffentlichen, Zurückgehen) und die Spiele schicken Kämpfe bzw. holen den neuen Champion."""

import asyncio
import json
import os
import threading
import time

import pygame
import pytest

from ai.q_agent import QAgent, model_path
from ai.replay import Recorder, decode, encode, replay, verify
from ai.scripted_bots import BOT_TYPES
from client.app import App
from server import live_training
from server.multiplayer_rooms import PartyManager, Player
from shared import config
from shared.actions import Action
from shared.engine import Engine


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    folder = tmp_path / "live_daten"
    monkeypatch.setenv("KI_DATEN", str(folder))
    monkeypatch.setattr(live_training, "REHEARSAL", 1)
    return folder


def bot_match(seed=1) -> dict:
    """Ein kompletter Kampf zweier Bots als Aufzeichnung."""
    engine, recorder = Engine(), Recorder()
    left, right = BOT_TYPES["aggressiv"](seed=seed), BOT_TYPES["reaktiv"](seed=seed + 1)
    while not engine.is_over:
        actions = (left.choose_action(engine, 0), right.choose_action(engine, 1))
        recorder.add(*actions)
        events = engine.step(*actions)
        left.on_events(events, engine)
        right.on_events(events, engine)
    return recorder.record(engine, "ki:champion")


class FakePlayer(Player):
    def __init__(self, name="HENRY"):
        self.sent = []
        super().__init__(self.sent.append)
        self.name = name

    def last(self, kind):
        return next((m for m in reversed(self.sent) if m.get("type") == kind), None)


# ------------------------------------------------------------------ Aufzeichnen und Prüfen
def test_actions_are_stored_compactly():
    actions = [Action.NONE] * 5 + [Action.JAB] + [Action.STEP_FORWARD] * 3
    runs = encode(actions)
    assert len(runs) == 3 and decode(runs) == actions
    for broken in ([[99, 1]], [[0, -1]], [[0, 10**6]]):
        with pytest.raises(ValueError):
            decode(broken)


def test_replay_reproduces_the_fight_and_rejects_fakes():
    record = bot_match()
    left, right = verify(record)                      # gleiches Ergebnis beim Nachspielen
    assert len(left) == record["result"]["ticks"]
    assert len(json.dumps(record)) < 20_000           # klein genug zum Verschicken
    fake = {**record, "result": {**record["result"], "winner": 1 - record["result"]["winner"]}}
    with pytest.raises(ValueError):
        verify(fake)
    with pytest.raises(ValueError):
        verify({**record, "right": record["right"][:-3]})


def test_champion_learns_from_both_boxers():
    left, right = verify(bot_match())
    agent = QAgent(seed=1)
    engine, learned = replay(left, right, agent, reaction_ticks=14)
    assert engine.is_over and learned > 50
    assert agent.episodes == 2 and len(agent.q) > 20  # aus beiden Boxern gelernt


# ------------------------------------------------------------------ Server sammelt Kämpfe
def test_server_records_duels_for_the_training(data_dir):
    manager = PartyManager(seed=1, training=True)
    host, guest = FakePlayer("HENRY"), FakePlayer("MAX")
    manager.handle(host, {"type": "create", "name": "HENRY"})
    manager.handle(guest, {"type": "join", "code": host.last("party")["code"], "name": "MAX"})
    party = next(iter(manager.parties.values()))
    for _ in range(200):
        manager.tick_all()
    party.engine._finish(0, "KO", [])
    manager.tick_all()
    files = list((data_dir / "eingang").glob("*.json"))
    assert len(files) == 1
    record = json.loads(files[0].read_text(encoding="utf-8"))
    assert record["source"] == "duel" and record["result"]["winner"] == 0
    assert len(decode(record["left"])) == party.match.engine.tick_count


def test_no_recording_without_training(data_dir):
    manager = PartyManager(seed=2)
    host, guest = FakePlayer("HENRY"), FakePlayer("MAX")
    manager.handle(host, {"type": "create", "name": "HENRY"})
    manager.handle(guest, {"type": "join", "code": host.last("party")["code"], "name": "MAX"})
    next(iter(manager.parties.values())).engine._finish(0, "KO", [])
    manager.tick_all()
    assert not (data_dir / "eingang").exists()


def test_games_can_send_fights_against_the_ai(data_dir):
    manager = PartyManager(seed=3, training=True)
    player = FakePlayer()
    manager.handle(player, {"type": "match_record", "record": bot_match()})
    assert player.last("match_saved")["ok"]
    manager.handle(player, {"type": "match_record", "record": {**bot_match(), "source": "duel"}})
    assert not player.last("match_saved")["ok"]       # nur Kämpfe gegen die KI dürfen kommen
    for _ in range(6):
        manager.handle(player, {"type": "match_record", "record": bot_match()})
    assert len(list((data_dir / "eingang").glob("*.json"))) == 5   # höchstens 5 pro Verbindung


# ------------------------------------------------------------------ Lern-Prozess
@pytest.fixture
def base_model(tmp_path):
    path = tmp_path / "champion_repo.json"
    QAgent(seed=4).save(path)
    return path


def test_trainer_learns_publishes_and_reverts(data_dir, base_model):
    trainer = live_training.LiveTrainer(base_model)
    info = live_training.champion_info()
    assert info["version"] == 1 and (data_dir / "champion.json").exists()
    assert live_training.submit(bot_match(1)) and live_training.submit(bot_match(2))
    (data_dir / "eingang" / "kaputt.json").write_text("{kein json", encoding="utf-8")
    assert trainer.work() == 3                                      # 2 gelernt, 1 verworfen
    info = live_training.champion_info()
    assert info["learned"] == 2 and info["sources"] == {"ki": 2} and info["rejected"] == 1
    assert info["waiting"] == 0
    assert trainer.check(strength=0.50) == "veroeffentlicht"       # erste Prüfung
    assert live_training.champion_info()["version"] == 2
    published = QAgent.load(data_dir / "champion.json").to_dict()
    trainer.agent.q["nur-im-arbeitsstand"] = {"NONE": 1.0}
    assert trainer.check(strength=0.48) == "veroeffentlicht"       # im Rahmen des Zufalls
    assert trainer.check(strength=0.45) == "behalten"              # etwas schlechter: abwarten
    assert trainer.check(strength=0.30) == "zurueck"               # deutlich schlechter
    assert trainer.agent.to_dict()["q"] == QAgent.load(data_dir / "champion.json").to_dict()["q"]
    status = live_training.get_store().status()
    assert status["strength"] == 0.48 and status["bar"] == 0.5      # echte Stärke vs. Latte
    assert published != QAgent.load(data_dir / "champion.json").to_dict()


def test_trainer_keeps_its_state_and_restarts_with_a_new_repo_model(data_dir, base_model):
    trainer = live_training.LiveTrainer(base_model)
    live_training.submit(bot_match())
    trainer.work()
    trainer.check(strength=0.6)
    again = live_training.LiveTrainer(base_model)                  # Neustart (z. B. Deploy)
    assert again.info["version"] == 2 and again.info["learned"] == 1
    new = QAgent(seed=99)
    new.q["neu-trainiert"] = {"JAB": 1.0}
    new.save(base_model)                                           # neuer Champion gepusht
    fresh = live_training.LiveTrainer(base_model)
    assert fresh.info["version"] == 3 and fresh.info["learned"] == 0


def test_served_champion_falls_back_to_the_repo_model(data_dir):
    QAgent(seed=5).save(model_path("champion"))                    # Modell aus dem Repository
    assert live_training.champion_bytes() == model_path("champion").read_bytes()


# ------------------------------------------------------------------ Spiel
@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    application = App()
    return application


def finish_fight(app, monkeypatch):
    from client import champion_sync
    from client.scenes.fight_scene import FightScene
    sent = []
    monkeypatch.setattr(champion_sync, "share_match", lambda record, *a, **k: sent.append(record))
    fight = FightScene(app)
    fight.engine = Engine(intro_ticks=0, break_ticks=0)
    for _ in range(30):
        fight._step_engine()
    fight.engine._finish(1, "KO", [])
    fight._finish_match()
    fight.ai.close()
    return fight, sent


def test_fight_against_the_ai_is_shared(app, monkeypatch):
    app.share_matches, app.difficulty = True, "profi"
    fight, sent = finish_fight(app, monkeypatch)
    assert len(sent) == 1 and sent[0]["source"] == "ki:profi"
    assert len(decode(sent[0]["left"])) == 30
    app.settings.share_fights = False                              # in den Einstellungen aus
    assert finish_fight(app, monkeypatch)[1] == []


def test_settings_row_switches_sharing(app):
    from client.scenes.settings_scene import SettingsScene
    scene = SettingsScene(app, selected=SettingsScene.ROWS.index("share"))
    assert scene.value_text("share") == "< AN >"
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0))
    assert app.settings.share_fights is False


# ------------------------------------------------------------------ über den echten Server
@pytest.fixture
def training_server(data_dir):
    from server.multiplayer_server import serve
    loop = asyncio.new_event_loop()
    ready, holder = threading.Event(), {}

    async def main():
        holder["stop"] = asyncio.Event()
        started = asyncio.Event()
        task = asyncio.create_task(serve("127.0.0.1", 0, ready=started, stop=holder["stop"], training=True))
        await started.wait()
        ready.set()
        await task

    thread = threading.Thread(target=lambda: loop.run_until_complete(main()), daemon=True)
    thread.start()
    assert ready.wait(5)
    yield f"127.0.0.1:{serve.port}"
    loop.call_soon_threadsafe(holder["stop"].set)
    thread.join(5)


def test_game_shares_a_fight_over_the_network(training_server, data_dir):
    from client.champion_sync import _send
    assert _send(bot_match(), training_server)
    assert len(list((data_dir / "eingang").glob("*.json"))) == 1


def test_exe_downloads_a_newer_champion(training_server, data_dir, base_model):
    from client.champion_sync import ChampionSync, local_version
    trainer = live_training.LiveTrainer(base_model)
    trainer.agent.q["vom-server"] = {"NONE": 2.0}
    trainer.check(strength=0.7)                                    # Version 2 veröffentlicht
    sync = ChampionSync(training_server, start=False)
    sync.run()
    assert sync.updated and sync.version == 2 == local_version()
    assert "vom-server" in QAgent.load(model_path("champion")).q
    again = ChampionSync(training_server, start=False)
    again.run()
    assert not again.updated                                       # schon aktuell


def test_website_shows_the_champion_training():
    from server.website import render_page
    page = render_page()
    assert 'id="champion-area"' in page and "showChampion" in page
    stats = PartyManager(training=True).live_stats()
    assert stats["champion"]["training"] is True


# ------------------------------------------------------------------ gemeinsamer Speicher (Datenbank)
from server.champion_store import describe, parse_url, sqlite_store  # noqa: E402


def test_database_url_is_parsed_without_leaking_the_password():
    data = parse_url("jdbc:mysql://nutzer:ge%5Eheim%21%2Bx@db0.example.org:3306/s1_champion")
    assert data == {"host": "db0.example.org", "port": 3306, "user": "nutzer", "password": "ge^heim!+x",
                    "database": "s1_champion"}
    assert "ge^heim" not in describe("mysql://nutzer:ge%5Eheim@db0.example.org/x")
    with pytest.raises(ValueError):
        parse_url("http://irgendwas")


def test_url_comes_from_environment_or_local_file(tmp_path, monkeypatch):
    from server import champion_store
    assert champion_store.database_url() == ""              # in Tests: keine echte Datenbank
    champion_store.DB_FILE.write_text("# Kommentar\nmysql://a:b@h/d\n", encoding="utf-8")
    assert champion_store.database_url() == "mysql://a:b@h/d"
    monkeypatch.setenv("CHAMPION_DB", "mysql://x:y@z/w")
    assert champion_store.database_url() == "mysql://x:y@z/w"


def test_sql_store_versions_status_and_fights(tmp_path):
    store = sqlite_store(tmp_path / "champion.db")
    assert store.status() == {} and store.model() is None
    assert store.publish('{"q": {}}', {"strength": 0.5}, "repository") == 1
    assert store.publish('{"q": {"a": {}}}', {"strength": 0.6}, "lokal") == 2
    assert store.status()["version"] == 2 and store.status()["source"] == "lokal"
    assert store.model() == '{"q": {"a": {}}}' and store.model(1) == '{"q": {}}'
    assert store.add_fight(bot_match(1)) and store.add_fight(bot_match(2))
    assert store.waiting() == 2
    fights = store.fights(10)
    store.done([fights[0][0]])
    assert store.waiting() == 1 and len(store.fights(10)) == 1
    sqlite_store(tmp_path / "champion.db")                  # Tabellen nochmal anlegen: kein Fehler


def test_server_and_local_training_share_the_champion(tmp_path, base_model):
    store = sqlite_store(tmp_path / "champion.db")
    server = live_training.LiveTrainer(base_model, store=store)
    assert server.version == 1 and store.status()["source"] == "repository"
    server.check(strength=0.6)                                       # Server veröffentlicht V2
    # Lokales Training holt den gemeinsamen Champion, trainiert und legt ihn ab
    local = live_training.load_for_training(store)
    assert local.to_dict()["q"] == server.agent.to_dict()["q"]
    local.q["lokal-gelernt"] = {"JAB": 3.0}
    message = live_training.publish_local(local, store, strength=0.62)
    assert "Version 3" in message and store.status()["source"] == "lokal"
    assert "schlechter" not in message
    worse = live_training.publish_local(local, store, strength=0.40)
    assert "NICHT" in worse and store.status()["version"] == 3       # schlechter: nicht abgelegt
    # Der Server übernimmt die neuere Version beim nächsten Durchgang
    store.add_fight(bot_match(3))
    assert server.work() == 1
    assert server.version == 3 and "lokal-gelernt" in server.agent.q
    assert store.status()["learned"] == 1 and store.status()["sources"] == {"ki": 1}
    # Ein Neustart (z. B. Deploy) macht mit dem Stand aus der Datenbank weiter
    again = live_training.LiveTrainer(base_model, store=store)
    assert again.version == 3 and "lokal-gelernt" in again.agent.q


def test_without_database_local_training_changes_nothing():
    assert live_training.load_for_training() is None
    assert live_training.publish_local(QAgent(seed=1)) == ""


# ------------------------------------------------------------------ Messung und Nachlernen
def test_strength_measurement_is_reproducible():
    from server.trainer import check_strength
    agent = QAgent(seed=3)
    first = check_strength(agent, 14, matches=2)
    agent.rng.random()                                               # Zufall läuft weiter ...
    assert check_strength(agent, 14, matches=2) == first             # ... Messung bleibt gleich


def test_old_lucky_bar_is_measured_again(tmp_path, base_model, monkeypatch):
    from server import trainer as trainer_module
    store = sqlite_store(tmp_path / "champion.db")
    store.publish(json.dumps(QAgent(seed=2).to_dict()), {"strength": 0.84}, "lokal")   # alter Glückswert
    monkeypatch.setattr(trainer_module, "check_strength", lambda agent, reaction, matches=0: 0.61)
    server = live_training.LiveTrainer(base_model, store=store)
    status = store.status()
    assert status["strength"] == 0.61 and status["bar"] == 0.61 and status["measure"] == 2
    assert server.check(strength=0.60) == "veroeffentlicht"          # jetzt wieder erreichbar


def test_local_training_learns_the_recorded_fights(tmp_path, base_model):
    store = sqlite_store(tmp_path / "champion.db")
    server = live_training.LiveTrainer(base_model, store=store)
    for seed in (1, 2, 3):
        store.add_fight(bot_match(seed))
    server.work()                                                    # Server lernt sie ...
    assert store.status().get("fights_until", 0) == 0                # ... hat aber nichts veröffentlicht
    agent = live_training.load_for_training(store)
    before = json.dumps(agent.to_dict()["q"], sort_keys=True)
    count, until = live_training.learn_recorded_fights(agent, store)
    assert count == 3 and until == 3
    assert json.dumps(agent.to_dict()["q"], sort_keys=True) != before
    live_training.publish_local(agent, store, strength=0.9, fights_until=until)
    assert store.status()["fights_until"] == 3
    assert live_training.learn_recorded_fights(agent, store) == (0, 3)   # nichts doppelt


def test_server_relearns_fights_after_adopting_a_local_version(tmp_path, base_model):
    store = sqlite_store(tmp_path / "champion.db")
    server = live_training.LiveTrainer(base_model, store=store)
    store.add_fight(bot_match(4))
    server.work()                                                    # gelernt, nicht veröffentlicht
    live_training.publish_local(QAgent(seed=7), store, strength=0.9) # lokal: ohne diesen Kampf
    server.work()
    assert server.version == 2 and server.max_fight == 1             # Kampf wieder nachgelernt


# ------------------------------------------------------------------ gegen Lags
class Busy:
    """Ersatz für multiprocessing.Value: Zahl der laufenden Kämpfe."""

    def __init__(self, value=0):
        self.value = value


def test_training_pauses_while_people_fight(tmp_path, base_model):
    store = sqlite_store(tmp_path / "champion.db")
    busy = Busy(1)
    trainer = live_training.LiveTrainer(base_model, store=store, busy=busy)
    store.add_fight(bot_match(1))
    assert trainer.work() == 0 and store.waiting() == 1          # es wird gekämpft: nichts tun
    assert trainer.check() == "spaeter"                          # auch keine Prüfung
    busy.value = 0
    assert trainer.work() == 1 and store.waiting() == 0          # danach geht es weiter


def test_website_never_waits_for_the_database(tmp_path, monkeypatch):
    class SlowStore(live_training.FileStore):
        def status(self):
            time.sleep(0.5)                                        # z. B. Datenbank weit weg
            return {"version": 3, "learned": 9}

    slow = SlowStore(tmp_path / "x")
    monkeypatch.setattr(live_training, "get_store", lambda: slow)
    monkeypatch.setattr(live_training, "_refresher", {"running": False})
    monkeypatch.setattr(live_training, "_info", (0.0, {}))
    live_training.start_info_refresher(interval=0.1)
    started = time.perf_counter()
    for _ in range(20):
        live_training.champion_info()                             # wie die Webseite jede Sekunde
    assert time.perf_counter() - started < 0.05                    # nie auf die Datenbank warten
    deadline = time.time() + 5
    while live_training.champion_info().get("version") != 3 and time.time() < deadline:
        time.sleep(0.05)
    assert live_training.champion_info()["version"] == 3           # im Hintergrund nachgeladen
    live_training._refresher["running"] = False                    # Hintergrund-Thread beenden
    time.sleep(0.6)


def test_ping_and_running_matches_and_timing():
    from server.multiplayer_rooms import TickTiming
    manager = PartyManager(seed=7)
    player = FakePlayer()
    manager.handle(player, {"type": "ping", "t": 12.5})
    assert player.last("pong") == {"type": "pong", "t": 12.5}
    assert manager.running_matches() == 0
    host, guest = FakePlayer("A"), FakePlayer("B")
    manager.handle(host, {"type": "create", "name": "A"})
    manager.handle(guest, {"type": "join", "code": host.last("party")["code"], "name": "B"})
    assert manager.running_matches() == 1
    timing = TickTiming()
    timing.started -= TickTiming.WINDOW                             # Fenster ist um
    timing.record(0.12, 0.004)
    assert timing.last["late_max_ms"] == 120.0 and timing.last["work_max_ms"] == 4.0
    assert "server_timing" in manager.live_stats()
