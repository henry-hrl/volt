"""Tests: Admin-Bereich (/admin) – Passwortschutz, Spieler verwalten, Live-Ansicht."""

import asyncio
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from client.scenes import online_scenes
from server import accounts as server_accounts
from server import admin
from tests.test_accounts import FakePlayer, accounts, manager, signed_in  # noqa: F401 (Fixtures)
from tests.test_multiplayer import server_address  # noqa: F401  (Fixture: echter Server im Thread)
from tests.test_tournament import create, join

PASSWORD = "geheim-admin"


@pytest.fixture
def admin_on(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORT", PASSWORD)


def call(manager, path, password=PASSWORD, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    headers = {admin.HEADER: password}
    return asyncio.run(admin.handle(f"/api/admin/{path}", query, headers, manager))


# ------------------------------------------------------------------ Passwort
def test_admin_is_off_without_a_password(manager):
    status, data = call(manager, "spieler")
    assert status == 503 and "aus" in data["error"]


def test_password_file_works_and_wrong_guesses_lock_the_door(manager, tmp_path):
    Path(admin.PASSWORD_FILE).write_text("# Kommentar\n" + PASSWORD + "\n", encoding="utf-8")
    assert call(manager, "spieler")[0] == 200
    for _ in range(admin.MAX_FAILURES):
        assert call(manager, "spieler", password="falsch")[0] == 401
    status, data = call(manager, "spieler")                   # jetzt auch mit richtigem Passwort zu
    assert status == 429 and "warten" in data["error"]


def test_password_file_is_never_committed():
    root = Path(__file__).resolve().parent.parent
    assert "admin_passwort.txt" in (root / ".gitignore").read_text(encoding="utf-8")


# ------------------------------------------------------------------ Spieler
def test_list_and_change_accounts(manager, accounts, admin_on):
    lea, _ = signed_in(manager, "LEA")
    manager.connect(lea)
    signed_in(manager, "MAX")
    status, data = call(manager, "spieler")
    assert status == 200 and [a["name"] for a in data["accounts"]] == ["LEA", "MAX"]
    assert data["accounts"][0]["online"] is True and data["items"]
    status, data = call(manager, "aktion", tun="kronen", name="LEA", wert="42")
    assert status == 200 and data["account"]["crowns"] == 42
    assert accounts.load("LEA")["crowns"] == 42 and lea.account["crowns"] == 42   # gilt sofort
    call(manager, "aktion", tun="krone", name="LEA", wert="1")
    assert accounts.load("LEA")["crown"] is True and lea.outfit == ["krone"]
    call(manager, "aktion", tun="geben", name="MAX", wert="cap")
    assert accounts.load("MAX")["owned"] == ["cap"]
    call(manager, "aktion", tun="nehmen", name="MAX", wert="cap")
    assert accounts.load("MAX")["owned"] == []
    assert call(manager, "aktion", tun="geben", name="MAX", wert="rakete")[0] == 400
    assert call(manager, "aktion", tun="kronen", name="NIEMAND", wert="1")[0] == 400
    assert call(manager, "aktion", tun="kronen", name="MAX", wert="viele")[0] == 400


def test_banned_player_is_kicked_and_cannot_log_in(manager, accounts, admin_on):
    lea, token = signed_in(manager, "LEA")
    manager.connect(lea)
    closed = []
    lea.close = lambda: closed.append(True)
    call(manager, "aktion", tun="sperren", name="LEA", wert="1")
    assert closed and lea.last("error")["message"] == "Dein Konto ist gesperrt"
    again = FakePlayer()
    manager.handle(again, {"type": "login", "name": "LEA", "token": token})
    assert again.last("account_error")["message"] == server_accounts.BANNED and again.account is None
    call(manager, "aktion", tun="sperren", name="LEA", wert="0")
    manager.handle(again, {"type": "login", "name": "LEA", "token": token})
    assert again.last("account")["name"] == "LEA"


def test_deleting_an_account(manager, accounts, admin_on):
    lea, _ = signed_in(manager, "LEA")
    manager.connect(lea)
    assert call(manager, "aktion", tun="loeschen", name="LEA")[0] == 200
    assert accounts.load("LEA") is None and lea.account is None
    assert call(manager, "aktion", tun="loeschen", name="LEA")[0] == 404
    assert call(manager, "spieler")[1]["accounts"] == []


def test_game_shows_the_ban():
    assert online_scenes.BANNED == server_accounts.BANNED

    class App:
        settings = None
    assert online_scenes.account_reply(App(), {"type": "account_error", "message": server_accounts.BANNED}) \
        == "DEIN KONTO IST GESPERRT"


# ------------------------------------------------------------------ Live
def test_live_view_kick_and_close(manager, admin_on):
    host = create(manager, "HENRY", mode="tournament", size=4)
    code = host.last("tournament")["code"]
    guest = join(manager, code, "MAX")
    duel_host = create(manager, "LEA")
    duel_code = duel_host.last("party")["code"]
    status, data = call(manager, "live")
    assert status == 200 and {p["name"] for p in data["online"]} == {"HENRY", "MAX", "LEA"}
    rooms = {r["code"]: r for r in data["rooms"]}
    assert rooms[code]["players"] == ["HENRY", "MAX"] and rooms[code]["state"] == "wartet"
    assert rooms[duel_code]["mode"] == "duel"
    assert call(manager, "aktion", tun="rauswerfen", id=str(guest.id))[0] == 200
    assert guest.last("error")["message"] == admin.KICKED and guest.room is None
    assert [e.name for e in manager.tournaments[code].entrants] == ["HENRY"]
    assert call(manager, "aktion", tun="schliessen", code=code)[0] == 200
    assert code not in manager.tournaments and host.last("error")["message"] == admin.TOURNAMENT_CLOSED
    assert call(manager, "aktion", tun="schliessen", code=duel_code)[0] == 200
    assert duel_code not in manager.parties and duel_host.room is None
    assert call(manager, "aktion", tun="schliessen", code="0000")[0] == 404


# ------------------------------------------------------------------ echter Server
def test_admin_page_and_api_on_the_real_server(server_address, admin_on):  # noqa: F811
    base = f"http://{server_address}"
    page = urllib.request.urlopen(base + "/admin", timeout=5).read().decode("utf-8")
    assert "ADMIN" in page and "X-Admin-Passwort" in page
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(base + "/api/admin/spieler", timeout=5)
    assert error.value.code == 401
    request = urllib.request.Request(base + "/api/admin/live", headers={admin.HEADER: PASSWORD})
    data = json.loads(urllib.request.urlopen(request, timeout=5).read())
    assert data["online"] == [] and data["rooms"] == []
    request = urllib.request.Request(base + "/api/admin/spieler", headers={admin.HEADER: PASSWORD})
    assert json.loads(urllib.request.urlopen(request, timeout=5).read())["accounts"] == []
