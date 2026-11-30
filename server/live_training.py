"""Der Champion lernt aus echten Kämpfen – auf dem Mehrspieler-Server und beim lokalen Training.

Woher die Kämpfe kommen:
  * Duelle und Turnierkämpfe auf dem Server (Mensch gegen Mensch) zeichnet der Server selbst auf.
  * Kämpfe gegen die KI spielt jedes Spiel bei sich; danach schickt es die Aufzeichnung an den
    Server (nur wenn "Kämpfe teilen" in den Einstellungen an ist).

Wo alles liegt (server/champion_store.py): in der MySQL-Datenbank, wenn Zugangsdaten eingetragen
sind (CHAMPION_DB bzw. champion_db.txt) – sonst in Dateien in live_daten/. Mit der Datenbank
arbeiten Server UND lokales Training (train.bat) mit demselben Champion:
  * Der Server lernt aus dem Spielen und veröffentlicht neue Versionen.
  * train.bat holt sich beim Weitertrainieren den aktuellen Champion aus der Datenbank und legt
    das Ergebnis dort ab – aber nur, wenn es nicht schlechter ist. Der Server übernimmt es.

Was der Lern-Prozess macht (ein EIGENER Prozess, damit die laufenden Kämpfe nicht ruckeln):
  1. Wartende Kämpfe holen und exakt nachspielen (ai/replay.py). Passt das Ergebnis nicht,
     wird der Kampf verworfen. Sonst lernt der Champion aus beiden Boxern.
  2. Nach jedem Kampf ein paar Bot-Kämpfe ("Wiederholung"), damit er nichts verlernt.
  3. Alle 20 Kämpfe prüfen (gegen alle Bots). Nur wenn er nicht schlechter geworden ist, wird
     der neue Stand veröffentlicht. Deutlich schlechter: zurück zum letzten guten Stand.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from ai.q_agent import QAgent, model_path
from ai.replay import replay, verify
from server.champion_store import FileStore, Store, describe, database_url, open_store
from shared import config

CHECK_EVERY = 20           # nach so vielen gelernten Kämpfen wird geprüft (und evtl. veröffentlicht)
REHEARSAL = 4              # so viele Bot-Kämpfe nach jedem gelernten Kampf (nichts verlernen)
CHECK_MATCHES = 40         # Kämpfe pro Bot bei der Prüfung (reproduzierbar, siehe ai/training.evaluate)
TOLERANCE = 0.02           # so viel schlechter darf ein neuer Stand sein (Lernen aus Kämpfen
                           # gegen Menschen zeigt sich nicht immer gegen die Bots)
REVERT_BELOW = 0.08        # deutlich schlechter: zurück zum letzten guten Stand
MAX_RECORD_BYTES = 200_000
INFO_SECONDS = 5           # so lange merkt sich der Server den Stand für die Webseite
STUFE = "champion"


def data_dir() -> Path:
    return Path(os.environ.get("KI_DATEN") or config.LIVE_DATA_DIR)


_stores: dict = {}


def get_store() -> Store:
    """Der Speicher (Datenbank oder Dateien) – pro Einstellung nur einmal angelegt."""
    key = (database_url(), str(data_dir()))
    if key not in _stores:
        _stores[key] = open_store(data_dir())
    return _stores[key]


def _hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


# ------------------------------------------------------------------ im Server-Prozess
def submit(record: dict) -> bool:
    """Legt eine Kampf-Aufzeichnung ab. Datenbank: im Hintergrund (der Kampf-Takt wartet nicht)."""
    if len(json.dumps(record, separators=(",", ":"))) > MAX_RECORD_BYTES:
        return False
    try:
        store = get_store()
    except Exception as error:
        log(f"Speicher nicht erreichbar: {error}")
        return False
    if isinstance(store, FileStore):
        forget_info()
        return store.add_fight(record)
    threading.Thread(target=store.add_fight, args=(record,), daemon=True).start()
    return True


_info: tuple[float, dict] = (0.0, {})


def forget_info() -> None:
    """Nach eigenen Änderungen den gemerkten Stand verwerfen."""
    global _info
    _info = (0.0, {})


_refresher = {"running": False}


def start_info_refresher(interval: float = 10.0) -> None:
    """Im Server-Prozess: Ein Hintergrund-Thread liest den Champion-Stand regelmäßig aus dem
    Speicher (Datenbank!). Die Webseite bekommt dann nur noch den gemerkten Wert – so muss der
    Kampf-Takt NIE auf die Datenbank warten (das hat vorher alle paar Sekunden geruckelt)."""
    if _refresher["running"]:
        return
    state = _refresher
    state["running"] = True

    def loop() -> None:
        while state["running"]:
            try:
                info = _read_info()
                global _info
                _info = (time.monotonic(), info)
                if info["version"] and info["version"] != _model[0]:
                    _load_model(info["version"])
            except Exception as error:
                log(f"Champion-Stand nicht lesbar: {error!r}")
            time.sleep(interval)

    threading.Thread(target=loop, name="champion-stand", daemon=True).start()


def champion_info() -> dict:
    """Stand des Champion-Trainings (für die Webseite und die Update-Prüfung der Spiele)."""
    global _info
    if _refresher["running"]:                 # Server: nur der gemerkte Wert, nie warten
        return _info[1] or {"version": 0, "learned": 0, "waiting": 0, "storage": "wird geladen"}
    if time.monotonic() - _info[0] < INFO_SECONDS and _info[1].get("_key") == str(data_dir()):
        return _info[1]
    _info = (time.monotonic(), _read_info())
    return _info[1]


def _read_info() -> dict:
    try:
        store = get_store()
        status, waiting, kind = store.status(), store.waiting(), store.kind
    except Exception:
        status, waiting, kind = {}, 0, "nicht erreichbar"
    return {"version": int(status.get("version") or 0), "learned": status.get("learned", 0),
            "rejected": status.get("rejected", 0), "strength": status.get("strength"),
            "sources": status.get("sources", {}), "updated": status.get("updated"),
            "source": status.get("source"), "waiting": waiting, "storage": kind, "_key": str(data_dir())}


_model: tuple[int, bytes] = (-1, b"")


def _load_model(version: int) -> None:
    global _model
    text = get_store().model()
    if text:
        _model = (version, text.encode("utf-8"))


def champion_bytes() -> bytes:
    """Der veröffentlichte Champion – oder der aus dem Repository, falls noch keiner da ist."""
    if _model[1] and (_refresher["running"] or _model[0] == champion_info()["version"]):
        return _model[1]
    if not _refresher["running"]:            # (im Server holt das der Hintergrund-Thread)
        try:
            version = champion_info()["version"]
            if version:
                _load_model(version)
                if _model[1]:
                    return _model[1]
        except Exception:
            pass
    try:
        return model_path(STUFE).read_bytes()
    except OSError:
        return b""


# ------------------------------------------------------------------ Lern-Prozess
class LiveTrainer:
    def __init__(self, base_model: Path | None = None, store: Store | None = None, busy=None):
        from server.trainer import Trainer
        self.max_fight = 0                # höchste Kampf-Nummer, die in diesem Stand steckt
        # Zahl der gerade laufenden Kämpfe (vom Server). Solange gekämpft wird, pausiert das
        # Training: Es soll den Kämpfen keine Rechenzeit wegnehmen.
        self.busy = busy
        self.store = store or get_store()
        self.base_model = base_model or model_path(STUFE)
        self.reaction = config.DIFFICULTIES[STUFE]["reaction_ticks"]
        self._load()
        self.trainer = Trainer(self.agent, STUFE, total=10**9, seed=int(time.time()), epsilon_start=0.05)
        self.since_check = 0

    @property
    def info(self) -> dict:
        return self.status

    # ---------------------------------------------------------- Laden / Veröffentlichen
    def _load(self) -> None:
        status = self.store.status()
        text = self.store.model() if status.get("version") else None
        base_hash = _hash(self.base_model)
        # Ohne Datenbank: ein neu gepushter Champion im Repository ersetzt den gelernten Stand.
        # Mit Datenbank ist die Datenbank maßgeblich (lokales Training veröffentlicht direkt dorthin).
        replaced = isinstance(self.store, FileStore) and status.get("base_hash") not in (None, base_hash)
        if text and not replaced:
            self.agent = QAgent.from_dict(json.loads(text))
            self.status, self.version = status, int(status["version"])
            log(f"Lerne weiter mit Champion-Version {self.version} ({status.get('learned', 0)} "
                f"gelernte Kämpfe, Speicher: {self.store.kind})")
            self._remeasure()
            self._catch_up()
            return
        self.agent = QAgent.load_or_new(self.base_model)
        self.status = {"learned": 0, "rejected": 0, "sources": {}, "strength": None, "checks": 0,
                       "base_hash": base_hash, "episodes": self.agent.episodes}
        self._publish("repository")
        log(f"Champion-Training startet mit dem Modell aus dem Repository (Version {self.version}, "
            f"Speicher: {self.store.kind})")

    def _remeasure(self) -> None:
        """Wurde die Stärke noch mit dem alten (schwankenden) Verfahren gemessen: neu messen.
        Sonst bleibt ein Glückswert als Messlatte stehen, die kein neuer Stand je erreicht."""
        from server.trainer import STRENGTH_MEASURE, check_strength
        if self.status.get("measure") == STRENGTH_MEASURE:
            return
        old = self.status.get("strength")
        self.status["strength"] = round(check_strength(self.agent, self.reaction, CHECK_MATCHES), 4)
        self.status["bar"] = self.status["strength"]      # alte Glückswerte zählen nicht mehr
        self.status["measure"] = STRENGTH_MEASURE
        self.store.set_status(self.status)
        forget_info()
        log(f"Stärke von Version {self.version} neu gemessen: {self.status['strength']:.0%} (vorher {old})")

    def _catch_up(self) -> None:
        """Kämpfe, die schon gelernt wurden, aber in dieser Version noch nicht stecken
        (z. B. weil eine neuere Version vom lokalen Training übernommen wurde): nachlernen."""
        for fight_id, text in self.store.fights_after(self.status.get("fights_until", 0)):
            self._learn_record(text)
            self.max_fight = max(self.max_fight, int(fight_id))

    def _publish(self, source: str) -> None:
        snapshot = QAgent.from_dict(self.agent.to_dict())
        snapshot.epsilon = config.DIFFICULTIES[STUFE]["epsilon"]
        self.status["episodes"] = self.agent.episodes
        self.status["fights_until"] = max(int(self.status.get("fights_until") or 0), self.max_fight)
        from server.trainer import STRENGTH_MEASURE
        self.status["measure"] = STRENGTH_MEASURE
        self.version = self.store.publish(json.dumps(snapshot.to_dict()), self.status, source)
        self.status = self.store.status() or {**self.status, "version": self.version}
        forget_info()

    def _adopt_newer(self) -> bool:
        """Hat jemand anderes (lokales Training) eine neuere Version veröffentlicht? Dann übernehmen."""
        status = self.store.status()
        version = int(status.get("version") or 0)
        if version <= self.version:
            return False
        text = self.store.model(version)
        if not text:
            return False
        self.agent.__dict__.update(QAgent.from_dict(json.loads(text)).__dict__)
        self.status, self.version, self.since_check = status, version, 0
        log(f"Neuere Champion-Version {version} übernommen (Quelle: {status.get('source', '?')})")
        self._remeasure()
        self._catch_up()                 # was der Server inzwischen gelernt hatte, nicht verlieren
        return True

    # ---------------------------------------------------------- Lernen
    def _learn_record(self, text: str) -> dict | None:
        """Aufzeichnung prüfen und nachspielen (lernt aus beiden Boxern). None = verworfen."""
        try:
            record = json.loads(text)
            left, right = verify(record)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            return None
        replay(left, right, self.agent, self.reaction)
        return record

    def learn_text(self, text: str) -> bool:
        """Eine neue Aufzeichnung lernen (+ Bot-Wiederholung). False = verworfen."""
        record = self._learn_record(text)
        if record is None:
            self.status["rejected"] = self.status.get("rejected", 0) + 1
            return False
        source = str(record.get("source", "?")).split(":")[0]
        self.status["learned"] = self.status.get("learned", 0) + 1
        sources = self.status.setdefault("sources", {})
        sources[source] = sources.get(source, 0) + 1
        for _ in range(REHEARSAL):                      # Wiederholung gegen die Bots
            if self.fighting():
                break
            self.trainer.run_episode("adaptiv", _NoWriter())
        self.since_check += 1
        return True

    def fighting(self) -> bool:
        return self.busy is not None and self.busy.value > 0

    def _measure(self) -> float | None:
        """Stärke messen – Bot für Bot; beginnt dabei ein Kampf, wird abgebrochen (None)."""
        from ai.scripted_bots import BOT_TYPES
        from ai.training import evaluate
        from server.trainer import BEST_CHECK_SEED
        rates = []
        for bot in BOT_TYPES:
            if self.fighting():
                return None
            rates.append(evaluate(self.agent, bot, episodes=CHECK_MATCHES, seed=BEST_CHECK_SEED,
                                  reaction_ticks=self.reaction))
        return (sum(rates) / len(rates) + min(rates)) / 2

    def check(self, strength: float | None = None) -> str:
        """Prüfen und je nach Ergebnis veröffentlichen, behalten oder zurückgehen."""
        if strength is None:
            strength = self._measure()
            if strength is None:
                return "spaeter"              # es wird gekämpft: später prüfen
        best = self.status.get("bar", self.status.get("strength"))   # Latte: bester veröffentlichter Wert
        self.since_check = 0
        self.status["checks"] = self.status.get("checks", 0) + 1
        if best is None or strength >= best - TOLERANCE:
            self.status["strength"] = round(strength, 4)
            self.status["bar"] = round(strength if best is None else max(strength, best), 4)
            self._publish("server")
            log(f"Champion-Version {self.version} veröffentlicht (Stärke {strength:.0%})")
            return "veroeffentlicht"
        if strength < best - REVERT_BELOW:
            text = self.store.model(self.version) or self.store.model()
            if text:
                self.agent.__dict__.update(QAgent.from_dict(json.loads(text)).__dict__)
            log(f"Stärke {strength:.0%} statt {best:.0%}: zurück zum letzten guten Stand")
            self.store.set_status(self.status)
            forget_info()
            return "zurueck"
        log(f"Stärke {strength:.0%} (bester {best:.0%}): noch nicht veröffentlicht")
        self.store.set_status(self.status)
        forget_info()
        return "behalten"

    def work(self, limit: int = 50) -> int:
        """Ein Durchgang: neuere Version übernehmen, wartende Kämpfe lernen, bei Bedarf prüfen."""
        if self.fighting():
            return 0
        self._adopt_newer()
        fights = self.store.fights(limit)
        done, processed = [], 0
        for fight_id, text in fights:
            if self.fighting():
                break                                    # Rest lernen, wenn nicht mehr gekämpft wird
            self.learn_text(text)
            done.append(fight_id)
            processed += 1
            if isinstance(fight_id, int):
                self.max_fight = max(self.max_fight, fight_id)
            if self.since_check >= CHECK_EVERY:
                self.store.done(done)
                done = []
                self.check()
        if self.since_check >= CHECK_EVERY and not self.fighting():
            self.check()                                 # aufgeschobene Prüfung nachholen
        self.store.done(done)
        if fights and int(self.store.status().get("version") or 0) == self.version:
            self.store.set_status(self.status)        # Zähler sichern (Webseite)
        forget_info()
        return processed

    def run_forever(self, pause: float = 5.0) -> None:
        while True:
            try:
                if not self.work():
                    time.sleep(pause)
            except Exception as error:   # der Lern-Prozess darf nie den Server mitreißen
                log(f"Fehler im Champion-Training: {error!r}")
                time.sleep(30)


class _NoWriter:
    """Die Bot-Wiederholung braucht kein CSV-Protokoll."""

    def writerow(self, row) -> None:
        pass


# ------------------------------------------------------------------ lokales Training
def learn_recorded_fights(agent: QAgent, store: Store | None = None) -> tuple[int, int]:
    """Für train.bat: alle aufgezeichneten Kämpfe aus der Datenbank lernen, die im Champion noch
    nicht stecken. Gibt (Anzahl, höchste Kampf-Nummer) zurück."""
    if store is None:
        if not database_url():
            return 0, 0
        store = get_store()
    until = int(store.status().get("fights_until") or 0)
    reaction = config.DIFFICULTIES[STUFE]["reaction_ticks"]
    count, highest = 0, until
    for fight_id, text in store.fights_after(until):
        highest = max(highest, int(fight_id))
        try:
            left, right = verify(json.loads(text))
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            continue
        replay(left, right, agent, reaction)
        count += 1
    return count, highest


def publish_local(agent: QAgent, store: Store | None = None, strength: float | None = None,
                  fights_until: int = 0) -> str:
    """Nach train.bat (Champion): Ergebnis in die Datenbank legen, wenn es nicht schlechter ist.
    Ohne Datenbank passiert nichts (dann gilt das lokale Modell wie bisher)."""
    from server.trainer import check_strength
    if store is None:
        if not database_url():
            return ""
        store = get_store()
    reaction = config.DIFFICULTIES[STUFE]["reaction_ticks"]
    if strength is None:
        print("Prüfe den Champion für die Datenbank ...", flush=True)
        strength = check_strength(agent, reaction, CHECK_MATCHES)
        print(f"  Stärke: {strength:.0%}", flush=True)
    status = store.status()
    from server.trainer import STRENGTH_MEASURE
    if status.get("version") and status.get("measure") != STRENGTH_MEASURE:
        # Messlatte stammt noch vom alten, schwankenden Verfahren: den Datenbank-Stand neu messen
        current = load_for_training(store)
        if current is not None:
            status["strength"] = round(check_strength(current, reaction, CHECK_MATCHES), 4)
            status["bar"] = status["strength"]
            status["measure"] = STRENGTH_MEASURE
            store.set_status(status)
    best = status.get("bar", status.get("strength"))
    if best is not None and strength < best - TOLERANCE:
        return (f"Datenbank: NICHT veröffentlicht – Stärke {strength:.0%}, der Champion in der "
                f"Datenbank (Version {status.get('version')}) hat {best:.0%}.")
    snapshot = QAgent.from_dict(agent.to_dict())
    snapshot.epsilon = config.DIFFICULTIES[STUFE]["epsilon"]
    status = {**status, "strength": round(strength, 4), "measure": STRENGTH_MEASURE,
              "bar": round(strength if best is None else max(strength, best), 4),
              "episodes": agent.episodes, "local_trainings": status.get("local_trainings", 0) + 1,
              "fights_until": max(int(status.get("fights_until") or 0), fights_until)}
    version = store.publish(json.dumps(snapshot.to_dict()), status, "lokal")
    forget_info()
    return f"Datenbank: als Champion-Version {version} veröffentlicht (Stärke {strength:.0%})."


def load_for_training(store: Store | None = None) -> QAgent | None:
    """Für train.bat --weiter: den aktuellen Champion aus der Datenbank (falls eingetragen)."""
    if store is None:
        if not database_url():
            return None
        store = get_store()
    text = store.model()
    return QAgent.from_dict(json.loads(text)) if text else None


# ------------------------------------------------------------------ Prozess starten
def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def log(text: str) -> None:
    stamp = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] [Champion] {text}", flush=True)


def run_worker(busy=None) -> None:
    """Einstieg des Lern-Prozesses (startet der Mehrspieler-Server)."""
    if hasattr(os, "nice"):
        try:
            os.nice(10)                   # niedrigere Priorität als die Kämpfe
        except OSError:
            pass
    import server.trainer as trainer
    trainer.PRINT_EVERY = 10**9          # keine Fortschrittszeilen der Bot-Wiederholung
    while True:
        try:
            LiveTrainer(busy=busy).run_forever()
        except Exception as error:        # z. B. Datenbank beim Start nicht erreichbar
            log(f"Champion-Training kann nicht starten: {error!r} – neuer Versuch in 60 s")
            time.sleep(60)


def storage_text() -> str:
    url = database_url()
    return f"Datenbank {describe(url)}" if url else f"Dateien in {data_dir()}"


def start_worker(busy=None):
    """Startet den Lern-Prozess im Hintergrund. 'busy' (multiprocessing.Value) = Zahl der
    laufenden Kämpfe, die der Server laufend einträgt – dann pausiert das Training."""
    import multiprocessing
    process = multiprocessing.Process(target=run_worker, args=(busy,), name="champion-training",
                                      daemon=True)
    process.start()
    return process
