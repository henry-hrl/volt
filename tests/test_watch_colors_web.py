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
from client.scenes.online_scenes import (LobbyScene, MultiplayerMenuScene, OnlineFightScene,
                                         SpectateScene, TournamentScene)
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
def test_colors_are_cleaned_picked_and_resolved():
    import random
    assert player_colors.clean("lila") == "blau"
    assert player_colors.resolve("rot", "rot") == ("rot", "blau")
    assert player_colors.resolve("gelb", "gruen") == ("gelb", "gruen")
    rng = random.Random(1)
    taken = set()
    for _ in range(len(player_colors.KEYS)):            # 8 Farben: 8 Spieler ohne Duplikat
        taken.add(player_colors.pick(rng, taken))
    assert taken == set(player_colors.KEYS)
    assert player_colors.pick(rng, taken) in player_colors.KEYS


def test_skin_takes_the_player_color():
    skin = get_skin("player-gruen")
    assert skin.gloves == palette.GREEN and skin.trunks == palette.GREEN
    robot = get_skin("ai-orange")
    assert robot.gloves == palette.ORANGE and robot.trunks == get_skin("ai").trunks
    SpriteBank(asset_dir=None).frame("player2-weiss", "idle_0")    # zeichnet ohne Fehler


def test_fight_against_volt_gets_a_random_color(app):
    seen = set()
    for _ in range(30):
        fight = FightScene(app)
        assert fight.skins[1] == "ai-gelb" and fight.skins[0] != "player-gelb"   # nie Volts Farbe
        assert fight.colors[1] == palette.YELLOW
        seen.add(fight.skins[0])
        fight.ai.close()
    assert len(seen) > 1                                  # wirklich zufällig


def test_server_draws_different_random_colors_for_a_duel():
    for seed in range(20):
        manager = PartyManager(seed=seed)
        host, guest = FakePlayer("HENRY"), FakePlayer("MAX")
        manager.handle(host, {"type": "create", "name": "HENRY", "color": "gruen"})   # Wunsch zählt nicht
        manager.handle(guest, {"type": "join", "code": host.last("party")["code"], "name": "MAX"})
        colors = host.last("start")["colors"]
        assert colors == guest.last("start")["colors"] == [host.color, guest.color]
        assert colors[0] != colors[1]
        assert host.last("party")["color"] == host.color and guest.last("party")["color"] == guest.color


def test_online_fight_shows_the_server_colors(app):
    fight = OnlineFightScene(app, FakeClient(), role=1, code="1234", opponent="MAX",
                             colors=["orange", "weiss"])
    assert fight.skins == ("player-orange", "player2-weiss")
    assert fight.colors == (palette.ORANGE, palette.WHITE)
    render(fight)


def test_colors_cannot_be_chosen_in_the_game(app):
    from client.scenes.online_scenes import NameScene
    assert not hasattr(app.settings, "player_color")
    assert "color" not in SettingsScene.ROWS
    scene = NameScene(app)
    mouse.begin_frame(scene)
    render(scene, ticks=1)
    assert not [s for s in mouse.spots() if s.action is not None]       # keine Farbfelder


def test_tournament_gives_every_player_its_own_color():
    for seed in range(10):
        manager = PartyManager(seed=seed)
        players = [FakePlayer(f"P{i}") for i in range(8)]
        manager.handle(players[0], {"type": "create", "mode": "tournament", "size": 8, "name": "P0"})
        code = players[0].last("tournament")["code"]
        for player in players[1:7]:
            manager.handle(player, {"type": "join", "code": code, "name": player.name})
        colors = players[0].last("tournament")["colors"]
        assert len(colors) == 7 and len(set(colors.values())) == 7          # keine Duplikate
        assert colors == {p.name: p.color for p in players[:7]}


def test_lobby_and_fight_tell_me_my_color(app):
    client = FakeClient()
    lobby = LobbyScene(app, client=client)
    client.inbox.append({"type": "party", "code": "4821", "role": 0, "color": "orange"})
    render(lobby)
    assert lobby.color == "orange"
    fight = OnlineFightScene(app, FakeClient(), role=1, code="4821", opponent="MAX", colors=["blau", "grau"])
    assert fight.my_color_hint() == "DU BIST GRAU"
    render(fight)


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
    for text in ("Live-Kämpfe", "Verlauf", "Beendete Turniere", "showLive", "showHistory"):
        assert text in page
    for text in ("So spielst du mit", "Maus drauf", "Aktualisiert jede Sekunde", "Rot: Leben"):
        assert text not in page                         # übersichtlich: keine Anleitung, keine Erklärtexte
    assert 'bar(b, 1, "right-bar")' in page             # rechter Boxer in seiner eigenen Farbe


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


# ------------------------------------------------------------------ Webseite: Grafiken
def test_timeline_outcomes_and_leaders_for_the_charts():
    manager = PartyManager(seed=11)
    manager.sample(now=0.0)
    manager.sample(now=10.0)                             # zu früh: kein neuer Punkt
    manager.sample(now=31.0)
    assert len(manager.timeline) == 2 and set(manager.timeline[0]) == {"time", "players", "fights"}
    for winner, reason in ((0, "KO"), (0, "PUNKTE"), (1, "KO")):
        host, guest = FakePlayer("HENRY"), FakePlayer("MAX")
        manager.handle(host, {"type": "create", "name": "HENRY"})
        manager.handle(guest, {"type": "join", "code": host.last("party")["code"], "name": "MAX"})
        party = manager.parties[host.last("party")["code"]]
        party.engine._finish(winner, reason, [])
        manager.tick_all()
        manager.disconnect(host)
    stats = manager.live_stats()
    assert stats["outcomes"] == {"KO": 2, "PUNKTE": 1, "AUFGABE": 0}
    assert [(l["name"], l["wins"], l["fights"]) for l in stats["leaders"]] == [("HENRY", 2, 3), ("MAX", 1, 3)]
    assert stats["timeline"] == manager.timeline


def test_favicon_is_the_game_icon():
    svg = render_page()
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg">' in svg
    from server.website import favicon_svg
    icon = favicon_svg()
    assert icon.startswith("<svg") and palette.RED and "#d63840" in icon


def test_page_has_crowd_scoreboard_and_charts():
    page = render_page()
    for text in ('id="crowd"', "buildCrowd", 'id="activity"', "spark(", "rankedBars", "duelStats",
                 'id="outcomes"', 'id="leaders"', 'id="uptime"', 'id="download-link"'):
        assert text in page
