"""Tests: Maussteuerung, Namensabfrage beim ersten Mehrspieler-Besuch, Server in den Einstellungen,
Beitreten-Menü (Code + öffentliche Liste) und Spieler entfernen ("kicken")."""

import json
import os

import pygame
import pytest

from client import mouse
from client.app import App
from client.scenes.base import Menu
from client.scenes.menus import TitleScene
from client.scenes.online_scenes import (JoinScene, LobbyScene, MultiplayerMenuScene, NameScene,
                                         OnlineResultScene, ServerAddressScene, TournamentScene)
from client.scenes.settings_scene import SettingsScene
from client.settings import Settings
from server.multiplayer_rooms import PartyManager, Player
from shared import config
from tests.conftest import make_engine
from tests.test_online_ui import ROOMS, FakeClient, key, render

WINDOW = (1280, 720)          # Fenstergröße; die UI-Ebene ist halb so groß


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    application = App()
    application.use_server = False
    application.settings.name_chosen = True
    return application


def draw(scene):
    """Ein Bild zeichnen, wie die Hauptschleife es tut (dabei melden sich die Klickflächen an)."""
    mouse.begin_frame(scene)
    render(scene, ticks=1)


def window_pos(spot):
    """Mitte einer Klickfläche in Fensterkoordinaten."""
    return spot.rect.centerx * 2, spot.rect.centery * 2


def mouse_event(scene, kind, pos=(0, 0), button=1, y=0):
    if kind == pygame.MOUSEWHEEL:
        event = pygame.event.Event(kind, x=0, y=y)
    elif kind == pygame.MOUSEMOTION:
        event = pygame.event.Event(kind, pos=pos, rel=(0, 0), buttons=(0, 0, 0))
    else:
        event = pygame.event.Event(kind, pos=pos, button=button)
    for key_event in mouse.translate(event, scene, WINDOW):
        scene.handle_event(key_event)


def click(scene, spot):
    mouse_event(scene, pygame.MOUSEBUTTONDOWN, window_pos(spot))


def spot_with_keys(keys):
    return next(s for s in mouse.spots() if s.keys == tuple(keys))


# ------------------------------------------------------------------- Maus
def test_window_to_ui_coordinates():
    assert mouse.to_ui((640, 360), WINDOW) == (320, 180)
    assert mouse.to_ui((1279, 719), WINDOW) == (639, 359)


def test_menu_items_are_hovered_and_clicked(app):
    title = TitleScene(app)
    draw(title)
    items = [s for s in mouse.spots() if s.hover is not None]
    assert len(items) == len(title.menu.items)
    mouse_event(title, pygame.MOUSEMOTION, window_pos(items[3]))        # über EINSTELLUNGEN
    assert title.menu.selected_key == "settings"
    click(title, items[3])
    assert isinstance(title.next_scene, SettingsScene)


def test_right_click_and_wheel(app):
    settings = SettingsScene(app)
    draw(settings)
    mouse_event(settings, pygame.MOUSEWHEEL, y=-1)                      # Mausrad runter
    assert settings.selected == 1
    mouse_event(settings, pygame.MOUSEBUTTONDOWN, (5, 5), button=3)     # Rechtsklick = zurück
    assert isinstance(settings.next_scene, TitleScene)


def test_clicks_only_reach_the_scene_that_drew_the_spots(app):
    title = TitleScene(app)
    draw(title)
    other = SettingsScene(app)
    spot = next(s for s in mouse.spots() if s.hover is not None)
    click(other, spot)                  # die Fläche gehört dem Titel, nicht den Einstellungen
    assert other.next_scene is None and other.selected == 0


def test_settings_value_is_changed_by_clicking_left_or_right(app):
    scene = SettingsScene(app)
    draw(scene)
    before = app.settings.sound_volume
    rights = [s for s in mouse.spots() if s.keys == (pygame.K_RIGHT,)]
    lefts = [s for s in mouse.spots() if s.keys == (pygame.K_LEFT,)]
    click(scene, rights[0])                          # erste Zeile: Farbe weiter
    assert app.settings.player_color == "rot"
    click(scene, rights[1])                          # zweite Zeile (EFFEKTE): rechte Hälfte
    assert app.settings.sound_volume == pytest.approx(before + 0.1)
    draw(scene)
    click(scene, lefts[1])
    assert app.settings.sound_volume == pytest.approx(before)


def test_back_button_works_like_escape(app):
    scene = NameScene(app)
    draw(scene)
    click(scene, spot_with_keys([pygame.K_ESCAPE]))
    assert isinstance(scene.next_scene, MultiplayerMenuScene)


def test_mouse_is_off_during_the_fight(app):
    from client.scenes.fight_scene import FightScene
    fight = FightScene(app)
    assert not fight.mouse_enabled
    key(fight, pygame.K_ESCAPE)                      # Pause
    assert fight.mouse_enabled
    draw(fight)
    items = [s for s in mouse.spots() if s.hover is not None]
    click(fight, items[0])                           # WEITER
    assert not fight.paused
    fight.ai.close()


def test_menu_hover_plays_no_sound_without_change():
    menu = Menu([("A", "a"), ("B", "b")])
    menu.hover(1)
    menu.hover(1)
    assert menu.selected == 1


# ------------------------------------------------------- Name beim ersten Mal
def test_first_visit_asks_for_the_name_and_remembers_it(app):
    app.settings.name_chosen = False
    title = TitleScene(app)
    title.menu.selected = 1
    key(title, pygame.K_RETURN)
    scene = title.next_scene
    assert isinstance(scene, NameScene) and scene.first and scene.text == ""
    render(scene)
    key(scene, pygame.K_ESCAPE)                       # Abbrechen -> zurück zum Titel
    assert isinstance(scene.next_scene, TitleScene)
    scene = NameScene(app, first=True)
    for char in "Lea":
        key(scene, pygame.K_UNKNOWN, unicode=char)
    key(scene, pygame.K_RETURN)
    assert isinstance(scene.next_scene, MultiplayerMenuScene) and "LEA" in scene.next_scene.notice
    saved = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
    assert saved["player_name"] == "LEA" and saved["name_chosen"] is True
    loaded = Settings.load()
    assert loaded.player_name == "LEA" and loaded.name_chosen
    title = TitleScene(app)                           # zweites Mal: direkt ins Menü
    title.menu.selected = 1
    key(title, pygame.K_RETURN)
    assert isinstance(title.next_scene, MultiplayerMenuScene)


def test_old_settings_file_with_own_name_counts_as_chosen():
    config.SETTINGS_FILE.write_text(json.dumps({"player_name": "MAX"}), encoding="utf-8")
    assert Settings.load().name_chosen
    config.SETTINGS_FILE.write_text(json.dumps({}), encoding="utf-8")
    assert not Settings.load().name_chosen


def test_reset_keeps_name_and_server():
    settings = Settings(player_name="LEA", name_chosen=True, multiplayer_server="example.org")
    settings.music_volume = 0.0
    settings.reset()
    assert settings.music_volume == config.MUSIC_VOLUME
    assert (settings.player_name, settings.name_chosen, settings.multiplayer_server) == \
        ("LEA", True, "example.org")


# ------------------------------------------------------ Server in den Einstellungen
def test_server_is_changed_in_the_settings(app):
    scene = SettingsScene(app, selected=SettingsScene.ROWS.index("server"))
    render(scene)
    assert scene.value_text("server") == app.settings.multiplayer_server
    key(scene, pygame.K_RETURN)
    address = scene.next_scene
    assert isinstance(address, ServerAddressScene)
    key(address, pygame.K_ESCAPE)
    back = address.next_scene
    assert isinstance(back, SettingsScene) and SettingsScene.ROWS[back.selected] == "server"


# ---------------------------------------------------------------- Beitreten
def test_join_scene_has_code_and_public_list(app):
    client = FakeClient()
    scene = JoinScene(app, client=client)
    client.inbox.append({"type": "list", "rooms": ROOMS})
    draw(scene)
    key(scene, pygame.K_RETURN)                       # kein Code: ausgewählte Party aus der Liste
    assert client.sent[-1] == {"type": "join", "code": "1111", "name": app.settings.player_name,
                              "color": "blau"}

    client = FakeClient()
    scene = JoinScene(app, client=client)
    client.inbox.append({"type": "list", "rooms": ROOMS})
    draw(scene)
    for digit in "0920":
        key(scene, pygame.K_UNKNOWN, unicode=digit)
    key(scene, pygame.K_RETURN)                       # Code hat Vorrang vor der Liste
    assert client.sent[-1]["code"] == "0920"


def test_public_party_is_joined_by_clicking_it(app):
    client = FakeClient()
    scene = JoinScene(app, client=client)
    client.inbox.append({"type": "list", "rooms": ROOMS})
    scene.update()
    draw(scene)
    rows = [s for s in mouse.spots() if s.action is not None]
    assert len(rows) == 2
    mouse_event(scene, pygame.MOUSEMOTION, window_pos(rows[1]))
    assert scene.selected == 1
    click(scene, rows[1])
    assert isinstance(scene.next_scene, LobbyScene)
    assert client.sent[-1]["code"] == "2222"


def test_join_button_needs_a_full_code(app):
    client = FakeClient()
    scene = JoinScene(app, client=client)
    draw(scene)
    assert not any(s.keys == (pygame.K_RETURN,) and s.action is None and s.hover is None
                   for s in mouse.spots())             # BEITRETEN noch grau
    for digit in "4821":
        key(scene, pygame.K_UNKNOWN, unicode=digit)
    draw(scene)
    click(scene, spot_with_keys([pygame.K_RETURN]))
    assert client.sent[-1]["code"] == "4821"


# ------------------------------------------------------------- Kicken (Server)
class FakePlayer(Player):
    def __init__(self, name):
        self.sent = []
        super().__init__(self.sent.append)
        self.name = name

    def last(self, kind):
        return next((m for m in reversed(self.sent) if m.get("type") == kind), None)


def tournament_with(manager, *names, size=4):
    players = [FakePlayer(name) for name in names]
    manager.handle(players[0], {"type": "create", "mode": "tournament", "size": size, "name": names[0]})
    code = players[0].last("tournament")["code"]
    for player in players[1:]:
        manager.handle(player, {"type": "join", "code": code, "name": player.name})
    return code, players


def test_host_kicks_a_player_from_the_tournament_lobby():
    manager = PartyManager(seed=1)
    code, (host, max_, lea) = tournament_with(manager, "HENRY", "MAX", "LEA")
    manager.handle(lea, {"type": "kick", "name": "MAX"})        # nur der Ersteller darf
    assert manager.tournaments[code].snapshot()["players"] == ["HENRY", "MAX", "LEA"]
    manager.handle(host, {"type": "kick", "name": "HENRY"})     # sich selbst nicht
    manager.handle(host, {"type": "kick", "name": "MAX"})
    assert max_.last("kicked") and max_.room is None
    assert host.last("tournament")["players"] == ["HENRY", "LEA"]
    manager.handle(max_, {"type": "join", "code": code, "name": "MAX"})   # gesperrt
    assert "entfernt" in max_.last("error")["message"]
    assert host.last("tournament")["players"] == ["HENRY", "LEA"]


def test_no_kicking_once_the_tournament_runs():
    manager = PartyManager(seed=2)
    code, (host, max_) = tournament_with(manager, "HENRY", "MAX", size=4)
    manager.handle(host, {"type": "start_tournament"})
    manager.handle(host, {"type": "kick", "name": "MAX"})
    assert max_.last("kicked") is None


def duel(manager):
    host, guest = FakePlayer("HENRY"), FakePlayer("MAX")
    manager.handle(host, {"type": "create", "name": "HENRY", "public": True})
    code = host.last("party")["code"]
    manager.handle(guest, {"type": "join", "code": code, "name": "MAX"})
    return code, host, guest


def test_host_removes_the_opponent_after_a_duel():
    manager = PartyManager(seed=3)
    code, host, guest = duel(manager)
    party = manager.parties[code]
    manager.handle(host, {"type": "kick"})                       # mitten im Kampf: nein
    assert guest.last("kicked") is None
    party.engine._finish(0, "KO", [])
    manager.tick_all()
    manager.handle(guest, {"type": "kick"})                      # Gast darf nicht
    assert host.last("kicked") is None
    host.sent.clear()
    manager.handle(host, {"type": "kick"})
    assert guest.last("kicked") and guest.room is None
    assert host.last("party") == {"type": "party", "code": code, "role": 0, "mode": "duel",
                                  "public": True}
    assert party.waiting and code in [room["code"] for room in manager.public_rooms()]
    newcomer = FakePlayer("LEA")
    manager.handle(newcomer, {"type": "join", "code": code, "name": "LEA"})
    assert newcomer.last("start") and host.last("start")["opponent"] == "LEA"


# ------------------------------------------------------------- Kicken (Spiel)
def test_tournament_host_sees_kick_buttons(app):
    client = FakeClient()
    state = {"type": "tournament", "code": "1234", "size": 4, "state": "waiting", "host": "HENRY",
             "you": "HENRY", "players": ["HENRY", "MAX"], "rounds": []}
    scene = TournamentScene(app, client, state)
    draw(scene)
    kick_buttons = [s for s in mouse.spots() if s.action is not None]
    assert len(kick_buttons) == 1                     # nur bei MAX, nicht bei mir selbst
    click(scene, kick_buttons[0])
    assert client.sent[-1] == {"type": "kick", "name": "MAX"}
    guest = TournamentScene(app, FakeClient(), {**state, "you": "MAX"})
    draw(guest)
    assert not [s for s in mouse.spots() if s.action is not None]


def test_kicked_player_sees_a_message(app):
    client = FakeClient()
    scene = TournamentScene(app, client, {"type": "tournament", "code": "1234", "state": "waiting",
                                          "you": "MAX", "host": "HENRY", "players": ["HENRY", "MAX"]})
    client.inbox.append({"type": "kicked"})
    render(scene)
    assert "ENTFERNT" in scene.error
    lobby_client = FakeClient()
    lobby = LobbyScene(app, code="1234", client=lobby_client)
    lobby_client.inbox.append({"type": "kicked"})
    render(lobby)
    assert "ENTFERNT" in lobby.error


def finished_result(app, client, role):
    engine = make_engine()
    engine._finish(0, "KO", [])
    return OnlineResultScene(app, engine, ("HENRY", "MAX"), client, role, "4821")


def test_duel_host_can_remove_the_opponent(app):
    client = FakeClient()
    result = finished_result(app, client, role=0)
    assert [label for label, _ in result.menu.items] == ["REVANCHE", "GEGNER ENTFERNEN", "PARTY VERLASSEN"]
    result.menu.selected = 1
    key(result, pygame.K_RETURN)
    assert client.sent[-1] == {"type": "kick"}
    render(result)
    client.inbox.append({"type": "party", "code": "4821", "role": 0, "public": False})
    result.update()
    lobby = result.next_scene
    assert isinstance(lobby, LobbyScene) and lobby.in_party and lobby.code == "4821"
    assert client.sent[-1] == {"type": "kick"}          # die Lobby schickt nichts Neues
    render(lobby)
    guest = finished_result(app, FakeClient(), role=1)
    assert "GEGNER ENTFERNEN" not in [label for label, _ in guest.menu.items]
    guest.client.inbox.append({"type": "kicked"})
    render(guest)
    assert guest.notice == "DU WURDEST AUS DER PARTY ENTFERNT"
