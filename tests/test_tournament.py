"""Tests für öffentliche/private Partys, Spielernamen, Turniere und die Server-Webseite."""

import json
import urllib.request

import pytest

from server import website
from server.multiplayer_rooms import Party, PartyManager, Player, Tournament, clean_name
from shared import config, netplay
from shared.pixel_glyphs import GLYPHS
from tests.test_multiplayer import server_address  # noqa: F401  (Fixture: echter Server im Thread)


class FakePlayer(Player):
    def __init__(self, name=None):
        self.sent = []
        super().__init__(self.sent.append)
        self.wanted_name = name

    def last(self, kind):
        return [m for m in self.sent if m["type"] == kind][-1]

    def count(self, kind):
        return sum(m["type"] == kind for m in self.sent)


def create(manager, name="HENRY", **options):
    player = FakePlayer()
    manager.connect(player)
    manager.handle(player, {"type": "create", "name": name, **options})
    return player


def join(manager, code, name):
    player = FakePlayer()
    manager.connect(player)
    manager.handle(player, {"type": "join", "code": code, "name": name})
    return player


def finish_running_matches(manager, tournament, winner_role=0):
    """Beendet alle laufenden Kämpfe der aktuellen Runde per K.O. (links gewinnt)."""
    for fixture in tournament.rounds[tournament.round_index]:
        if fixture.match is not None and not fixture.decided:
            fixture.match.engine.fighters[1 - winner_role].hp = 0.0
            fixture.match.engine._finish(winner_role, "KO", [])
    manager.tick_all()


def skip_break(manager, tournament):
    for _ in range(tournament.countdown):
        manager.tick_all()


# ------------------------------------------------------------- Namen
def test_names_are_cleaned():
    assert clean_name("  henry  ") == "HENRY"
    assert clean_name("Max<script>") == "MAXSCRIPT"
    assert clean_name("EinSehrLangerName") == "EINSEHRLAN"
    assert clean_name("") == "SPIELER" and clean_name(None) == "SPIELER"
    assert clean_name("größe") == "GRÖSSE"


def test_start_message_tells_the_opponents_name():
    manager = PartyManager(seed=1)
    host = create(manager, "Henry")
    guest = join(manager, host.last("party")["code"], "Max")
    assert host.last("start")["opponent"] == "MAX" and guest.last("start")["opponent"] == "HENRY"


# ------------------------------------------------- öffentlich / privat
def test_private_party_is_not_listed_but_joinable_by_code():
    manager = PartyManager(seed=2)
    host = create(manager, "Henry")                      # ohne Angabe: privat
    assert host.last("party")["public"] is False
    assert manager.public_rooms() == []
    guest = join(manager, host.last("party")["code"], "Max")
    assert guest.last("start")


def test_public_party_appears_in_the_list_until_it_is_full():
    manager = PartyManager(seed=3)
    host = create(manager, "Henry", public=True)
    code = host.last("party")["code"]
    viewer = FakePlayer()
    manager.handle(viewer, {"type": "list"})
    assert viewer.last("list")["rooms"] == [
        {"code": code, "mode": "duel", "host": "HENRY", "players": 1, "size": 2,
         "powerups": False}]
    join(manager, code, "Max")
    manager.handle(viewer, {"type": "list"})
    assert viewer.last("list")["rooms"] == []            # voll -> nicht mehr in der Liste


def test_list_shows_duels_and_tournaments():
    manager = PartyManager(seed=4)
    create(manager, "A", public=True)
    create(manager, "B", public=True, mode="tournament", size=8)
    create(manager, "C", public=False, mode="tournament")
    rooms = manager.public_rooms()
    assert [(r["mode"], r["host"], r["players"], r["size"]) for r in rooms] == [
        ("duel", "A", 1, 2), ("tournament", "B", 1, 8)]


# ---------------------------------------------------------------- Turnier
def test_tournament_waits_and_starts_when_full():
    manager = PartyManager(seed=5)
    host = create(manager, "Henry", mode="tournament", size=4)
    code = host.last("tournament")["code"]
    assert host.last("tournament")["state"] == "waiting" and host.last("tournament")["you"] == "HENRY"
    others = [join(manager, code, name) for name in ("Max", "Lea")]
    assert host.last("tournament")["players"] == ["HENRY", "MAX", "LEA"]
    assert host.count("start") == 0
    others.append(join(manager, code, "Tom"))            # vierter Spieler: es geht los
    tournament = manager.tournaments[code]
    assert tournament.state == "running" and len(tournament.rounds) == 2
    assert all(p.count("start") == 1 for p in [host] + others)
    assert host.last("start")["mode"] == "tournament" and host.last("start")["round"] == "HALBFINALE"
    late = join(manager, code, "Zu spät")
    assert late.last("error")["message"] == "Turnier läuft schon"


def test_full_tournament_runs_to_a_champion(monkeypatch):
    monkeypatch.setattr(config, "TOURNAMENT_BREAK_SECONDS", 1)
    manager = PartyManager(seed=6)
    host = create(manager, "Henry", mode="tournament", size=4)
    code = host.last("tournament")["code"]
    players = [host] + [join(manager, code, name) for name in ("Max", "Lea", "Tom")]
    tournament = manager.tournaments[code]

    finish_running_matches(manager, tournament)          # beide Halbfinals: links gewinnt
    semi = host.last("tournament")["rounds"][0]
    assert all(f["decided"] and f["winner"] == "a" and f["note"] == "K.O." for f in semi)
    assert host.last("tournament")["next_in"] == 1       # Pause bis zum Finale
    finalists = {f["a"] for f in semi}
    skip_break(manager, tournament)
    final = host.last("tournament")["rounds"][1][0]
    assert {final["a"], final["b"]} == finalists and final["live"]
    in_final = [p for p in players if p.name in finalists]
    assert all(p.count("start") == 2 and p.last("start")["round"] == "FINALE" for p in in_final)
    assert all(p.count("start") == 1 for p in players if p.name not in finalists)

    finish_running_matches(manager, tournament)
    update = host.last("tournament")
    assert update["state"] == "finished" and update["champion"] == final["a"]
    assert manager.stats["tournaments_finished"] == 1 and manager.stats["matches_played"] == 3
    assert manager.stats["knockouts"] == 3


def test_host_can_start_early_and_free_places_become_byes():
    manager = PartyManager(seed=7)
    host = create(manager, "Henry", mode="tournament", size=8)
    code = host.last("tournament")["code"]
    guests = [join(manager, code, name) for name in ("Max", "Lea")]
    manager.handle(guests[0], {"type": "start_tournament"})
    assert guests[0].last("error")["message"] == "Nur der Ersteller kann starten"
    manager.handle(host, {"type": "start_tournament"})
    tournament = manager.tournaments[code]
    first = host.last("tournament")["rounds"][0]
    assert len(first) == 2                                # 3 Spieler -> Baum mit 4 Plätzen
    byes = [f for f in first if f["note"] == "FREILOS"]
    assert len(byes) == 1 and byes[0]["decided"] and byes[0]["winner"] == "a"
    assert sum(p.count("start") for p in [host] + guests) == 2   # nur ein echter Kampf
    lonely = create(manager, "Solo", mode="tournament")
    manager.handle(lonely, {"type": "start_tournament"})
    assert lonely.last("error")["message"] == "Mindestens 2 Spieler nötig"
    assert tournament.state == "running"


def test_sixteen_player_tournament_runs_to_the_end(monkeypatch):
    monkeypatch.setattr(config, "TOURNAMENT_BREAK_SECONDS", 1)
    manager = PartyManager(seed=16)
    host = create(manager, "P0", mode="tournament", size=16)
    code = host.last("tournament")["code"]
    assert host.last("tournament")["size"] == 16
    guests = [join(manager, code, f"P{i}") for i in range(1, 16)]   # voll -> startet von selbst
    tournament = manager.tournaments[code]
    assert tournament.state == "running"
    assert [len(r) for r in tournament.rounds] == [8, 4, 2, 1]
    assert sum(p.count("start") for p in [host] + guests) == 16      # 8 Kämpfe gleichzeitig
    names = []
    while tournament.state == "running":
        fixtures = tournament.rounds[tournament.round_index]
        names.append(next(f.match for f in fixtures if f.match).info["round"])
        finish_running_matches(manager, tournament)
        skip_break(manager, tournament)
    assert names == ["ACHTELFINALE", "VIERTELFINALE", "HALBFINALE", "FINALE"]
    assert tournament.champion is not None and len(fixtures) == 1


def test_leaving_during_a_tournament_match_is_a_forfeit(monkeypatch):
    monkeypatch.setattr(config, "TOURNAMENT_BREAK_SECONDS", 1)
    manager = PartyManager(seed=8)
    host = create(manager, "Henry", mode="tournament", size=4)
    code = host.last("tournament")["code"]
    players = [host] + [join(manager, code, name) for name in ("Max", "Lea", "Tom")]
    tournament = manager.tournaments[code]
    fixture = tournament.rounds[0][0]
    quitter, lucky = fixture.a.player, fixture.b.player
    manager.disconnect(quitter)
    assert lucky.last("forfeit_win")
    manager.tick_all()
    view = lucky.last("tournament")["rounds"][0][0]
    assert view["winner"] == "b" and view["note"] == "AUFGABE"
    assert quitter.room is None and manager.stats["matches_played"] == 0   # zählt nicht als Kampf
    assert players


def test_draw_in_a_tournament_is_decided_by_health():
    manager = PartyManager(seed=9)
    host = create(manager, "Henry", mode="tournament", size=4)
    code = host.last("tournament")["code"]
    for name in ("Max", "Lea", "Tom"):
        join(manager, code, name)
    match = manager.tournaments[code].rounds[0][0].match
    match.engine.fighters[0].hp, match.engine.fighters[1].hp = 40.0, 70.0
    match.engine._finish(None, "PUNKTE", [])
    assert match.winner_role(manager.rng) == 1            # rechts hat mehr Lebenspunkte


def test_same_names_are_made_distinguishable():
    manager = PartyManager(seed=10)
    host = create(manager, "Spieler", mode="tournament", size=4)
    twin = join(manager, host.last("tournament")["code"], "Spieler")
    assert twin.last("tournament")["players"] == ["SPIELER", "SPIELER 2"]
    assert twin.last("tournament")["you"] == "SPIELER 2"


def test_empty_tournament_is_removed():
    manager = PartyManager(seed=11)
    host = create(manager, "Henry", mode="tournament")
    code = host.last("tournament")["code"]
    guest = join(manager, code, "Max")
    manager.disconnect(host)
    assert guest.last("tournament")["host"] == "MAX"     # der Nächste wird Ersteller
    manager.disconnect(guest)
    assert code not in manager.tournaments


# ---------------------------------------------------------- Statistik + Webseite
def test_live_stats_count_players_parties_and_matches():
    manager = PartyManager(seed=12)
    host = create(manager, "Henry", public=True)
    stats = manager.live_stats()
    assert (stats["players_online"], stats["duels"], stats["matches_running"]) == (1, 1, 0)
    assert stats["public_rooms"][0]["host"] == "HENRY"
    guest = join(manager, host.last("party")["code"], "Max")
    stats = manager.live_stats()
    assert (stats["players_online"], stats["matches_running"], stats["peak_players"]) == (2, 1, 2)
    party = manager.parties[host.last("party")["code"]]
    party.engine._finish(0, "KO", [])
    manager.tick_all()
    manager.tick_all()                                   # zählt nur einmal
    assert manager.live_stats()["matches_played"] == 1 and manager.live_stats()["knockouts"] == 1
    manager.drop(guest)
    assert manager.live_stats()["players_online"] == 1
    json.dumps(manager.live_stats())                     # muss als JSON verschickbar sein


def test_page_uses_the_game_palette_and_pixel_font():
    page = website.render_page()
    assert config.GAME_TITLE in page and "__" not in page.split("<script>")[0]
    assert "--yellow: #fad65a" in page                   # Farbe aus der Spiel-Palette
    glyphs = json.loads(page.split("const GLYPHS = ")[1].split(";\n")[0])
    assert glyphs == GLYPHS
    assert "/api/stats" in page and "http://" not in page.replace("http://www.w3.org", "")


def test_web_routes_of_the_real_server(server_address):  # noqa: F811
    def get(path):
        with urllib.request.urlopen(f"http://{server_address}{path}", timeout=5) as response:
            return response.status, response.headers.get_content_type(), response.read().decode("utf-8")

    status, content_type, body = get("/")
    assert status == 200 and content_type == "text/html" and "Mehrspieler-Server" in body
    status, content_type, body = get("/api/stats")
    stats = json.loads(body)
    assert content_type == "application/json" and stats["game"] == netplay.GAME_ID
    assert stats["players_online"] == 0 and stats["public_rooms"] == []
    assert get("/healthz")[2] == "OK\n"
    status, content_type, body = get("/favicon.svg")
    assert content_type == "image/svg+xml" and body.startswith("<svg")
    with pytest.raises(urllib.error.HTTPError) as error:
        get("/gibts-nicht")
    assert error.value.code == 404


def test_rooms_have_expected_types():
    manager = PartyManager(seed=13)
    duel = create(manager, "A")
    cup = create(manager, "B", mode="tournament")
    assert isinstance(duel.room, Party) and isinstance(cup.room, Tournament)
