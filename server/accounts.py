"""Spieler-Konten: einmalige Namen, Kronen und der Spind.

  * Beim ersten Mal wählt man einen Namen. Ist er frei, legt der Server ein Konto an und gibt dem
    Spiel einen geheimen Schlüssel (nur dieses Spiel kennt ihn, gespeichert in einstellungen.json).
    Danach meldet sich das Spiel mit Name + Schlüssel an – so kann sich niemand als jemand anderes
    ausgeben. Der Name lässt sich nicht mehr ändern.
  * Kronen: +1 für jeden gewonnenen Online-Kampf (Duell oder Turnierkampf, keine Aufgabe-Siege).
  * Krone auf dem Kopf: Wer ein Turnier gewinnt, trägt sie – bis er ein Turnier verliert oder
    jemand ihn online besiegt (der Sieger übernimmt sie).
  * Admin-Bereich (server/admin.py): Konten auflisten, Kronen ändern, sperren, löschen.
  * Spind: Accessoires (shared/accessories.py) mit Kronen kaufen und anziehen.

Gespeichert wird wie beim Champion: in der MySQL-Datenbank (CHAMPION_DB / champion_db.txt),
sonst in live_daten/spieler.json. Der Server ruft das nie im Kampf-Takt auf (eigener Thread).
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from shared import accessories
from shared.netplay import clean_name

NAME_TAKEN = "Diesen Namen gibt es schon"
BAD_LOGIN = "Anmeldung fehlgeschlagen"
BANNED = "Dein Konto ist gesperrt"               # vom Admin gesperrt (wie client/scenes/online_scenes.py)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> str:
    import datetime
    return datetime.datetime.now().isoformat(timespec="seconds")


def public(account: dict) -> dict:
    """Was das Spiel über das eigene Konto erfährt (ohne Schlüssel).
    "outfit" = was der Boxer trägt (mit Krone), "chosen" = was im Spind ausgewählt ist
    (eine Mütze bleibt ausgewählt, auch wenn die Krone sie gerade verdeckt)."""
    owned = list(account.get("owned", []))
    return {"name": account["name"], "crowns": account.get("crowns", 0), "crown": bool(account.get("crown")),
            "owned": owned, "outfit": accessories.clean_outfit(account.get("outfit", []), owned,
                                                                bool(account.get("crown"))),
            "chosen": accessories.clean_outfit(account.get("outfit", []), owned),
            "wins": account.get("wins", 0), "tournaments": account.get("tournaments", 0)}


class Accounts:
    """Gemeinsame Logik; die Unterklassen speichern (Datei oder Datenbank)."""

    def load(self, name: str) -> dict | None: ...
    def save(self, account: dict, new: bool = False) -> bool: ...
    def all(self) -> list[dict]: ...                 # alle Konten (für den Admin-Bereich)
    def delete(self, name: str) -> bool: ...

    # ------------------------------------------------------------------ anmelden
    def register(self, name: str) -> tuple[dict | None, str]:
        """Neues Konto. Gibt (Konto mit Schlüssel, "") oder (None, Fehler) zurück."""
        name = clean_name(name, "")
        if len(name) < 2:
            return None, "Der Name ist zu kurz"
        token = secrets.token_hex(16)
        account = {"name": name, "token_hash": _hash(token), "crowns": 0, "crown": False, "owned": [],
                   "outfit": [], "wins": 0, "tournaments": 0, "created": _now()}
        if not self.save(account, new=True):
            return None, NAME_TAKEN
        return {**public(account), "token": token}, ""

    def login(self, name: str, token: str) -> dict | None:
        account = self.load(clean_name(name, ""))
        if account is None or not token or account.get("token_hash") != _hash(str(token)):
            return None
        return account

    # ------------------------------------------------------------------ Kronen
    def add_win(self, name: str) -> None:
        account = self.load(name)
        if account is not None:
            account["crowns"] = account.get("crowns", 0) + 1
            account["wins"] = account.get("wins", 0) + 1
            self.save(account)

    def match_result(self, winner: str, loser: str | None) -> tuple[dict | None, dict | None]:
        """Ein zu Ende geboxter Kampf: Der Sieger bekommt +1 Krone (Währung). Trug der Verlierer
        die Krone, geht sie an den Sieger über. Gibt die neuen Stände (Sieger, Verlierer) zurück."""
        won = self.load(winner)
        lost = self.load(loser) if loser else None
        if won is None:
            return None, lost
        won["crowns"] = won.get("crowns", 0) + 1
        won["wins"] = won.get("wins", 0) + 1
        if lost is not None and lost.get("crown"):
            lost["crown"], won["crown"] = False, True
            self.save(lost)
        self.save(won)
        return won, lost

    def tournament_result(self, name: str, won: bool) -> dict | None:
        """Turniersieger bekommt die Krone, wer ein Turnier verliert, gibt sie ab."""
        account = self.load(name)
        if account is not None:
            account["crown"] = won
            if won:
                account["tournaments"] = account.get("tournaments", 0) + 1
            self.save(account)
        return account

    # ------------------------------------------------------------------ Spind
    def buy(self, account: dict, item: str) -> str:
        """Kauft ein Accessoire. Gibt "" zurück oder den Grund, warum es nicht geht."""
        account.update(self.load(account["name"]) or {})      # frischer Stand (Kronen!)
        if item not in accessories.ITEMS:
            return "Das gibt es nicht"
        if item in account.get("owned", []):
            return "Hast du schon"
        if account.get("crowns", 0) < accessories.price(item):
            return "Zu wenige Kronen"
        account["crowns"] -= accessories.price(item)
        account["owned"] = account.get("owned", []) + [item]
        self.save(account)
        return ""

    def equip(self, account: dict, outfit) -> list[str]:
        account.update(self.load(account["name"]) or {})
        account["outfit"] = accessories.clean_outfit(outfit, account.get("owned", []))
        self.save(account)
        return accessories.clean_outfit(account["outfit"], account.get("owned", []), bool(account.get("crown")))


# ------------------------------------------------------------------ Datei
class FileAccounts(Accounts):
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()

    def _all(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def load(self, name: str) -> dict | None:
        with self.lock:
            account = self._all().get(name)
        return dict(account) if account else None

    def all(self) -> list[dict]:
        with self.lock:
            return [dict(account) for _, account in sorted(self._all().items())]

    def delete(self, name: str) -> bool:
        with self.lock:
            accounts = self._all()
            if accounts.pop(name, None) is None:
                return False
            self._write(accounts)
        return True

    def _write(self, accounts: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(accounts, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, self.path)

    def save(self, account: dict, new: bool = False) -> bool:
        with self.lock:
            accounts = self._all()
            if new and account["name"] in accounts:
                return False
            accounts[account["name"]] = account
            self._write(accounts)
        return True


# ------------------------------------------------------------------ Datenbank
class SqlAccounts(Accounts):
    """MySQL (oder SQLite in Tests). Ein Konto = eine Zeile, Daten als JSON."""

    def __init__(self, connect, dialect: str = "mysql", prefix: str = ""):
        self.connect, self.dialect, self.table = connect, dialect, prefix + "spieler"
        self.mark = "%s" if dialect == "mysql" else "?"
        with self._cursor() as cursor:
            cursor.execute(f"CREATE TABLE IF NOT EXISTS {self.table} (name VARCHAR(32) PRIMARY KEY, "
                           f"daten TEXT, erstellt VARCHAR(32))")

    @contextmanager
    def _cursor(self):
        connection = self.connect()
        try:
            cursor = connection.cursor()
            yield cursor
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def load(self, name: str) -> dict | None:
        with self._cursor() as cursor:
            cursor.execute(f"SELECT daten FROM {self.table} WHERE name = {self.mark}", (name,))
            row = cursor.fetchone()
        return json.loads(row[0]) if row else None

    def all(self) -> list[dict]:
        with self._cursor() as cursor:
            cursor.execute(f"SELECT daten FROM {self.table} ORDER BY name")
            rows = cursor.fetchall()
        return [json.loads(row[0]) for row in rows]

    def delete(self, name: str) -> bool:
        with self._cursor() as cursor:
            cursor.execute(f"DELETE FROM {self.table} WHERE name = {self.mark}", (name,))
            return cursor.rowcount > 0

    def save(self, account: dict, new: bool = False) -> bool:
        text = json.dumps(account, ensure_ascii=False)
        try:
            with self._cursor() as cursor:
                if new:
                    cursor.execute(f"INSERT INTO {self.table} (name, daten, erstellt) VALUES "
                                   f"({self.mark}, {self.mark}, {self.mark})", (account["name"], text, _now()))
                else:
                    cursor.execute(f"UPDATE {self.table} SET daten = {self.mark} WHERE name = {self.mark}",
                                   (text, account["name"]))
            return True
        except Exception as error:
            if new and ("duplicate" in str(error).lower() or "unique" in str(error).lower()):
                return False
            raise

    def drop_table(self) -> None:
        with self._cursor() as cursor:
            cursor.execute(f"DROP TABLE IF EXISTS {self.table}")


def sqlite_accounts(path) -> SqlAccounts:
    return SqlAccounts(lambda: sqlite3.connect(str(path), timeout=30), "sqlite")


_accounts: dict = {}


def get_accounts() -> Accounts:
    """Datenbank, wenn eingetragen – sonst live_daten/spieler.json."""
    from server.champion_store import database_url, parse_url
    from server.live_training import data_dir
    url = database_url()
    key = (url, str(data_dir()))
    if key not in _accounts:
        if url:
            import pymysql
            data = parse_url(url)
            _accounts[key] = SqlAccounts(lambda: pymysql.connect(
                host=data["host"], port=data["port"], user=data["user"], password=data["password"],
                database=data["database"], connect_timeout=10, read_timeout=30, write_timeout=30,
                charset="utf8mb4"))
        else:
            _accounts[key] = FileAccounts(data_dir() / "spieler.json")
    return _accounts[key]
