"""Wo der gemeinsame Champion und die noch zu lernenden Kämpfe liegen.

Zwei Möglichkeiten mit derselben Schnittstelle:

  * MySQL-Datenbank (dauerhaft, von überall erreichbar): Der Mehrspieler-Server UND das lokale
    Training (train.bat) arbeiten mit demselben Champion. Die Zugangsdaten stehen NIE im Code:
      - auf dem Server in der Umgebungsvariable CHAMPION_DB
      - lokal in der Datei champion_db.txt im Projektordner (steht in .gitignore)
    Format: mysql://BENUTZER:PASSWORT@HOST:3306/DATENBANK (ein "jdbc:" davor ist erlaubt,
    Sonderzeichen im Passwort wie in einer URL kodiert, z. B. ^ als %5E).
  * Dateien in live_daten/ (wenn keine Datenbank eingetragen ist).

Inhalt:
  champion_versionen  jede veröffentlichte Version: Modell (Q-Tabelle als JSON), Stärke, Quelle
  champion_status     eine Zeile: aktuelle Version, Stärke, wie viele Kämpfe gelernt wurden ...
  kaempfe             Aufzeichnungen, die noch gelernt werden müssen (und schon gelernte)

Veröffentlicht wird immer als neue Versionsnummer (bisherige + 1). Wer veröffentlicht, ob der
Server oder das lokale Training, entscheidet vorher anhand der Stärke, ob es eine Verbesserung ist.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlparse

from shared import config

DB_FILE = config.PROJECT_ROOT / "champion_db.txt"
KEEP_MODELS = 30           # so viele alte Versionen behalten ihr Modell (ältere nur die Zahlen)
KEEP_LEARNED = 5000        # so viele schon gelernte Kämpfe bleiben gespeichert
MAX_WAITING = 2000         # mehr wartende Kämpfe werden nicht angenommen


def now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------ Zugangsdaten
OFFLINE_VALUES = ("aus", "off", "keine", "none")


def database_url() -> str:
    """Die Datenbank-Adresse: Umgebungsvariable CHAMPION_DB oder Datei champion_db.txt.
    CHAMPION_DB=aus schaltet die Datenbank ab (z. B. auf dem Raspberry Pi ohne Internet) –
    dann liegt alles in Dateien, auch wenn eine champion_db.txt im Ordner liegt."""
    url = os.environ.get("CHAMPION_DB", "").strip()
    if url.lower() in OFFLINE_VALUES:
        return ""
    if not url and DB_FILE.exists():
        lines = [line.strip() for line in DB_FILE.read_text(encoding="utf-8").splitlines()]
        url = next((line for line in lines if line and not line.startswith("#")), "")
    return url


def parse_url(url: str) -> dict:
    """mysql://benutzer:passwort@host:3306/datenbank -> Verbindungsdaten für PyMySQL."""
    url = url.strip()
    if url.startswith("jdbc:"):
        url = url[len("jdbc:"):]
    parts = urlparse(url)
    if parts.scheme not in ("mysql", "mariadb") or not parts.hostname or not parts.path.strip("/"):
        raise ValueError("Datenbank-Adresse muss so aussehen: mysql://benutzer:passwort@host:3306/datenbank")
    return {"host": parts.hostname, "port": parts.port or 3306, "user": unquote(parts.username or ""),
            "password": unquote(parts.password or ""), "database": parts.path.strip("/").split("?")[0]}


def describe(url: str) -> str:
    """Adresse OHNE Passwort (für Meldungen und Protokolle)."""
    try:
        data = parse_url(url)
    except ValueError:
        return "(ungültige Adresse)"
    return f"mysql://{data['user']}:***@{data['host']}:{data['port']}/{data['database']}"


# ------------------------------------------------------------------ gemeinsame Schnittstelle
class Store:
    kind = "?"

    def status(self) -> dict: ...
    def set_status(self, status: dict) -> None: ...
    def model(self, version: int | None = None) -> str | None: ...
    def publish(self, model_json: str, status: dict, source: str) -> int: ...
    def add_fight(self, record: dict) -> bool: ...
    def fights(self, limit: int) -> list[tuple[object, str]]: ...
    def done(self, ids) -> None: ...
    def waiting(self) -> int: ...

    def fights_after(self, fight_id: int, limit: int = KEEP_LEARNED) -> list[tuple[object, str]]:
        """Alle gespeicherten Kämpfe (auch schon gelernte) mit größerer Nummer."""
        return []


# ------------------------------------------------------------------ Dateien
class FileStore(Store):
    kind = "dateien"

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.inbox = self.folder / "eingang"

    def _write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)

    def status(self) -> dict:
        try:
            return json.loads((self.folder / "champion_info.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def set_status(self, status: dict) -> None:
        self._write(self.folder / "champion_info.json", json.dumps(status, ensure_ascii=False))

    def model(self, version: int | None = None) -> str | None:
        try:
            return (self.folder / "champion.json").read_text(encoding="utf-8")
        except OSError:
            return None

    def publish(self, model_json: str, status: dict, source: str) -> int:
        version = int(self.status().get("version") or 0) + 1
        self._write(self.folder / "champion.json", model_json)
        self.set_status({**status, "version": version, "source": source, "updated": now()})
        return version

    def add_fight(self, record: dict) -> bool:
        try:
            self.inbox.mkdir(parents=True, exist_ok=True)
            if self.waiting() >= MAX_WAITING:
                return False
            name = f"{time.time_ns()}_{uuid.uuid4().hex[:6]}"
            self._write(self.inbox / f"{name}.json", json.dumps(record, separators=(",", ":")))
            return True
        except OSError:
            return False

    def fights(self, limit: int) -> list[tuple[object, str]]:
        result = []
        for path in sorted(self.inbox.glob("*.json"))[:limit]:
            try:
                result.append((path, path.read_text(encoding="utf-8")))
            except OSError:
                pass
        return result

    def done(self, ids) -> None:
        for path in ids:
            Path(path).unlink(missing_ok=True)

    def waiting(self) -> int:
        try:
            return sum(1 for _ in self.inbox.glob("*.json"))
        except OSError:
            return 0


# ------------------------------------------------------------------ Datenbank
class SqlStore(Store):
    """MySQL (Server und lokales Training) – in Tests auch SQLite mit demselben Code."""

    kind = "datenbank"

    def __init__(self, connect, dialect: str = "mysql", prefix: str = ""):
        self.connect = connect          # Funktion, die eine neue Verbindung öffnet
        self.dialect = dialect
        self.prefix = prefix            # Tabellen-Vorsilbe (nur für Tests auf einer echten Datenbank)
        self.mark = "%s" if dialect == "mysql" else "?"
        self._create_tables()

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

    def _sql(self, text: str) -> str:
        """Platzhalter (? oder %s) und Tabellennamen (mit Vorsilbe) einsetzen."""
        for table in ("champion_versionen", "champion_status", "kaempfe"):
            text = text.replace(table, self.prefix + table)
        return text.replace("?", self.mark)

    def drop_tables(self) -> None:
        """Nur für Tests: die Tabellen (mit Vorsilbe) wieder entfernen."""
        with self._cursor() as cursor:
            for table in ("champion_versionen", "champion_status", "kaempfe"):
                cursor.execute(self._sql(f"DROP TABLE IF EXISTS {table}"))

    def _create_tables(self) -> None:
        mysql = self.dialect == "mysql"
        big = "LONGTEXT" if mysql else "TEXT"
        auto = "INT AUTO_INCREMENT PRIMARY KEY" if mysql else "INTEGER PRIMARY KEY AUTOINCREMENT"
        with self._cursor() as cursor:
            cursor.execute(self._sql(f"""CREATE TABLE IF NOT EXISTS champion_versionen (
                version INT PRIMARY KEY, erstellt VARCHAR(32), quelle VARCHAR(32),
                staerke DOUBLE NULL, info TEXT, modell {big})"""))
            cursor.execute(self._sql("""CREATE TABLE IF NOT EXISTS champion_status (
                id INT PRIMARY KEY, info TEXT)"""))
            cursor.execute(self._sql(f"""CREATE TABLE IF NOT EXISTS kaempfe (
                id {auto}, erstellt VARCHAR(32), quelle VARCHAR(32),
                aufzeichnung {big}, gelernt INT DEFAULT 0)"""))

    def status(self) -> dict:
        with self._cursor() as cursor:
            cursor.execute(self._sql("SELECT info FROM champion_status WHERE id = 1"))
            row = cursor.fetchone()
        try:
            return json.loads(row[0]) if row else {}
        except ValueError:
            return {}

    def set_status(self, status: dict) -> None:
        text = json.dumps(status, ensure_ascii=False)
        # Einfügen oder ersetzen (MySQL meldet bei einem UPDATE ohne Änderung "0 Zeilen")
        sql = ("INSERT INTO champion_status (id, info) VALUES (1, ?) ON DUPLICATE KEY UPDATE info = VALUES(info)"
               if self.dialect == "mysql" else "INSERT OR REPLACE INTO champion_status (id, info) VALUES (1, ?)")
        with self._cursor() as cursor:
            cursor.execute(self._sql(sql), (text,))

    def model(self, version: int | None = None) -> str | None:
        with self._cursor() as cursor:
            if version is None:
                cursor.execute(self._sql("SELECT modell FROM champion_versionen WHERE modell IS NOT NULL "
                                         "ORDER BY version DESC LIMIT 1"))
            else:
                cursor.execute(self._sql("SELECT modell FROM champion_versionen WHERE version = ?"), (version,))
            row = cursor.fetchone()
        return row[0] if row else None

    def publish(self, model_json: str, status: dict, source: str) -> int:
        for _ in range(5):              # falls gleichzeitig jemand anderes veröffentlicht
            try:
                with self._cursor() as cursor:
                    cursor.execute(self._sql("SELECT COALESCE(MAX(version), 0) FROM champion_versionen"))
                    version = int(cursor.fetchone()[0]) + 1
                    info = {**status, "version": version, "source": source, "updated": now()}
                    cursor.execute(self._sql(
                        "INSERT INTO champion_versionen (version, erstellt, quelle, staerke, info, modell) "
                        "VALUES (?, ?, ?, ?, ?, ?)"),
                        (version, now(), source, info.get("strength"), json.dumps(info, ensure_ascii=False),
                         model_json))
                    cursor.execute(self._sql("UPDATE champion_versionen SET modell = NULL WHERE version <= ?"),
                                   (version - KEEP_MODELS,))
                self.set_status(info)
                return version
            except Exception as error:    # Versionsnummer schon vergeben: noch einmal
                if "duplicate" not in str(error).lower() and "unique" not in str(error).lower():
                    raise
        raise RuntimeError("Konnte keine neue Version anlegen")

    def add_fight(self, record: dict) -> bool:
        try:
            if self.waiting() >= MAX_WAITING:
                return False
            with self._cursor() as cursor:
                cursor.execute(self._sql("INSERT INTO kaempfe (erstellt, quelle, aufzeichnung, gelernt) "
                                         "VALUES (?, ?, ?, 0)"),
                               (now(), str(record.get("source", "?"))[:32],
                                json.dumps(record, separators=(",", ":"))))
            return True
        except Exception:
            return False

    def fights(self, limit: int) -> list[tuple[object, str]]:
        with self._cursor() as cursor:
            cursor.execute(self._sql("SELECT id, aufzeichnung FROM kaempfe WHERE gelernt = 0 "
                                     "ORDER BY id LIMIT ?"), (int(limit),))
            return [(row[0], row[1]) for row in cursor.fetchall()]

    def done(self, ids) -> None:
        ids = list(ids)
        if not ids:
            return
        with self._cursor() as cursor:
            for fight_id in ids:
                cursor.execute(self._sql("UPDATE kaempfe SET gelernt = 1 WHERE id = ?"), (fight_id,))
            cursor.execute(self._sql("SELECT COUNT(*) FROM kaempfe WHERE gelernt = 1"))
            learned = int(cursor.fetchone()[0])
            if learned > KEEP_LEARNED:       # die ältesten gelernten Kämpfe aufräumen
                cursor.execute(self._sql(
                    "SELECT id FROM kaempfe WHERE gelernt = 1 ORDER BY id LIMIT ?"), (learned - KEEP_LEARNED,))
                for (old,) in cursor.fetchall():
                    cursor.execute(self._sql("DELETE FROM kaempfe WHERE id = ?"), (old,))

    def waiting(self) -> int:
        with self._cursor() as cursor:
            cursor.execute(self._sql("SELECT COUNT(*) FROM kaempfe WHERE gelernt = 0"))
            return int(cursor.fetchone()[0])

    def fights_after(self, fight_id: int, limit: int = KEEP_LEARNED) -> list[tuple[object, str]]:
        with self._cursor() as cursor:
            cursor.execute(self._sql("SELECT id, aufzeichnung FROM kaempfe WHERE gelernt = 1 AND id > ? "
                                     "ORDER BY id LIMIT ?"), (int(fight_id), int(limit)))
            return [(row[0], row[1]) for row in cursor.fetchall()]


def mysql_store(url: str, prefix: str = "") -> SqlStore:
    import pymysql
    data = parse_url(url)

    def connect():
        return pymysql.connect(host=data["host"], port=data["port"], user=data["user"],
                               password=data["password"], database=data["database"],
                               connect_timeout=10, read_timeout=60, write_timeout=60, charset="utf8mb4")

    return SqlStore(connect, "mysql", prefix)


def sqlite_store(path) -> SqlStore:
    """Für Tests: dieselbe Logik wie mit MySQL, nur in einer SQLite-Datei."""
    return SqlStore(lambda: sqlite3.connect(str(path), timeout=30), "sqlite")


def open_store(folder: Path) -> Store:
    """Datenbank, wenn Zugangsdaten da sind – sonst Dateien im Ordner 'folder'."""
    url = database_url()
    if url:
        return mysql_store(url)
    return FileStore(folder)
