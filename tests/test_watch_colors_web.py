"""Tests: Zuschauen im Turnier, Spielerfarben, Live-Daten und Verlauf für die Webseite,
ESC im Hauptmenü, nur ein Zurück-Knopf, Rundenzeit."""

import os

import pygame
import pytest

from client import mouse
from client.app import App
from client.render.sprites import SpriteBank, get_skin
from client.scenes.fight_scene import FightScene
from client.scenes.menus import DifficultyScene, TitleScene
from client.scenes.online_scenes import (MultiplayerMenuScene, OnlineFightScene, SpectateScene,
                                         TournamentScene)
from client.scenes.settings_scene import KeybindScene, SettingsScene
from server.multiplayer_rooms import PartyManager, Player
from server.website import render_page
from shared import config, netplay, palette, player_colors
from tests.test_online_ui import FakeClient, key, render


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    application = App()
    application.use_server = False
    application.settings.name_chosen = True
    return application


class FakePlayer(Player):
    def __init__(self, name, color="blau"):
        self.sent = []
        super().__init__(self.sent.append)
        self.name, self.color = name, color

    def last(self, kind):
        return next((m for m in reversed(self.sent) if m.get("type") == kind), None)

    def count(self, kind):
        return sum(m.get("type") == kind for m in self.sent)


def running_tournament(manager, colors=("rot", "blau", "gelb", "gruen")):
    names = ("HENRY", "MAX", "LEA", "TOM")
    players = [FakePlayer(n, c) for n, c in zip(names, colors)]
    manager.handle(players[0], {"type": "create", "mode": "tournament", "size": 4, "name": "HENRY",
                                "color": colors[0]})
    code = players[0].last("tournament")["code"]
    for player in players[1:]:
        manager.handle(player, {"type": "join", "code": code, "name": player.name, "color": player.color})
    return manager.tournaments[code], players


# ------------------------------------------------------------------ Regeln
def test_rounds_last_45_seconds():
    assert config.ROUND_SECONDS == 45


# ------------------------------------------------------------------ Farben
def test_colors_are_cleaned_and_resolved():
    assert player_colors.clean("lila") == "blau"
    assert player_colors.resolve("rot", "rot") == ("rot", "blau")
    assert player_colors.resolve("blau", "blau") == ("blau", "rot")
    assert player_colors.resolve("gelb", "gruen") == ("gelb", "gruen")
    assert player_colors.step("weiss", 1) == "blau"


def test_skin_takes_the_player_color():
    skin = get_skin("player-gruen")
    assert skin.gloves == palette.GREEN and skin.trunks == palette.GREEN
    robot = get_skin("ai-orange")
    assert robot.gloves == palette.ORANGE and robot.trunks == get_skin("ai").trunks
    SpriteBank(asset_dir=None).frame("player2-weiss", "idle_0")    # zeichnet ohne Fehler


def test_fight_against_volt_uses_my_color(app):
    app.settings.player_color = "rot"
    fight = FightScene(app)
    assert fight.skins == ("player-rot", "ai-gelb")
    assert fight.colors == (palette.RED, palette.YELLOW)
    app.settings.player_color = "gelb"                    # gleiche Farbe wie Volt: Volt weicht aus
    assert FightScene(app).skins[1] != "ai-gelb"
    fight.ai.close()


def test_server_sends_resolved_colors_with_the_start():
    manager = PartyManager(seed=1)
    host, guest = FakePlayer("HENRY"), FakePlayer("MAX")
    manager.handle(host, {"type": "create", "name": "HENRY", "color": "gruen"})
    manager.handle(guest, {"type": "join", "code": host.last("party")["code"], "name": "MAX",
                           "color": "gruen"})
    assert host.last("start")["colors"] == ["gruen", "rot"] == guest.last("start")["colors"]
    manager.handle(FakePlayer("X"), {"type": "create", "name": "X", "color": "nicht da"})


def test_online_fight_shows_the_server_colors(app):
    fight = OnlineFightScene(app, FakeClient(), role=1, code="1234", opponent="MAX",
                             colors=["orange", "weiss"])
    assert fight.skins == ("player-orange", "player2-weiss")
    assert fight.colors == (palette.ORANGE, palette.WHITE)
    render(fight)


def test_name_screen_picks_a_color(app):
    from client.scenes.online_scenes import NameScene
    scene = NameScene(app)
    key(scene, pygame.K_RIGHT)
    assert scene.color == "rot"
    mouse.begin_frame(scene)
    render(scene, ticks=1)
    swatches = [s for s in mouse.spots() if s.action is not None]
    assert len(swatches) == len(player_colors.KEYS)
    swatches[2].action()
    key(scene, pygame.K_RETURN)
    assert app.settings.player_color == "gruen"


def test_tournament_snapshot_has_colors():
    tournament, players = running_tournament(PartyManager(seed=2))
    assert players[0].last("tournament")["colors"] == {"HENRY": "rot", "MAX": "blau", "LEA": "gelb",
                                                       "TOM": "gruen"}


# ------------------------------------------------------------------ Zuschauen
def test_eliminated_player_can_watch_a_live_fight():
    manager = PartyManager(seed=3)
    tournament, players = running_tournament(manager)
    fixtures = tournament.rounds[0]
    first, second = fixtures
    first.match.engine._finish(0, "KO", [])
    manager.tick_all()                                   # erster Kampf entschieden
    loser = first.b.player
    assert loser.match is None
    manager.handle(loser, {"type": "watch", "fixture": 0})     # schon vorbei
    assert "vorbei" in loser.last("error")["message"]
    manager.handle(loser, {"type": "watch", "fixture": 1})
    watching = loser.last("watching")
    assert watching["names"] == [second.a.name, second.b.name] and watching["colors"] == second.match.colors
    before = loser.count("state")
    manager.tick_all()
    assert loser.count("state") == before + 1             # bekommt jetzt die Zustände des Kampfs
    assert manager.live_stats()["live_matches"][0]["spectators"] == 1
    manager.handle(loser, {"type": "unwatch"})
    manager.tick_all()
    assert loser.count("state") == before + 1


def test_fighting_players_cannot_watch_and_watching_ends_with_the_own_fight():
    manager = PartyManager(seed=4)
    tournament, players = running_tournament(manager)
    fighter = tournament.rounds[0][0].a.player
    manager.handle(fighter, {"type": "watch", "fixture": 1})
    assert fighter.last("error") and fighter.watching is None
    # Zuschauen endet, wenn der Kampf vorbei ist
    first, second = tournament.rounds[0]
    first.match.engine._finish(0, "KO", [])
    manager.tick_all()
    winner = first.a.player
    manager.handle(winner, {"type": "watch", "fixture": 1})
    assert winner.watching is second.match
    second.match.engine._finish(0, "KO", [])
    manager.tick_all()
    assert winner.watching is None and "stats" in winner.last("state")


def test_tournament_scene_offers_live_fights(app):
    tournament, players = running_tournament(PartyManager(seed=5))
    first = tournament.rounds[0][0]
    me = first.a.name
    state = {**players[0].last("tournament"), "you": me}
    client = FakeClient()
    scene = TournamentScene(app, client, state)
    assert scene.watchable() == [1]                      # nicht mein eigener Kampf
    mouse.begin_frame(scene)
    render(scene, ticks=1)
    spots = [s for s in mouse.spots() if s.action is not None]
    assert len(spots) == 1
    key(scene, pygame.K_RETURN)
    assert client.sent[-1] == {"type": "watch", "fixture": 1}
    assert isinstance(scene.next_scene, SpectateScene)


def test_spectate_scene_shows_the_fight_and_goes_back(app):
    tournament, players = running_tournament(PartyManager(seed=6))
    state = {**players[0].last("tournament"), "you": "ZUSCHAUER"}
    client = FakeClient()
    scene = SpectateScene(app, client, state, 0)
    fixture = state["rounds"][0][0]
    assert scene.names == (fixture["a"], fixture["b"])
    client.inbox.append({"type": "watching", "fixture": 0, "names": ["A", "B"], "colors": ["gelb", "rot"]})
    engine = tournament.rounds[0][0].match.engine
    client.inbox.append(netplay.snapshot(engine, []))
    render(scene)
    assert scene.names == ("A", "B") and scene.skins == ("player-gelb", "player2-rot")
    key(scene, pygame.K_j)                               # Zuschauer schlagen nicht
    assert not [m for m in client.sent if m["type"] == "press"]
    key(scene, pygame.K_ESCAPE)
    assert client.sent[-1] == {"type": "unwatch"} and isinstance(scene.next_scene, TournamentScene)


def test_spectator_returns_to_the_bracket_after_the_ko(app):
    tournament, players = running_tournament(PartyManager(seed=7))
    state = {**players[0].last("tournament"), "you": "ZUSCHAUER"}
    client = FakeClient()
    scene = SpectateScene(app, client, state, 0)
    engine = tournament.rounds[0][0].match.engine
    engine._finish(0, "KO", [])
    client.inbox.append(netplay.snapshot(engine, []))
    for _ in range(config.KO_SCENE_DELAY_TICKS + 2):
        scene.update()
    back = scene.next_scene
    assert isinstance(back, TournamentScene) and "GEWONNEN" in back.notice


def test_own_fight_start_switches_from_watching(app):
    tournament, players = running_tournament(PartyManager(seed=8))
    client = FakeClient()
    scene = SpectateScene(app, client, {**players[0].last("tournament"), "you": "HENRY"}, 0)
    client.inbox.append({"type": "start", "role": 1, "opponent": "LEA", "colors": ["gelb", "rot"],
                         "round": "FINALE"})
    scene.update()
    assert type(scene.next_scene) is OnlineFightScene and scene.next_scene.role == 1


# ------------------------------------------------------------------ Webseite
def test_live_stats_include_running_fights_and_history():
    manager = PartyManager(seed=9)
    host, guest = FakePlayer("HENRY", "gruen"), FakePlayer("MAX", "rot")
    manager.handle(host, {"type": "create", "name": "HENRY", "color": "gruen"})
    code = host.last("party")["code"]
    manager.handle(guest, {"type": "join", "code": code, "name": "MAX", "color": "rot"})
    manager.tick_all()
    live = manager.live_stats()["live_matches"]
    assert len(live) == 1 and live[0]["names"] == ["HENRY", "MAX"] and live[0]["colors"] == ["gruen", "rot"]
    assert live[0]["hp"] == [config.MAX_HP, config.MAX_HP] and live[0]["code"] == code
    party = manager.parties[code]
    party.engine.fighters[0].stats.punches_thrown = 10
    party.engine.fighters[0].stats.punches_landed = 4
    party.engine._finish(0, "KO", [])
    manager.tick_all()
    stats = manager.live_stats()
    assert stats["live_matches"] == []
    entry = stats["history"][0]
    assert entry["names"] == ["HENRY", "MAX"] and entry["winner"] == 0 and entry["reason"] == "KO"
    assert entry["stats"][0]["accuracy"] == 40 and entry["mode"] == "duel"


def test_tournament_views_for_the_website():
    manager = PartyManager(seed=10)
    tournament, players = running_tournament(manager)
    stats = manager.live_stats()
    assert stats["live_tournaments"][0]["code"] == tournament.code
    assert len(stats["live_matches"]) == 2
    for _ in range(2):                                   # beide Runden ausspielen
        for fixture in tournament.rounds[tournament.round_index]:
            if fixture.match and not fixture.decided:
                fixture.match.engine._finish(0, "KO", [])
        manager.tick_all()
        tournament.countdown = min(tournament.countdown, 1)
        manager.tick_all()
    stats = manager.live_stats()
    assert tournament.state == "finished"
    assert stats["tournament_history"][0]["champion"] == tournament.champion.name
    assert len(stats["history"]) == 3
    assert stats["history"][0]["round_name"] == "FINALE"


def test_page_has_live_and_history_sections():
    page = render_page()
    for text in ("Live-Kämpfe", "Verlauf", "Beendete Turniere", "showLive", "showHistory", "Einstellungen - Server"):
        assert text in page


# ------------------------------------------------------------------ Menüs
def test_escape_in_the_title_needs_a_second_press(app):
    title = TitleScene(app)
    key(title, pygame.K_ESCAPE)
    assert not title.quit_requested and title.quit_armed
    render(title)
    key(title, pygame.K_ESCAPE)
    assert title.quit_requested
    slow = TitleScene(app)
    key(slow, pygame.K_ESCAPE)
    for _ in range(TitleScene.QUIT_CONFIRM_TICKS + 1):
        slow.update()
    key(slow, pygame.K_ESCAPE)                           # zu lange gewartet: wieder nur Nachfrage
    assert not slow.quit_requested


@pytest.mark.parametrize("scene_class", [SettingsScene, KeybindScene, MultiplayerMenuScene, DifficultyScene])
def test_only_one_back_button(app, scene_class):
    scene = scene_class(app)
    mouse.begin_frame(scene)
    render(scene, ticks=1)
    backs = [s for s in mouse.spots() if s.keys == (pygame.K_ESCAPE,)]
    assert len(backs) == 1
    labels = [label for label, _ in getattr(scene, "menu", None).items] if hasattr(scene, "menu") else []
    assert "ZURÜCK" not in labels
    assert "back" not in getattr(scene, "ROWS", ())
