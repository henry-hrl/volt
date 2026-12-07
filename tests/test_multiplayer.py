"""Tests für den Mehrspieler-Modus: Protokoll, Party-Logik, echter Server, Bildschirme."""

import asyncio
import json
import os
import socket
import threading
import time

import pygame
import pytest

from client.app import App
from client.multiplayer import MultiplayerClient
from client.scenes.online_scenes import (JoinScene, LobbyScene, MultiplayerMenuScene,
                                         OnlineFightScene, OnlineResultScene, ServerAddressScene)
from server.multiplayer_server import Party, PartyManager, Player, serve
from shared import config, netplay
from shared.actions import Action
from shared.engine import Engine, MatchPhase
from shared.fighter import FighterState
from tests.conftest import make_engine, press, run


# ------------------------------------------------------------------ Protokoll
def test_snapshot_roundtrip_copies_the_whole_fight():
    engine = make_engine(distance=40)
    events = press(engine, Action.JAB, Action.BLOCK)
    events += run(engine, Action.NONE, Action.BLOCK, ticks=7)
    message = json.loads(json.dumps(netplay.snapshot(engine, events)))   # wie über das Netz
    mirror = Engine()
    received = netplay.apply_snapshot(mirror, message)
    for original, copy in zip(engine.fighters, mirror.fighters):
        assert (copy.x, copy.hp, copy.stamina) == (round(original.x, 2), round(original.hp, 2),
                                                   round(original.stamina, 2))
        assert copy.state is original.state and copy.phase is original.phase
        assert copy.can_act == original.can_act and copy.state_timer == original.state_timer
    assert mirror.round == engine.round and mirror.phase is engine.phase
    assert [e.kind for e in received] == [e.kind for e in events]


def test_final_snapshot_carries_the_statistics():
    engine = make_engine(distance=40)
    engine.fighters[1].hp = 2.0
    press(engine, Action.JAB)
    events = run(engine, ticks=10)
    mirror = Engine()
    netplay.apply_snapshot(mirror, netplay.snapshot(engine, events))
    assert mirror.is_over and mirror.winner == 0 and mirror.result_reason == "KO"
    assert mirror.fighters[0].stats.punches_landed == 1


def test_parse_address():
    assert netplay.parse_address("192.168.1.20:9000", 8766) == ("192.168.1.20", 9000)
    assert netplay.parse_address(" Mein-PC ", 8766) == ("mein-pc", 8766)
    assert netplay.parse_address("ws://boxen.example.org:8766/", 1) == ("boxen.example.org", 8766)
    for bad in ("", ":8766", "host:abc", "host:99999"):
        with pytest.raises(ValueError):
            netplay.parse_address(bad, 8766)


# --------------------------------------------------------- Party-Logik (ohne Netz)
class FakePlayer(Player):
    def __init__(self):
        self.sent = []
        super().__init__(self.sent.append)

    def last(self, kind):
        return [m for m in self.sent if m["type"] == kind][-1]


def party_of_two(manager):
    host, guest = FakePlayer(), FakePlayer()
    manager.handle(host, {"type": "create"})
    manager.handle(guest, {"type": "join", "code": host.last("party")["code"]})
    return host, guest


def test_create_gives_a_four_digit_code():
    manager = PartyManager(seed=1)
    host = FakePlayer()
    manager.handle(host, {"type": "create"})
    party = host.last("party")
    assert len(party["code"]) == 4 and party["code"].isdigit() and party["role"] == 0
    assert party["code"] in manager.parties


def test_codes_are_unique():
    manager = PartyManager(seed=1)
    codes = set()
    for _ in range(150):
        player = FakePlayer()
        manager.handle(player, {"type": "create"})
        codes.add(player.last("party")["code"])
    assert len(codes) == 150


def test_join_starts_the_match_for_both():
    manager = PartyManager(seed=2)
    host, guest = party_of_two(manager)
    assert guest.last("party")["role"] == 1
    assert host.last("start")["role"] == 0 and guest.last("start")["role"] == 1


def test_join_errors():
    manager = PartyManager(seed=3)
    lonely = FakePlayer()
    manager.handle(lonely, {"type": "join", "code": "0000"})
    assert lonely.last("error")["message"] == "Party nicht gefunden"
    host, guest = party_of_two(manager)
    third = FakePlayer()
    manager.handle(third, {"type": "join", "code": host.last("party")["code"]})
    assert third.last("error")["message"] == "Party ist schon voll"
    manager.handle(third, {"type": "quatsch"})
    assert third.last("error")["message"] == "Unbekannte Nachricht"


def test_server_runs_the_fight_from_key_presses():
    manager = PartyManager(seed=4)
    host, guest = party_of_two(manager)
    party = manager.parties[host.last("party")["code"]]
    for _ in range(config.INTRO_TICKS):
        manager.tick_all()
    assert party.engine.phase is MatchPhase.FIGHTING
    manager.handle(host, {"type": "press", "action": "JAB"})
    manager.handle(guest, {"type": "press", "action": "BLOCK"})
    manager.tick_all()
    assert party.engine.fighters[0].state is FighterState.JAB_STARTUP
    assert party.engine.fighters[1].state is FighterState.BLOCK
    for _ in range(config.SNAPSHOT_EVERY - 1):                    # Zustand geht alle N Ticks raus
        manager.tick_all()
    assert host.last("state")["f"][0][3] == "JAB_STARTUP"      # beide bekommen denselben Zustand
    assert host.last("state") == guest.last("state")
    manager.handle(guest, {"type": "release", "action": "BLOCK"})
    manager.tick_all()
    assert party.engine.fighters[1].state is FighterState.IDLE
    manager.handle(host, {"type": "press", "action": "FLIEGEN"})   # Unsinn wird ignoriert
    manager.tick_all()


def test_rematch_needs_both_players():
    manager = PartyManager(seed=5)
    host, guest = party_of_two(manager)
    party = manager.parties[host.last("party")["code"]]
    party.engine._finish(0, "KO", [])
    manager.tick_all()                       # letzter Zustand geht raus
    assert "stats" in host.last("state")
    first_engine = party.engine
    manager.handle(host, {"type": "rematch"})
    assert guest.last("rematch_request") and party.engine is first_engine
    manager.handle(guest, {"type": "rematch"})
    assert party.engine is not first_engine and not party.engine.is_over
    assert len([m for m in host.sent if m["type"] == "start"]) == 2


def test_leaving_tells_the_other_player_and_removes_the_party():
    manager = PartyManager(seed=6)
    host, guest = party_of_two(manager)
    manager.disconnect(guest)
    assert host.last("opponent_left")
    assert manager.parties == {} and host.party is None


def test_waiting_party_expires(monkeypatch):
    manager = PartyManager(seed=7)
    host = FakePlayer()
    manager.handle(host, {"type": "create"})
    monkeypatch.setattr(config, "MULTIPLAYER_WAIT_SECONDS", -1)
    manager.tick_all()
    assert manager.parties == {} and host.last("error")


# ------------------------------------------------------ echter Server im Thread
@pytest.fixture
def server_address():
    loop = asyncio.new_event_loop()
    ready, holder = threading.Event(), {}

    async def main():
        holder["stop"] = asyncio.Event()
        started = asyncio.Event()
        task = asyncio.create_task(serve("127.0.0.1", 0, ready=started, stop=holder["stop"]))
        await started.wait()
        ready.set()
        await task

    thread = threading.Thread(target=lambda: loop.run_until_complete(main()), daemon=True)
    thread.start()
    assert ready.wait(5)
    yield f"127.0.0.1:{serve.port}"
    loop.call_soon_threadsafe(holder["stop"].set)
    thread.join(5)


def wait_for_message(client, kind, seconds=5.0):
    """Wartet auf eine Nachricht dieser Art. Andere Nachrichten bleiben für später liegen."""
    backlog = client.__dict__.setdefault("backlog", [])
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        backlog.extend(client.poll())
        for index, message in enumerate(backlog):
            if message["type"] == kind:
                del backlog[:index + 1]
                return message
        time.sleep(0.01)
    raise AssertionError(f"Keine '{kind}'-Nachricht bekommen (Zustand {client.state}, {client.error})")


def test_two_games_fight_over_the_network(server_address):
    host, guest = MultiplayerClient(server_address), MultiplayerClient(server_address)
    host.send({"type": "create"})
    code = wait_for_message(host, "party")["code"]
    guest.send({"type": "join", "code": code})
    assert wait_for_message(guest, "party")["role"] == 1
    assert wait_for_message(host, "start")["role"] == 0
    assert wait_for_message(guest, "start")["role"] == 1
    first = wait_for_message(host, "state")
    time.sleep(0.3)                                    # der Server tickt von alleine weiter
    later = [m for m in host.backlog + host.poll() if m["type"] == "state"][-1]
    assert later["t"] > first["t"] + 5
    host.backlog.clear()
    guest.close()
    assert wait_for_message(host, "opponent_left")
    host.close()


def test_unreachable_server_is_reported():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    client = MultiplayerClient(f"127.0.0.1:{port}")
    client.thread.join(10)
    assert client.state == MultiplayerClient.FAILED and client.error


# ----------------------------------------------------------------- Bildschirme
class FakeClient:
    """Ersatz für die Netzwerkverbindung: Nachrichten werden nur gemerkt."""

    state = MultiplayerClient.CONNECTED
    error = ""

    def __init__(self):
        self.sent, self.inbox, self.closed = [], [], False

    def send(self, message):
        self.sent.append(message)

    def poll(self):
        messages, self.inbox = self.inbox, []
        return messages

    def close(self):
        self.closed = True


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    application = App()
    return application


def key(scene, k, unicode=""):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, unicode=unicode))


def render(scene, ticks=3):
    world = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT))
    ui = pygame.Surface((640, 360), pygame.SRCALPHA)
    for _ in range(ticks):
        scene.update()
        scene.draw_world(world)
        scene.draw_ui(ui)
        scene.draw_screen(pygame.Surface((1280, 720)))


def test_title_leads_to_multiplayer_menu(app):
    from client.scenes.menus import TitleScene
    from client.scenes.online_scenes import NameScene
    title = TitleScene(app)
    key(title, pygame.K_DOWN)
    key(title, pygame.K_RETURN)
    assert isinstance(title.next_scene, NameScene) and title.next_scene.first   # erst der Name
    app.settings.account_token = "abc"                                          # Konto vorhanden
    title = TitleScene(app)
    key(title, pygame.K_DOWN)
    key(title, pygame.K_RETURN)
    assert isinstance(title.next_scene, MultiplayerMenuScene)
    render(title.next_scene)


def test_code_entry_accepts_only_four_digits(app):
    scene = JoinScene(app, client=FakeClient())
    for char in "4a8217":
        key(scene, pygame.K_UNKNOWN, unicode=char)
    assert scene.code == "4821"
    key(scene, pygame.K_BACKSPACE)
    assert scene.code == "482"
    key(scene, pygame.K_RETURN)
    assert scene.next_scene is None            # zu kurz: noch kein Beitritt
    render(scene)


class FakeCheck:
    """Ersatz für die Server-Prüfung: Ergebnis wird vom Test vorgegeben."""

    result = (True, "Server gefunden")

    def __init__(self, address):
        self.address, self.done, self.ok, self.message = address, False, False, ""

    def update(self):
        self.done = True
        self.ok, self.message = self.result

    def cancel(self):
        self.done, self.ok, self.message = True, False, "Prüfung abgebrochen"


def typed(scene, text):
    for char in text:
        key(scene, pygame.K_UNKNOWN, unicode=char)


def test_server_address_is_saved_only_after_a_successful_check(app):
    scene = ServerAddressScene(app, check_factory=FakeCheck)
    key(scene, pygame.K_DELETE)                      # Feld leeren
    typed(scene, "192.168.1.20:9000")
    key(scene, pygame.K_RETURN)
    assert scene.check is not None                   # Prüfung läuft, noch nichts gespeichert
    assert app.settings.multiplayer_server != "192.168.1.20:9000"
    render(scene)
    assert app.settings.multiplayer_server == "192.168.1.20:9000"
    assert config.MULTIPLAYER_SERVER == "192.168.1.20:9000"
    assert json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))["multiplayer_server"] \
        == "192.168.1.20:9000"
    from client.scenes.settings_scene import SettingsScene
    assert isinstance(scene.next_scene, SettingsScene)            # zurück in die Einstellungen
    assert scene.next_scene.notice == "SERVER GEFUNDEN"
    assert SettingsScene.ROWS[scene.next_scene.selected] == "server"
    render(scene.next_scene)


def test_server_address_is_not_saved_when_the_check_fails(app, monkeypatch):
    monkeypatch.setattr(FakeCheck, "result", (False, "Server nicht erreichbar"))
    before = app.settings.multiplayer_server
    scene = ServerAddressScene(app, check_factory=FakeCheck)
    key(scene, pygame.K_DELETE)
    typed(scene, "falsch.example.org")
    key(scene, pygame.K_RETURN)
    render(scene)
    assert scene.error == "SERVER NICHT ERREICHBAR" and scene.next_scene is None
    assert app.settings.multiplayer_server == before and not config.SETTINGS_FILE.exists()
    scene.text = "host:abc"                           # formal ungültig: gar keine Prüfung
    key(scene, pygame.K_RETURN)
    assert scene.check is None and "UNGÜLTIGE ADRESSE" in scene.error


def test_check_can_be_cancelled(app):
    scene = ServerAddressScene(app, check_factory=FakeCheck)
    key(scene, pygame.K_RETURN)
    key(scene, pygame.K_ESCAPE)
    assert scene.check is None and scene.error == "PRÜFUNG ABGEBROCHEN" and scene.next_scene is None


# ------------------------------------------------------------- Zwischenablage
@pytest.fixture
def fake_clipboard(monkeypatch):
    from client import clipboard
    box = {"text": ""}
    monkeypatch.setattr(clipboard, "get_text", lambda: box["text"])
    monkeypatch.setattr(clipboard, "set_text", lambda text: box.update(text=text) or True)
    return box


def ctrl(scene, k):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, unicode="", mod=pygame.KMOD_LCTRL))


def test_paste_and_copy_in_the_address_field(app, fake_clipboard):
    scene = ServerAddressScene(app, check_factory=FakeCheck)
    key(scene, pygame.K_DELETE)
    fake_clipboard["text"] = "  https://Volt-Test.hostedbyfps.com/ \n"
    ctrl(scene, pygame.K_v)
    assert scene.text == "https://volt-test.hostedbyfps.com/"      # Leerzeichen weg, klein geschrieben
    ctrl(scene, pygame.K_c)
    assert fake_clipboard["text"] == "https://volt-test.hostedbyfps.com/"
    ctrl(scene, pygame.K_x)                                      # ausschneiden
    assert scene.text == ""
    fake_clipboard["text"] = "!!!"
    ctrl(scene, pygame.K_v)
    assert scene.text == "" and "KEINE ADRESSE" in scene.info
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, unicode="\x16",
                                          mod=pygame.KMOD_LCTRL))
    assert scene.text == ""                                      # Strg+V tippt kein "v"
    render(scene)


def test_paste_code_and_copy_party_code(app, fake_clipboard):
    join = JoinScene(app, client=FakeClient())
    fake_clipboard["text"] = "Code: 48 21 (komm rein)"
    ctrl(join, pygame.K_v)
    assert join.code == "4821"
    client = FakeClient()
    lobby = LobbyScene(app, client=client)
    client.inbox.append({"type": "party", "code": "0920", "role": 0})
    lobby.update()
    ctrl(lobby, pygame.K_c)
    assert fake_clipboard["text"] == "0920" and lobby.copied_ticks > 0
    render(lobby)


def test_real_clipboard_roundtrip(app):
    from client import clipboard
    before = clipboard.get_text()
    if not clipboard.set_text("ki-im-ring-test"):
        pytest.skip("keine Zwischenablage verfügbar (z. B. ohne Fenster)")
    try:
        assert clipboard.get_text() == "ki-im-ring-test"
    finally:
        clipboard.set_text(before)


# --------------------------------------------------------------- Server-Prüfung
def run_check(check, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not check.done and time.monotonic() < deadline:
        check.update()
        time.sleep(0.01)
    return check


def test_check_accepts_a_real_server(server_address):
    from client.multiplayer import ServerCheck
    check = run_check(ServerCheck(server_address))
    assert check.done and check.ok and check.message == "Server gefunden"


def test_check_rejects_an_unreachable_address():
    from client.multiplayer import ServerCheck
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    check = run_check(ServerCheck(f"127.0.0.1:{port}"))
    assert check.done and not check.ok and check.message == "Server nicht erreichbar"


def test_check_rejects_something_that_is_not_our_server():
    from client.multiplayer import ServerCheck
    client = FakeClient()
    client.inbox.append({"type": "welcome", "game": "ein-anderes-spiel", "version": 1})
    check = ServerCheck("irgendwo", client=client)
    check.update()
    assert check.done and not check.ok and "kein KI-im-Ring-Server" in check.message and client.closed
    wrong_version = FakeClient()
    wrong_version.inbox.append({"type": "welcome", "game": netplay.GAME_ID, "version": 99})
    check = ServerCheck("irgendwo", client=wrong_version)
    check.update()
    assert not check.ok and "Versionen" in check.message


def test_check_accepts_an_older_server_without_hello():
    from client.multiplayer import ServerCheck
    client = FakeClient()
    client.inbox.append({"type": "error", "message": "Unbekannte Nachricht"})
    check = ServerCheck("alt", client=client)
    check.update()
    assert check.ok and "ältere Version" in check.message
    assert client.sent == [{"type": "hello"}]


def test_server_answers_hello():
    manager = PartyManager(seed=9)
    player = FakePlayer()
    manager.handle(player, {"type": "hello"})
    assert player.last("welcome") == {"type": "welcome", "game": netplay.GAME_ID,
                                      "version": netplay.PROTOCOL_VERSION, "parties": 0}


def test_lobby_shows_code_then_starts_the_fight(app):
    client = FakeClient()
    lobby = LobbyScene(app, client=client)
    assert client.sent == [{"type": "create", "name": "SPIELER"}]
    client.inbox.append({"type": "party", "code": "4821", "role": 0})
    render(lobby)
    assert lobby.code == "4821" and lobby.in_party
    client.inbox.append({"type": "start", "role": 0})
    lobby.update()
    assert isinstance(lobby.next_scene, OnlineFightScene)


def test_lobby_reports_errors_and_goes_back(app):
    client = FakeClient()
    lobby = LobbyScene(app, code="1234", client=client)
    assert client.sent == [{"type": "join", "code": "1234", "name": "SPIELER"}]
    client.inbox.append({"type": "error", "message": "Party nicht gefunden"})
    render(lobby)
    assert lobby.error == "PARTY NICHT GEFUNDEN"
    key(lobby, pygame.K_RETURN)
    assert isinstance(lobby.next_scene, MultiplayerMenuScene) and client.closed


def test_online_fight_sends_keys_and_shows_server_state(app):
    client = FakeClient()
    fight = OnlineFightScene(app, client, role=1, code="4821")
    assert fight.names == ("GEGNER", "DU")
    key(fight, pygame.K_j)
    key(fight, pygame.K_a)        # rechter Spieler: A (nach links) = auf den Gegner zu = VOR
    fight.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_a))
    assert client.sent == [{"type": "press", "action": "JAB"},
                           {"type": "press", "action": "STEP_FORWARD"},
                           {"type": "release", "action": "STEP_FORWARD"}]
    server_engine = make_engine(distance=40)
    events = press(server_engine, Action.NONE, Action.JAB)
    client.inbox.append(netplay.snapshot(server_engine, events))
    render(fight)
    assert fight.engine.fighters[1].state is FighterState.JAB_STARTUP
    assert fight.status_text == "ONLINE - PARTY 4821"


def test_online_fight_ends_in_result_with_rematch(app):
    client = FakeClient()
    fight = OnlineFightScene(app, client, role=0, code="4821")
    server_engine = make_engine(distance=40)
    server_engine.fighters[1].hp = 0.0
    server_engine._finish(0, "KO", [])
    client.inbox.append(netplay.snapshot(server_engine, []))
    for _ in range(config.KO_SCENE_DELAY_TICKS + 1):
        fight.update()
    result = fight.next_scene
    assert isinstance(result, OnlineResultScene) and result.headline()[0] == "SIEG!"
    render(result)
    key(result, pygame.K_RETURN)                     # Revanche anfragen
    assert client.sent[-1] == {"type": "rematch"} and result.waiting
    client.inbox.append({"type": "start", "role": 0})
    result.update()
    assert isinstance(result.next_scene, OnlineFightScene)


def test_opponent_leaving_returns_to_the_menu(app):
    client = FakeClient()
    fight = OnlineFightScene(app, client, role=0, code="4821")
    client.inbox.append({"type": "opponent_left"})
    render(fight)
    assert "VERLASSEN" in fight.notice
    for _ in range(300):
        fight.update()
    assert isinstance(fight.next_scene, MultiplayerMenuScene) and client.closed


# ------------------------------------------------------------------ Revanche
def finished_fight(app, client) -> OnlineFightScene:
    """Ein Online-Kampf, dessen letzter Zustand (K.O.) gerade angekommen ist."""
    fight = OnlineFightScene(app, client, role=0, code="4821")
    server_engine = make_engine(distance=40)
    server_engine.fighters[1].hp = 0.0
    server_engine._finish(0, "KO", [])
    client.inbox.append(netplay.snapshot(server_engine, []))
    fight.update()
    assert fight.engine.is_over
    return fight


def test_last_state_of_a_fight_is_never_skipped():
    """Hängt ein Spiel hinterher, darf der Server Zwischenstände weglassen – den letzten nicht,
    sonst käme das Spiel nie zum Ergebnis und könnte keine Revanche wählen."""
    engine = make_engine()
    assert netplay.may_skip(netplay.snapshot(engine, []))
    engine._finish(0, "KO", [])
    assert not netplay.may_skip(netplay.snapshot(engine, []))
    for kind in ("start", "rematch_request", "opponent_left", "tournament"):
        assert not netplay.may_skip({"type": kind})


def test_rematch_request_during_the_ko_screen_is_not_lost(app):
    """Der Gegner ist schneller im Ergebnis und fragt schon, während ich noch den K.O. sehe."""
    client = FakeClient()
    fight = finished_fight(app, client)
    client.inbox.append({"type": "rematch_request"})
    for _ in range(config.KO_SCENE_DELAY_TICKS + 1):
        fight.update()
    result = fight.next_scene
    assert isinstance(result, OnlineResultScene) and result.opponent_wants
    render(result)
    key(result, pygame.K_RETURN)                     # annehmen
    assert client.sent[-1] == {"type": "rematch"}
    client.inbox.append({"type": "start", "role": 0, "opponent": "MAX"})
    result.update()
    rematch = result.next_scene
    assert isinstance(rematch, OnlineFightScene) and not rematch.engine.is_over


def test_leaving_after_the_fight_means_rematch_declined(app):
    client = FakeClient()
    fight = finished_fight(app, client)
    for _ in range(config.KO_SCENE_DELAY_TICKS + 1):
        fight.update()
    result = fight.next_scene
    key(result, pygame.K_RETURN)                     # ich will eine Revanche ...
    assert result.waiting
    client.inbox.append({"type": "opponent_left"})   # ... der Gegner geht
    render(result)
    assert result.notice == "DER GEGNER HAT DIE REVANCHE ABGELEHNT" and not result.waiting
    assert [label for label, _ in result.menu.items] == ["ZURÜCK ZUM MENÜ"]
    key(result, pygame.K_RETURN)                     # Enter: sofort zurück (nicht erst warten)
    assert isinstance(result.next_scene, MultiplayerMenuScene) and client.closed


def test_declined_rematch_returns_to_the_menu_by_itself(app):
    client = FakeClient()
    fight = finished_fight(app, client)
    for _ in range(config.KO_SCENE_DELAY_TICKS + 1):
        fight.update()
    result = fight.next_scene
    client.inbox.append({"type": "opponent_left"})
    for _ in range(300):
        result.update()
    assert isinstance(result.next_scene, MultiplayerMenuScene)


def test_leaving_during_the_ko_screen_also_counts_as_declined(app):
    client = FakeClient()
    fight = finished_fight(app, client)
    client.inbox.append({"type": "opponent_left"})
    fight.update()
    assert fight.notice == "DER GEGNER HAT DIE REVANCHE ABGELEHNT"


def test_both_accept_rematch_over_the_real_server(server_address):
    """Ende-zu-Ende über den echten Server: Kampf zu Ende, beide wollen -> neuer Kampf."""
    host, guest = MultiplayerClient(server_address), MultiplayerClient(server_address)
    host.send({"type": "create"})
    code = wait_for_message(host, "party")["code"]
    guest.send({"type": "join", "code": code})
    wait_for_message(host, "start"), wait_for_message(guest, "start")
    party = serve.manager.parties[code]
    party.engine._finish(0, "KO", [])                # K.O. auf dem Server
    while "stats" not in wait_for_message(host, "state"):
        pass                                          # bis der letzte Zustand da ist
    host.send({"type": "rematch"})
    assert wait_for_message(guest, "rematch_request")
    guest.send({"type": "rematch"})
    assert wait_for_message(host, "start")["role"] == 0
    assert wait_for_message(guest, "start")["role"] == 1
    assert not party.engine.is_over
    # nach dem zweiten Kampf geht einer -> der andere erfährt es
    party.engine._finish(1, "KO", [])
    time.sleep(0.1)
    guest.close()
    assert wait_for_message(host, "opponent_left")
    host.close()


# ------------------------------------------------------- Hosting (fps.ms)
def test_server_url_picks_secure_connection_for_hosters():
    assert netplay.server_url("192.168.1.20", 8766) == "ws://192.168.1.20:8766"
    assert netplay.server_url("127.0.0.1:9000", 8766) == "ws://127.0.0.1:9000"
    assert netplay.server_url("volt.hostedbyfps.com", 8766) == "wss://volt.hostedbyfps.com:443"
    assert netplay.server_url("https://volt.hostedbyfps.com/", 8766) == "wss://volt.hostedbyfps.com:443"
    assert netplay.server_url("wss://boxen.example.org", 8766) == "wss://boxen.example.org:443"
    assert netplay.server_url("boxen.example.org:443", 8766) == "wss://boxen.example.org:443"
    assert netplay.server_url("faint-forge.hostedbyfps.com", 8766) == "wss://faint-forge.hostedbyfps.com:443"
    assert netplay.http_url("faint-forge.hostedbyfps.com", "/api/version", 8766) ==         "https://faint-forge.hostedbyfps.com/api/version"


def test_server_answers_plain_web_requests(server_address):
    """Hoster prüfen mit normalen HTTP-Anfragen, ob der Dienst läuft."""
    import urllib.request
    with urllib.request.urlopen(f"http://{server_address}/healthz", timeout=5) as response:
        assert response.status == 200
        assert response.read().decode("utf-8").strip() == "OK"


def test_server_starts_without_game_libraries():
    """Auf dem Hoster wird nur 'websockets' installiert – der Server darf pygame & Co. nicht brauchen."""
    import subprocess
    import sys
    code = ("import sys\n"
            "for name in ('pygame', 'numpy', 'matplotlib'):\n"
            "    sys.modules[name] = None\n"          # Import dieser Pakete schlägt jetzt fehl
            "import server.multiplayer_server\n"
            "print('ok')\n")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            cwd=config.PROJECT_ROOT, timeout=60)
    assert result.stdout.strip() == "ok", result.stderr


def test_port_comes_from_environment(monkeypatch):
    from server.multiplayer_server import read_arguments
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("SERVER_PORT", raising=False)
    assert read_arguments([]).port == config.MULTIPLAYER_PORT
    monkeypatch.setenv("SERVER_PORT", "25565")      # so macht es fps.ms
    assert read_arguments([]).port == 25565
    args = read_arguments([])
    assert args.port == 25565 and args.host == "0.0.0.0"
    assert read_arguments(["--port", "9000"]).port == 9000


def test_states_go_out_every_second_tick_without_losing_events():
    """30 Zustände pro Sekunde statt 60 – Ereignisse (Treffer) werden gesammelt mitgeschickt,
    K.O. sofort."""
    from shared.engine import EventKind, GameEvent
    manager = PartyManager(seed=9)
    host, guest = party_of_two(manager)
    match = manager.parties[host.last("party")["code"]].match
    before = sum(m["type"] == "state" for m in host.sent)
    for _ in range(60):
        manager.tick_all()
    sent = sum(m["type"] == "state" for m in host.sent) - before
    assert sent == 60 // config.SNAPSHOT_EVERY
    match.pending_events.append(GameEvent(EventKind.HIT, 0, 1))     # Treffer im ausgelassenen Tick
    manager.tick_all()
    manager.tick_all()
    hits = [e for m in host.sent if m["type"] == "state" for e in m["ev"] if e[0] == "HIT"]
    assert hits                                                      # kommt mit dem nächsten Zustand
    match.engine._finish(0, "KO", [])
    count = len(host.sent)
    manager.tick_all()
    assert len(host.sent) == count + 1 and "stats" in host.sent[-1]  # Ende sofort, nie ausgelassen


def test_sending_after_the_connection_is_gone_never_crashes():
    """Absturz aus der EXE: "Event loop is closed" – nach "Verbindung verloren" schickte das
    Spiel beim Zurück-ins-Menü noch "leave" über die schon beendete Verbindung."""
    client = MultiplayerClient("127.0.0.1:1")          # niemand da: Verbindung scheitert
    client.thread.join(10)
    assert client.state == MultiplayerClient.FAILED
    client.send({"type": "leave"})                       # darf nichts tun
    client.close()
    client.state = MultiplayerClient.CONNECTED           # Moment des Abbaus: gilt noch als verbunden
    client.send({"type": "leave"})


def test_lost_connection_in_a_fight_returns_to_the_menu_without_crash(app, server_address):
    """Genau der Ablauf aus dem Absturz: Online-Kampf, Verbindung weg, Meldung, zurück ins Menü."""
    client = MultiplayerClient(server_address)
    client.send({"type": "create"})
    wait_for_message(client, "party")
    fight = OnlineFightScene(app, client, role=0, code="1234")
    client.close()
    client.thread.join(5)                                 # Verbindung ist jetzt zu
    for _ in range(400):                                  # Meldung anzeigen, dann zurück
        fight.update()
        if fight.next_scene is not None:
            break
    assert "VERBINDUNG" in fight.notice or isinstance(fight.next_scene, MultiplayerMenuScene)
    assert isinstance(fight.next_scene, MultiplayerMenuScene)
