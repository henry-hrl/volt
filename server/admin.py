"""Admin-Bereich des Mehrspieler-Servers: Spieler und Partys verwalten.

Im Browser:  http://SERVER/admin   (z. B. http://10.42.0.1:8766/admin oder https://volt.hostedbyfps.com/admin)

Geschützt mit einem Admin-Passwort. Es steht NICHT im Code, sondern
  * in der Umgebungsvariable ADMIN_PASSWORT (z. B. bei fps.ms) oder
  * in der Datei admin_passwort.txt im Projektordner (ist in .gitignore – NIEMALS committen!).
Ohne Passwort ist der Admin-Bereich aus.

Was man tun kann:
  Spieler:  Kronen setzen, Krone geben/nehmen, Accessoires geben/nehmen, sperren/entsperren, löschen
  Live:     wer gerade verbunden ist (rauswerfen), offene Partys und Turniere (schließen)

Technik: Die Seite (server/admin_page.py) schickt das Passwort bei jeder Anfrage im Kopf
"X-Admin-Passwort" mit. Der Server versteht nur GET-Anfragen (er ist eigentlich ein
WebSocket-Server), deshalb stehen die Aktionen in der Adresse: /api/admin/aktion?tun=...
Nach zu vielen falschen Passwörtern ist der Admin-Bereich ein paar Minuten gesperrt.
"""

from __future__ import annotations

import asyncio
import hmac
import os
import time
import urllib.parse
from pathlib import Path

from server.multiplayer_rooms import Party, PartyManager, Player, Tournament, log
from shared import accessories, config

PASSWORD_FILE = config.PROJECT_ROOT / "admin_passwort.txt"
HEADER = "X-Admin-Passwort"
MAX_FAILURES = 5                 # so viele falsche Passwörter ...
LOCK_SECONDS = 300               # ... dann ist 5 Minuten Ruhe
KICKED = "Du wurdest vom Admin entfernt"
ROOM_CLOSED = "Die Party wurde vom Admin geschlossen"
TOURNAMENT_CLOSED = "Das Turnier wurde geschlossen"     # so kennt es das Spiel schon


def password() -> str:
    """Das Admin-Passwort (leer = Admin-Bereich aus)."""
    value = os.environ.get("ADMIN_PASSWORT", "").strip()
    if not value and Path(PASSWORD_FILE).exists():
        lines = [line.strip() for line in Path(PASSWORD_FILE).read_text(encoding="utf-8").splitlines()]
        value = next((line for line in lines if line and not line.startswith("#")), "")
    return value


class Guard:
    """Prüft das Passwort und bremst Leute aus, die es erraten wollen."""

    def __init__(self):
        self.failures: list[float] = []
        self.locked_until = 0.0

    def check(self, given: str) -> tuple[int, str]:
        """(200, "") wenn richtig – sonst (Status, Fehlertext)."""
        expected = password()
        if not expected:
            return 503, "Admin-Bereich ist aus (ADMIN_PASSWORT oder admin_passwort.txt fehlt)"
        now = time.monotonic()
        if now < self.locked_until:
            return 429, f"Zu viele Versuche - bitte {int(self.locked_until - now) + 1} s warten"
        if hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
            self.failures.clear()
            return 200, ""
        self.failures = [t for t in self.failures if now - t < LOCK_SECONDS] + [now]
        if len(self.failures) >= MAX_FAILURES:
            self.locked_until, self.failures = now + LOCK_SECONDS, []
            log("Admin-Bereich: zu viele falsche Passwörter, 5 Minuten gesperrt")
        return 401, "Falsches Passwort"


GUARD = Guard()


# ---------------------------------------------------------------------------
def _online_by_name(manager: PartyManager, name: str) -> list[Player]:
    return [p for p in manager.connected if p.account and p.account.get("name") == name]


def _room_view(room) -> dict:
    if isinstance(room, Tournament):
        state = {"waiting": "wartet", "running": "läuft", "finished": "beendet"}[room.state]
        players = [e.name for e in room.entrants]
        size = room.size
    else:
        state = "kampf" if room.match is not None and not room.match.finished else \
            "wartet" if not room.full else "pause"
        players = [p.name for p in room.players if p is not None]
        size = 2
    return {"code": room.code, "mode": room.mode, "public": room.public, "powerups": room.powerups,
            "state": state, "players": players, "size": size,
            "age": int(time.monotonic() - room.created)}


def live_view(manager: PartyManager) -> dict:
    """Wer ist verbunden, welche Partys und Turniere gibt es?"""
    online = []
    for player in sorted(manager.connected, key=lambda p: p.id):
        room = player.room
        online.append({"id": player.id, "name": player.name, "account": bool(player.account),
                       "room": room.code if room is not None else None,
                       "mode": room.mode if room is not None else None,
                       "fighting": player.match is not None and not player.match.finished,
                       "watching": player.watching is not None})
    rooms = [_room_view(r) for r in list(manager.parties.values()) + list(manager.tournaments.values())]
    return {"online": online, "rooms": sorted(rooms, key=lambda r: -r["age"]),
            "matches_running": manager.running_matches()}


def account_view(account: dict, online: set[str]) -> dict:
    return {"name": account["name"], "crowns": account.get("crowns", 0), "crown": bool(account.get("crown")),
            "wins": account.get("wins", 0), "tournaments": account.get("tournaments", 0),
            "owned": list(account.get("owned", [])), "banned": bool(account.get("banned")),
            "created": account.get("created", ""), "online": account["name"] in online}


# ------------------------------------------------------------------ Aktionen
def kick(manager: PartyManager, player: Player, reason: str = KICKED) -> None:
    """Spieler vom Server werfen: Meldung schicken, aus der Party nehmen, Verbindung trennen."""
    player.send({"type": "error", "message": reason})
    manager.disconnect(player)
    if player.close is not None:
        player.close()
    log(f"Admin: {player.name} rausgeworfen")


def close_room(manager: PartyManager, code: str) -> bool:
    room = manager.parties.get(code) or manager.tournaments.get(code)
    if room is None:
        return False
    if isinstance(room, Tournament):
        players, message = room.connected, TOURNAMENT_CLOSED
    else:
        players, message = [p for p in room.players if p is not None], ROOM_CLOSED
    for player in players:
        player.send({"type": "error", "message": message})
        manager.disconnect(player)
    manager.parties.pop(code, None)
    manager.tournaments.pop(code, None)
    log(f"Admin: {'Turnier' if isinstance(room, Tournament) else 'Party'} {code} geschlossen")
    return True


def change_account(accounts, name: str, what: str, value: str) -> tuple[dict | None, str]:
    """Ändert ein Konto (läuft im eigenen Thread: Datenbank). Gibt (neuer Stand, Fehler) zurück."""
    account = accounts.load(name)
    if account is None:
        return None, "Diesen Spieler gibt es nicht"
    if what == "kronen":
        try:
            account["crowns"] = max(0, min(1_000_000, int(value)))
        except ValueError:
            return None, "Kronen: bitte eine Zahl"
    elif what == "krone":
        account["crown"] = value == "1"
    elif what == "sperren":
        account["banned"] = value == "1"
    elif what in ("geben", "nehmen"):
        if value not in accessories.ITEMS:
            return None, "Dieses Accessoire gibt es nicht"
        owned = [item for item in account.get("owned", []) if item != value]
        account["owned"] = owned + [value] if what == "geben" else owned
        account["outfit"] = accessories.clean_outfit(account.get("outfit", []), account["owned"])
    else:
        return None, "Unbekannte Aktion"
    accounts.save(account)
    log(f"Admin: Konto {name} geändert ({what} = {value})")
    return account, ""


# ------------------------------------------------------------------ Anfragen
async def handle(path: str, query: str, headers, manager: PartyManager) -> tuple[int, dict]:
    """Beantwortet /api/admin/... – gibt (HTTP-Status, JSON-Antwort) zurück."""
    given = urllib.parse.unquote(headers.get(HEADER, ""))
    status, error = GUARD.check(given)
    if status != 200:
        return status, {"error": error}
    params = {key: values[0] for key, values in urllib.parse.parse_qs(query).items()}
    accounts = manager.accounts()
    if path == "/api/admin/live":
        return 200, live_view(manager)
    if path == "/api/admin/spieler":
        stored = await asyncio.to_thread(accounts.all)
        online = {p.account["name"] for p in manager.connected if p.account}
        return 200, {"accounts": [account_view(a, online) for a in stored],
                     "items": [{"key": key, "label": accessories.label(key), "price": accessories.price(key)}
                               for key in accessories.ITEMS]}
    if path != "/api/admin/aktion":
        return 404, {"error": "Unbekannte Admin-Adresse"}
    what, name = params.get("tun", ""), params.get("name", "")
    if what == "rauswerfen":
        player = next((p for p in manager.connected if str(p.id) == params.get("id")), None)
        if player is None:
            return 404, {"error": "Dieser Spieler ist nicht mehr da"}
        kick(manager, player)
        return 200, {"ok": True}
    if what == "schliessen":
        if not close_room(manager, params.get("code", "")):
            return 404, {"error": "Diese Party gibt es nicht mehr"}
        return 200, {"ok": True}
    if what == "loeschen":
        if not await asyncio.to_thread(accounts.delete, name):
            return 404, {"error": "Diesen Spieler gibt es nicht"}
        for player in _online_by_name(manager, name):
            player.account = None               # beim nächsten Anmelden: Name neu wählen
            kick(manager, player, "Dein Konto wurde gelöscht")
        log(f"Admin: Konto {name} gelöscht")
        return 200, {"ok": True}
    account, error = await asyncio.to_thread(change_account, accounts, name, what, params.get("wert", ""))
    if account is None:
        return 400, {"error": error}
    for player in _online_by_name(manager, name):
        player.account.update(account)          # gilt sofort, auch im nächsten Kampf
        if account.get("banned"):
            player.account = None
            kick(manager, player, "Dein Konto ist gesperrt")
    online = {p.account["name"] for p in manager.connected if p.account}
    return 200, {"ok": True, "account": account_view(account, online)}
