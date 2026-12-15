"""Tests: einmalige Namen (Konten), Kronen, Krone für Turniersieger, Spind (kaufen, anziehen)."""

import pytest

from server.accounts import BAD_LOGIN, NAME_TAKEN, FileAccounts, sqlite_accounts
from server.multiplayer_rooms import PartyManager, Player
from shared import accessories


@pytest.fixture(params=["datei", "datenbank"])
def accounts(request, tmp_path):
    if request.param == "datei":
        return FileAccounts(tmp_path / "spieler.json")
    return sqlite_accounts(tmp_path / "spieler.db")


class FakePlayer(Player):
    def __init__(self):
        self.sent = []
        super().__init__(self.sent.append)

    def last(self, kind):
        return next((m for m in reversed(self.sent) if m.get("type") == kind), None)


@pytest.fixture
def manager(accounts, monkeypatch):
    manager = PartyManager(seed=1, accounts=accounts)
    monkeypatch.setattr(PartyManager, "background", staticmethod(lambda function, *args: function(*args)))
    return manager


def signed_in(manager, name):
    player = FakePlayer()
    manager.handle(player, {"type": "register", "name": name})
    return player, player.last("account")["token"]


# ------------------------------------------------------------------ Namen
def test_names_are_unique_and_protected_by_a_token(accounts):
    account, error = accounts.register("Henry")
    assert error == "" and account["name"] == "HENRY" and len(account["token"]) == 32
    assert accounts.register("henry") == (None, NAME_TAKEN)              # gleich, nur klein geschrieben
    assert accounts.login("HENRY", account["token"])["name"] == "HENRY"
    assert accounts.login("HENRY", "falsch") is None and accounts.login("MAX", account["token"]) is None
    assert accounts.register("x")[0] is None                              # zu kurz


def test_login_over_the_server_sets_the_fixed_name(manager):
    player, token = signed_in(manager, "Lea")
    other = FakePlayer()
    manager.handle(other, {"type": "register", "name": "LEA"})
    assert other.last("account_error")["message"] == NAME_TAKEN
    again = FakePlayer()
    manager.handle(again, {"type": "login", "name": "LEA", "token": "falsch"})
    assert again.last("account_error")["message"] == BAD_LOGIN
    manager.handle(again, {"type": "login", "name": "LEA", "token": token})
    assert again.last("account")["name"] == "LEA" and "token" not in again.last("account")
    manager.handle(again, {"type": "create", "name": "JEMAND ANDERES"})  # Name kommt aus dem Konto
    assert again.name == "LEA"


# ------------------------------------------------------------------ Kronen
def duel(manager, host, guest):
    manager.handle(host, {"type": "create"})
    manager.handle(guest, {"type": "join", "code": host.last("party")["code"]})
    return manager.parties[host.last("party")["code"]]


def test_winning_online_gives_a_crown_but_not_by_forfeit(manager, accounts):
    host, _ = signed_in(manager, "HENRY")
    guest, _ = signed_in(manager, "MAX")
    party = duel(manager, host, guest)
    party.engine._finish(0, "KO", [])
    manager.tick_all()
    assert accounts.load("HENRY")["crowns"] == 1 and accounts.load("MAX")["crowns"] == 0
    manager.handle(host, {"type": "rematch"})
    manager.handle(guest, {"type": "rematch"})                          # neuer Kampf ...
    party.match.forfeit(1)                                              # ... MAX gibt auf
    manager.remember(party.match)
    assert accounts.load("HENRY")["crowns"] == 1                        # Aufgabe zählt nicht


def test_tournament_winner_wears_the_crown_until_losing_one(manager, accounts):
    players = [signed_in(manager, name)[0] for name in ("ANNA", "BEN", "CARL", "DORA")]
    manager.handle(players[0], {"type": "create", "mode": "tournament", "size": 4})
    code = players[0].last("tournament")["code"]
    for player in players[1:]:
        manager.handle(player, {"type": "join", "code": code})
    tournament = manager.tournaments[code]
    for _ in range(2):
        for fixture in tournament.rounds[tournament.round_index]:
            if fixture.match and not fixture.decided:
                fixture.match.engine._finish(0, "KO", [])
        manager.tick_all()
        tournament.countdown = min(tournament.countdown, 1)
        manager.tick_all()
    champion = tournament.champion.name
    assert accounts.load(champion)["crown"] is True and accounts.load(champion)["tournaments"] == 1
    assert accounts.load(champion)["crowns"] == 2                       # 2 gewonnene Turnierkämpfe
    assert sum(accounts.load(n)["crown"] for n in ("ANNA", "BEN", "CARL", "DORA")) == 1
    accounts.tournament_result(champion, False)                         # nächstes Turnier verloren
    assert accounts.load(champion)["crown"] is False


def test_beating_the_crown_holder_takes_the_crown(manager, accounts):
    """Fehler aus dem Spiel: Der Kronenträger verlor, trug die Krone im nächsten Kampf aber noch."""
    host, _ = signed_in(manager, "HENRY")
    guest, _ = signed_in(manager, "MAX")
    account = accounts.load("MAX")
    account["crown"] = True
    accounts.save(account)
    guest.account.update(account)                                       # MAX trägt die Krone
    party = duel(manager, host, guest)
    assert party.match.outfits == [[], ["krone"]]
    party.engine._finish(0, "KO", [])                                   # HENRY gewinnt
    manager.tick_all()
    assert accounts.load("HENRY")["crown"] is True and accounts.load("MAX")["crown"] is False
    manager.handle(host, {"type": "rematch"})
    manager.handle(guest, {"type": "rematch"})                          # gleiche Verbindung, nächster Kampf
    assert party.match.outfits == [["krone"], []]


def test_start_message_carries_both_outfits(manager, accounts):
    host, _ = signed_in(manager, "HENRY")
    account = accounts.load("HENRY")
    account.update(crowns=10, crown=True)
    accounts.save(account)
    manager.handle(host, {"type": "account"})                             # neu laden
    manager.handle(host, {"type": "buy", "item": "brille"})
    manager.handle(host, {"type": "equip", "outfit": ["brille", "cap"]})  # Cap nicht gekauft
    guest, _ = signed_in(manager, "MAX")
    duel(manager, host, guest)
    assert host.last("start")["outfits"] == [["krone", "brille"], []]


# ------------------------------------------------------------------ Spind
def test_buying_and_equipping(manager, accounts):
    player, _ = signed_in(manager, "HENRY")
    manager.handle(player, {"type": "buy", "item": "cap"})
    assert player.last("account_error")["message"] == "Zu wenige Kronen"
    account = accounts.load("HENRY")
    account["crowns"] = accessories.price("cap") + 1
    accounts.save(account)
    manager.handle(player, {"type": "buy", "item": "cap"})
    reply = player.last("account")
    assert reply["owned"] == ["cap"] and reply["crowns"] == 1 and reply["bought"] == "cap"
    manager.handle(player, {"type": "buy", "item": "cap"})
    assert player.last("account_error")["message"] == "Hast du schon"
    manager.handle(player, {"type": "equip", "outfit": ["cap", "zylinder"]})
    assert player.last("account")["outfit"] == ["cap"]                   # Zylinder nicht gekauft


def test_outfit_rules():
    assert accessories.clean_outfit(["cap", "zylinder", "brille"]) == ["cap", "brille"]   # ein Kopf-Teil
    assert accessories.clean_outfit(["cap", "brille"], crown=True) == ["krone", "brille"]  # Krone verdrängt Cap
    assert accessories.clean_outfit(["gibts-nicht"]) == []


def test_without_login_no_shop():
    manager = PartyManager(seed=2, accounts=FileAccounts("unbenutzt.json"))
    player = FakePlayer()
    manager.handle(player, {"type": "buy", "item": "cap"})
    assert player.last("account_error")["message"] == "Bitte zuerst anmelden"
