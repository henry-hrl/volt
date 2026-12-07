"""Tests für die neuen Mehrspieler-Bildschirme: Party erstellen, Name, öffentliche Liste, Turnier."""

import json
import os

import pygame
import pytest

from client.app import App
from client.multiplayer import MultiplayerClient, ServerCheck
from client.scenes.online_scenes import (CreatePartyScene, JoinScene, LobbyScene,
                                         MultiplayerMenuScene, NameScene, OnlineFightScene,
                                         OnlineResultScene, ServerAddressScene, TournamentScene)
from server.multiplayer_rooms import PartyManager, Player
from shared import config, netplay
from tests.conftest import make_engine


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


def key(scene, k, unicode="", mod=0):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, unicode=unicode, mod=mod))


def render(scene, ticks=3):
    world = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT))
    ui = pygame.Surface((640, 360), pygame.SRCALPHA)
    for _ in range(ticks):
        scene.update()
        scene.draw_world(world)
        scene.draw_ui(ui)
        scene.draw_screen(pygame.Surface((1280, 720)))


def tournament_state(**changes) -> dict:
    """Ein Turnier-Stand, wie ihn der echte Server schickt (über den PartyManager erzeugt)."""
    manager = PartyManager(seed=3)
    players = []
    for name in ("HENRY", "MAX", "LEA", "TOM"):
        player = Player(lambda message: None)
        sent = []
        player.send = sent.append
        player.sent = sent
        players.append(player)
        if name == "HENRY":
            manager.handle(player, {"type": "create", "name": name, "mode": "tournament", "size": 4,
                                    **changes})
        else:
            code = players[0].sent[0]["code"]
            manager.handle(player, {"type": "join", "code": code, "name": name})
    return [m for m in players[0].sent if m["type"] == "tournament"][-1]


# ------------------------------------------------------------------ Menü
def test_menu_offers_all_multiplayer_options(app, monkeypatch):
    from client.scenes.locker_scene import LockerScene
    monkeypatch.setattr("client.scenes.online_scenes.new_client", lambda *a: FakeClient())
    menu = MultiplayerMenuScene(app)
    labels = [label for label, _ in menu.menu.items]
    assert labels == ["PARTY ERSTELLEN", "PARTY BEITRETEN", "SPIND"]   # zurück: Knopf oben links
    render(menu)
    targets = {0: CreatePartyScene, 1: JoinScene, 2: LockerScene}
    for index, scene_class in targets.items():
        menu = MultiplayerMenuScene(app)
        menu.menu.selected = index
        key(menu, pygame.K_RETURN)
        assert isinstance(menu.next_scene, scene_class)


# ------------------------------------------------------- Party erstellen
def test_create_scene_sends_the_chosen_options(app, monkeypatch):
    created = {}
    monkeypatch.setattr("client.scenes.online_scenes.LobbyScene",
                        lambda app, create=None, **kw: created.update(create) or "LOBBY")
    scene = CreatePartyScene(app)
    assert scene.options == {"mode": "duel", "public": False, "size": 4, "powerups": False}
    key(scene, pygame.K_d)                      # ART: Turnier
    key(scene, pygame.K_s)
    key(scene, pygame.K_d)                      # SICHTBARKEIT: öffentlich
    key(scene, pygame.K_s)
    key(scene, pygame.K_d)                      # PLÄTZE: 8
    render(scene)
    assert "TURNIER" in scene.value_text("mode") and "ÖFFENTLICH" in scene.value_text("public")
    key(scene, pygame.K_s)
    key(scene, pygame.K_d)                      # POWER-UPS: an
    assert scene.value_text("powerups") == "< AN >" and "POWER-UPS" in " ".join(scene.explanation())
    render(scene)
    key(scene, pygame.K_s)
    key(scene, pygame.K_RETURN)                 # ERSTELLEN
    assert created == {"mode": "tournament", "public": True, "size": 8, "powerups": True}
    assert scene.next_scene == "LOBBY"
    assert CreatePartyScene(app).options["public"] is True   # Auswahl bleibt gemerkt


def test_duel_skips_the_size_row(app):
    scene = CreatePartyScene(app)
    key(scene, pygame.K_s)
    key(scene, pygame.K_s)                      # von SICHTBARKEIT direkt zu POWER-UPS
    assert scene.ROWS[scene.selected] == "powerups"
    assert scene.value_text("size") == "2 SPIELER"


def test_lobby_sends_create_with_name_and_options(app):
    app.settings.player_name = "HENRY"
    client = FakeClient()
    lobby = LobbyScene(app, client=client, create={"mode": "duel", "public": True, "size": 4})
    assert client.sent == [{"type": "create", "name": "HENRY", "mode": "duel", "public": True, "size": 4}]
    client.inbox.append({"type": "party", "code": "4821", "role": 0, "mode": "duel", "public": True})
    render(lobby)
    assert lobby.public and lobby.in_party
    client.inbox.append({"type": "start", "role": 0, "opponent": "MAX", "mode": "duel"})
    lobby.update()
    assert isinstance(lobby.next_scene, OnlineFightScene)
    assert lobby.next_scene.names == ("HENRY", "MAX")


def test_old_server_without_names_still_works(app):
    client = FakeClient()
    lobby = LobbyScene(app, client=client)
    client.inbox += [{"type": "party", "code": "4821", "role": 1}, {"type": "start", "role": 1}]
    lobby.update()
    assert lobby.next_scene.names == ("GEGNER", "DU")


# --------------------------------------------------------------------- Name
def test_name_is_typed_and_cleaned(app):
    # Registrieren beim Server: tests/test_locker.py
    scene = NameScene(app)
    key(scene, pygame.K_DELETE)
    for char in "Henry<>!":
        key(scene, pygame.K_UNKNOWN, unicode=char)
    assert scene.text == "HENRY"
    empty = NameScene(app)
    key(empty, pygame.K_DELETE)
    key(empty, pygame.K_RETURN)
    assert empty.error and empty.next_scene is None
    render(empty)


def test_name_has_a_length_limit(app):
    scene = NameScene(app)
    key(scene, pygame.K_DELETE)
    for char in "ABCDEFGHIJKLMNOP":
        key(scene, pygame.K_UNKNOWN, unicode=char)
    assert len(scene.text) == config.PLAYER_NAME_LENGTH


# ---------------------------------------------------------- öffentliche Liste
ROOMS = [{"code": "1111", "mode": "duel", "host": "HENRY", "players": 1, "size": 2},
         {"code": "2222", "mode": "tournament", "host": "LEA", "players": 3, "size": 8}]


def test_browse_lists_rooms_and_joins_the_selected_one(app):
    client = FakeClient()
    scene = JoinScene(app, client=client)
    assert client.sent == [{"type": "list"}]
    render(scene)                               # noch keine Antwort: "Lade Liste"
    client.inbox.append({"type": "list", "rooms": ROOMS})
    render(scene)
    assert [room["code"] for room in scene.rooms] == ["1111", "2222"]
    key(scene, pygame.K_s)
    key(scene, pygame.K_RETURN)
    lobby = scene.next_scene
    assert isinstance(lobby, LobbyScene) and lobby.client is client
    assert client.sent[-1] == {"type": "join", "code": "2222", "name": app.settings.player_name}


def test_browse_refreshes_and_keeps_the_selection(app):
    client = FakeClient()
    scene = JoinScene(app, client=client)
    client.inbox.append({"type": "list", "rooms": ROOMS})
    scene.update()
    key(scene, pygame.K_s)                      # 2222 ausgewählt
    for _ in range(JoinScene.REFRESH_TICKS):
        scene.update()
    assert client.sent.count({"type": "list"}) >= 2
    client.inbox.append({"type": "list", "rooms": [ROOMS[1]]})   # 1111 ist inzwischen voll
    scene.update()
    assert scene.rooms[scene.selected]["code"] == "2222"
    client.inbox.append({"type": "list", "rooms": []})
    render(scene)
    assert scene.rooms == []


def test_browse_explains_an_outdated_server(app):
    client = FakeClient()
    scene = JoinScene(app, client=client)
    client.inbox.append({"type": "error", "message": "Unbekannte Nachricht"})
    render(scene)
    assert "ZU ALT" in scene.error
    key(scene, pygame.K_RETURN)
    assert isinstance(scene.next_scene, MultiplayerMenuScene) and client.closed


# ------------------------------------------------------------------- Turnier
def test_lobby_switches_to_the_tournament_screen(app):
    client = FakeClient()
    lobby = LobbyScene(app, client=client, create={"mode": "tournament", "public": False, "size": 4})
    waiting = {"type": "tournament", "code": "7777", "size": 4, "public": False, "state": "waiting",
               "host": "HENRY", "players": ["HENRY"], "rounds": [], "round": 0, "next_in": 0,
               "champion": None, "you": "HENRY"}
    client.inbox.append(waiting)
    lobby.update()
    scene = lobby.next_scene
    assert isinstance(scene, TournamentScene) and scene.is_host
    render(scene)
    key(scene, pygame.K_RETURN)                 # allein starten geht nicht
    assert client.sent[-1]["type"] == "create" and "MINDESTENS 2" in scene.notice
    client.inbox.append({**waiting, "players": ["HENRY", "MAX"]})
    scene.update()
    key(scene, pygame.K_RETURN)
    assert client.sent[-1] == {"type": "start_tournament"}


def test_only_the_host_can_start(app):
    client = FakeClient()
    state = {"type": "tournament", "code": "7777", "size": 4, "public": True, "state": "waiting",
             "host": "HENRY", "players": ["HENRY", "MAX"], "rounds": [], "round": 0, "next_in": 0,
             "champion": None, "you": "MAX"}
    scene = TournamentScene(app, client, state)
    key(scene, pygame.K_RETURN)
    assert client.sent == [] and not scene.is_host
    render(scene)


def test_bracket_is_drawn_and_start_leads_to_the_fight(app):
    client = FakeClient()
    state = tournament_state()
    assert state["state"] == "running" and len(state["rounds"]) == 2
    scene = TournamentScene(app, client, state)
    render(scene)
    client.inbox.append({"type": "start", "role": 1, "opponent": "MAX", "mode": "tournament",
                         "round": "HALBFINALE"})
    scene.update()
    fight = scene.next_scene
    assert isinstance(fight, OnlineFightScene) and fight.tournament is state
    assert fight.status_text == f"ONLINE - TURNIER {state['code']} - HALBFINALE"
    assert fight.names == ("MAX", "HENRY")
    render(fight)


def test_tournament_shows_countdown_and_elimination(app):
    state = tournament_state()
    first = state["rounds"][0][0]
    first.update(decided=True, live=False, winner="b" if first["a"] == "HENRY" else "a", note="K.O.")
    if "HENRY" not in (first["a"], first["b"]):
        first.update(winner="a")
    scene = TournamentScene(app, FakeClient(), {**state, "next_in": 8})
    assert scene.seconds_to_next_round() == 8
    for _ in range(3 * config.TICKS_PER_SECOND):
        scene.update()
    assert scene.seconds_to_next_round() == 5
    render(scene)
    lost = {**state, "you": first["a"] if first["winner"] == "b" else first["b"]}
    assert TournamentScene(app, FakeClient(), lost).still_in() is False


def test_champion_is_announced(app):
    state = tournament_state()
    for fixtures in state["rounds"]:
        for fixture in fixtures:
            fixture.update(decided=True, live=False, winner="b" if fixture["b"] == "HENRY" else "a",
                           note="K.O.")
    final = state["rounds"][1][0]
    final.update(a="HENRY", b="LEA")
    scene = TournamentScene(app, FakeClient(), {**state, "state": "finished", "champion": "HENRY"})
    render(scene)
    assert scene.still_in()


def test_forfeit_win_returns_to_the_bracket(app):
    client = FakeClient()
    state = tournament_state()
    fight = OnlineFightScene(app, client, 0, state["code"], opponent="MAX", tournament=state,
                             round_name="HALBFINALE")
    client.inbox.append({"type": "forfeit_win"})
    render(fight)
    assert "AUFGEGEBEN" in fight.notice
    for _ in range(300):
        fight.update()
    assert isinstance(fight.next_scene, TournamentScene) and not client.closed


def test_tournament_result_goes_back_to_the_bracket(app):
    client = FakeClient()
    state = tournament_state()
    engine = make_engine()
    engine._finish(0, "KO", [])
    result = OnlineResultScene(app, engine, ("HENRY", "MAX"), client, 0, state["code"], tournament=state)
    assert [label for label, _ in result.menu.items] == ["ZUM TURNIERBAUM", "TURNIER VERLASSEN"]
    render(result)
    key(result, pygame.K_RETURN)
    assert isinstance(result.next_scene, TournamentScene)
    auto = OnlineResultScene(app, engine, ("HENRY", "MAX"), client, 0, state["code"], tournament=state)
    for _ in range(OnlineResultScene.AUTO_CONTINUE_TICKS + 1):
        auto.update()
    assert isinstance(auto.next_scene, TournamentScene)   # geht nach ein paar Sekunden von selbst
    direct = OnlineResultScene(app, engine, ("HENRY", "MAX"), client, 0, state["code"], tournament=state)
    client.inbox.append({"type": "start", "role": 0, "opponent": "LEA", "round": "FINALE"})
    direct.update()
    assert isinstance(direct.next_scene, OnlineFightScene) and direct.next_scene.round_name == "FINALE"


# ------------------------------------------------------------ Server-Prüfung
def test_check_accepts_older_server_version():
    client = FakeClient()
    client.inbox.append({"type": "welcome", "game": netplay.GAME_ID, "version": 1})
    check = ServerCheck("alt", client=client)
    check.update()
    assert check.ok and "ältere Version" in check.message
    newer = FakeClient()
    newer.inbox.append({"type": "welcome", "game": netplay.GAME_ID, "version": netplay.PROTOCOL_VERSION + 1})
    check = ServerCheck("neu", client=newer)
    check.update()
    assert not check.ok


def test_messages_arriving_together_are_not_lost(app):
    """Der vierte Spieler bekommt "Turnier-Stand" und "dein Kampf beginnt" im selben Moment:
    Der Warteraum wechselt zum Turnier-Bildschirm, und DIESER muss den Kampfstart noch sehen."""
    client = FakeClient()
    lobby = LobbyScene(app, code="7777", client=client)
    state = tournament_state()
    client.inbox += [state, {"type": "start", "role": 1, "opponent": "MAX", "round": "HALBFINALE"},
                     {"type": "state", **netplay.snapshot(make_engine(), [])}]
    lobby.update()
    scene = lobby.next_scene
    assert isinstance(scene, TournamentScene)
    scene.update()
    fight = scene.next_scene
    assert isinstance(fight, OnlineFightScene) and fight.round_name == "HALBFINALE"
    fight.update()                                   # auch der erste Spielzustand kommt noch an
    assert fight.engine.tick_count == 0 and fight.engine.fighters[0].x == 140.0
