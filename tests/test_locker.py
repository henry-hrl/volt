"""Tests: Name einmalig registrieren, automatisch anmelden, Kronen im Menü, Spind (kaufen, anziehen)
und Krone/Accessoires am Boxer – das Spiel spricht dabei mit einem echten PartyManager (ohne Netz)."""

import json
import os

import pygame
import pytest

from client.app import App
from client.multiplayer import MultiplayerClient
from client.render.sprites import get_skin
from client.scenes.locker_scene import ITEM_ORDER, LockerScene
from client.scenes.menus import TitleScene
from client.scenes.online_scenes import (ACCOUNT_LOST, BAD_LOGIN, LobbyScene, MultiplayerMenuScene,
                                         NameScene, OnlineFightScene)
from client.settings import Settings
from server import accounts as server_accounts
from server.accounts import FileAccounts
from server.multiplayer_rooms import PartyManager, Player
from shared import accessories, config, player_colors
from tests.test_online_ui import key, render


class ServerClient:
    """Wie MultiplayerClient, aber direkt mit einem PartyManager verbunden (synchron, ohne Netz)."""

    state = MultiplayerClient.CONNECTED
    error = ""

    def __init__(self, manager, *_):
        self.manager, self.inbox, self.sent, self.closed = manager, [], [], False
        self.player = Player(self.inbox.append)

    def send(self, message):
        self.sent.append(message)
        if not self.closed:
            self.manager.handle(self.player, json.loads(json.dumps(message)))

    def poll(self):
        messages, self.inbox[:] = list(self.inbox), []
        return messages

    def close(self):
        if not self.closed:
            self.manager.disconnect(self.player)
        self.closed = True


@pytest.fixture
def manager(tmp_path, monkeypatch):
    manager = PartyManager(seed=1, accounts=FileAccounts(tmp_path / "spieler.json"))
    monkeypatch.setattr(PartyManager, "background", staticmethod(lambda function, *args: function(*args)))
    return manager


@pytest.fixture
def app(monkeypatch, manager):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    clients = []

    def factory(*args):
        clients.append(ServerClient(manager, *args))
        return clients[-1]
    monkeypatch.setattr("client.scenes.online_scenes.new_client", factory)
    application = App()
    application.clients = clients
    return application


def register(app, name="LEA") -> MultiplayerMenuScene:
    scene = NameScene(app, first=True)
    key(scene, pygame.K_DELETE)
    for char in name:
        key(scene, pygame.K_UNKNOWN, unicode=char)
    key(scene, pygame.K_RETURN)
    scene.update()
    assert isinstance(scene.next_scene, MultiplayerMenuScene), scene.error
    return scene.next_scene


# ------------------------------------------------------------------ Name / Konto
def test_first_visit_registers_a_unique_name(app, manager):
    title = TitleScene(app)
    title.menu.selected = 1
    key(title, pygame.K_RETURN)
    scene = title.next_scene
    assert isinstance(scene, NameScene) and scene.text == ""
    render(scene)
    menu = register(app, "Lea")
    assert "LEA" in menu.notice and app.clients[0].closed
    saved = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
    assert saved["player_name"] == "LEA" and len(saved["account_token"]) == 32
    loaded = Settings.load()
    assert loaded.registered and loaded.account_token == saved["account_token"]
    title = TitleScene(app)                                # zweites Mal: direkt ins Menü
    title.menu.selected = 1
    key(title, pygame.K_RETURN)
    assert isinstance(title.next_scene, MultiplayerMenuScene)


def test_a_taken_name_is_refused(app, manager):
    manager.accounts().register("LEA")
    scene = NameScene(app)
    for char in "LEA":
        key(scene, pygame.K_UNKNOWN, unicode=char)
    key(scene, pygame.K_RETURN)
    assert scene.waiting
    render(scene, ticks=1)                                 # "PRÜFE ..." wird gezeichnet
    assert "GIBT ES SCHON" in scene.error and scene.next_scene is None and not scene.waiting
    assert not app.settings.registered
    key(scene, pygame.K_UNKNOWN, unicode="2")              # anderer Name klappt
    key(scene, pygame.K_RETURN)
    scene.update()
    assert app.settings.player_name == "LEA2" and app.settings.registered


def test_name_rules_before_asking_the_server(app):
    scene = NameScene(app)
    key(scene, pygame.K_RETURN)
    assert "LEER" in scene.error and not app.clients
    key(scene, pygame.K_UNKNOWN, unicode="X")
    key(scene, pygame.K_RETURN)
    assert "2 ZEICHEN" in scene.error and not app.clients
    key(scene, pygame.K_ESCAPE)
    assert isinstance(scene.next_scene, TitleScene)


def test_old_name_is_suggested_once(app):
    app.settings.player_name, app.settings.name_chosen = "MAX", True     # ältere Version
    assert not app.settings.registered
    title = TitleScene(app)
    title.menu.selected = 1
    key(title, pygame.K_RETURN)
    assert isinstance(title.next_scene, NameScene) and title.next_scene.text == "MAX"


def test_unreachable_server_while_registering(app, monkeypatch):
    class Offline:
        state, error = MultiplayerClient.FAILED, "weg"

        def __init__(self, *_): self.closed = False
        def send(self, message): pass
        def poll(self): return []
        def close(self): self.closed = True
    monkeypatch.setattr("client.scenes.online_scenes.new_client", Offline)
    scene = NameScene(app)
    for char in "LEA":
        key(scene, pygame.K_UNKNOWN, unicode=char)
    key(scene, pygame.K_RETURN)
    scene.update()
    assert "NICHT ERREICHBAR" in scene.error and not app.settings.registered


def test_lobby_logs_in_first_and_the_server_uses_the_account_name(app, manager):
    register(app, "LEA")
    lobby = LobbyScene(app, create={"mode": "duel"})
    client = app.clients[-1]
    assert client.sent[0]["type"] == "login" and client.sent[1]["type"] == "create"
    lobby.update()
    assert lobby.in_party and client.player.account["name"] == "LEA"


def test_unknown_account_asks_for_a_new_name(app, manager, tmp_path):
    register(app, "LEA")
    monkey_accounts(manager, FileAccounts(tmp_path / "leer.json"))      # Server-Daten weg
    lobby = LobbyScene(app, create={"mode": "duel"})
    lobby.update()
    assert lobby.error == ACCOUNT_LOST and not app.settings.registered
    menu = MultiplayerMenuScene(app)
    menu.update()
    assert isinstance(menu.next_scene, NameScene) and menu.next_scene.error == ACCOUNT_LOST


def monkey_accounts(manager, accounts):
    manager.accounts = lambda: accounts


def test_bad_login_text_matches_the_server():
    assert BAD_LOGIN == server_accounts.BAD_LOGIN


# ------------------------------------------------------------------ Kronen im Menü
def test_menu_shows_the_current_crowns(app, manager):
    register(app, "LEA")
    for _ in range(4):
        manager.accounts().add_win("LEA")
    menu = MultiplayerMenuScene(app)
    menu.update()
    assert app.settings.crowns == 4 and menu.account_client is None        # nach der Antwort getrennt
    render(menu)
    assert labels(menu) == ["PARTY ERSTELLEN", "PARTY BEITRETEN", "SPIND", "SERVER: DIESER PC"]
    menu.menu.selected = 2
    key(menu, pygame.K_RETURN)
    assert isinstance(menu.next_scene, LockerScene)


def labels(menu):
    return [label for label, _ in menu.menu.items]


# ------------------------------------------------------------------ Spind
def open_locker(app, manager, crowns=0, crown=False) -> LockerScene:
    register(app, "LEA")
    account = manager.accounts().load("LEA")
    account.update(crowns=crowns, crown=crown)
    manager.accounts().save(account)
    locker = LockerScene(app)
    locker.update()
    assert locker.ready
    return locker


def select(locker, item):
    locker.selected = ITEM_ORDER.index(item)
    key(locker, pygame.K_RETURN)
    locker.update()


def test_buying_puts_the_item_on(app, manager):
    locker = open_locker(app, manager, crowns=10)
    render(locker)
    select(locker, "brille")
    assert "GEKAUFT" in locker.info
    locker.update()                                        # Antwort auf das automatische Anziehen
    assert app.settings.crowns == 5 and "brille" in app.settings.owned
    assert app.settings.worn_outfit() == ["brille"]
    assert manager.accounts().load("LEA")["outfit"] == ["brille"]
    select(locker, "brille")                               # nochmal: ausziehen
    assert app.settings.worn_outfit() == []
    select(locker, "brille")
    assert app.settings.worn_outfit() == ["brille"]
    render(locker)


def test_not_enough_crowns(app, manager):
    locker = open_locker(app, manager, crowns=2)
    select(locker, "zylinder")
    assert "FEHLEN NOCH 13 KRONEN" in locker.error
    assert app.settings.owned == [] and not locker.busy


def test_one_hat_at_a_time_and_the_crown_covers_it(app, manager):
    locker = open_locker(app, manager, crowns=50, crown=True)
    for item in ("cap", "stirnband"):
        select(locker, item)
        locker.update()
    assert app.settings.outfit == ["stirnband"]                       # Kopf: nur eines
    assert app.settings.worn_outfit() == ["krone"]                    # die Krone verdeckt es
    render(locker)


def test_locker_works_offline_as_a_view(app, monkeypatch):
    class Offline:
        state, error = MultiplayerClient.FAILED, "weg"

        def __init__(self, *_): pass
        def send(self, message): pass
        def poll(self): return []
        def close(self): pass
    monkeypatch.setattr("client.scenes.online_scenes.new_client", Offline)
    app.settings.account_token, app.settings.crowns = "abc", 99
    locker = LockerScene(app)
    locker.update()
    select(locker, "cap")
    assert "OHNE VERBINDUNG" in locker.error
    render(locker)
    key(locker, pygame.K_ESCAPE)
    assert isinstance(locker.next_scene, MultiplayerMenuScene)


# ------------------------------------------------------------------ am Boxer
def test_skin_names_carry_the_outfit():
    assert player_colors.skin_name("player", "rot", ["krone", "brille"]) == "player-rot~brille+krone"
    assert player_colors.skin_name("player", "rot", ["quatsch"]) == "player-rot"
    skin = get_skin("player-rot~brille+krone")
    assert skin.outfit == ("brille", "krone") and skin.gloves == get_skin("player-rot").gloves


def test_accessories_change_the_sprite(app):
    plain = app.sprites.frame("player-rot", "idle_0")
    for item in [*accessories.ITEMS, accessories.CROWN]:
        dressed = app.sprites.frame(f"player-rot~{item}", "idle_0")
        assert pygame.image.tobytes(dressed, "RGBA") != pygame.image.tobytes(plain, "RGBA"), item
    robot = app.sprites.frame("ai~krone", "idle_0")
    assert pygame.image.tobytes(robot, "RGBA") != pygame.image.tobytes(app.sprites.frame("ai", "idle_0"), "RGBA")


def test_crown_is_worn_against_the_ai(app):
    from client.scenes.fight_scene import FightScene
    app.settings.crown, app.settings.owned, app.settings.outfit = True, ["brille"], ["brille"]
    fight = FightScene(app)
    assert fight.skins[0].endswith("~brille+krone")
    fight.ai.close()


def test_online_fight_shows_both_outfits(app):
    class Quiet:
        state, error = MultiplayerClient.CONNECTED, ""
        def send(self, message): pass
        def poll(self): return []
        def close(self): pass
    fight = OnlineFightScene(app, Quiet(), role=0, code="1234", colors=["rot", "blau"],
                             outfits=[["krone"], ["cap", "brille"]])
    assert fight.skins == ("player-rot~krone", "player2-blau~brille+cap")
    render(fight)
    fight = OnlineFightScene(app, Quiet(), role=0, code="1234", colors=["rot", "blau"])   # alter Server
    assert fight.skins == ("player-rot", "player2-blau")


def test_settings_remember_the_account(app):
    settings = app.settings
    settings.account_token = "abc123"
    settings.remember_account({"crowns": 7, "crown": True, "owned": ["cap", "quatsch"],
                               "chosen": ["cap"], "outfit": ["krone"]})
    settings.save()
    loaded = Settings.load()
    assert (loaded.crowns, loaded.crown, loaded.owned, loaded.outfit) == (7, True, ["cap"], ["cap"])
    assert loaded.worn_outfit() == ["krone"]
    loaded.reset()
    assert loaded.registered and loaded.crowns == 7
    loaded.forget_account()
    assert not loaded.registered and loaded.outfit == []


def test_preview_shows_the_selected_item_on_the_boxer(app, manager):
    from tests.test_online_ui import render
    locker = open_locker(app, manager, crowns=3, crown=True)
    app.settings.owned, app.settings.outfit = ["brille"], ["brille"]
    locker.selected = ITEM_ORDER.index("zylinder")              # nicht gekauft: trotzdem anprobieren
    assert locker.trying_on and locker.preview_outfit() == ["zylinder", "brille"]   # Mütze statt Krone
    render(locker)
    locker.selected = ITEM_ORDER.index("guertel")               # Bauch: Krone bleibt auf
    assert locker.preview_outfit() == ["krone", "brille", "guertel"]
    locker.selected = ITEM_ORDER.index("brille")                # trägt er schon: normale Ansicht
    assert not locker.trying_on and locker.preview_outfit() == app.settings.worn_outfit()
    assert app.settings.outfit == ["brille"] and app.settings.owned == ["brille"]  # nichts geändert
