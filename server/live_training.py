"""Der Champion lernt auf dem Mehrspieler-Server weiter – aus echten Kämpfen.

Woher die Kämpfe kommen:
  * Duelle und Turnierkämpfe auf dem Server (Mensch gegen Mensch) zeichnet der Server selbst auf.
  * Kämpfe gegen die KI spielt jedes Spiel bei sich; danach schickt es die Aufzeichnung hierher
    (nur wenn "Kämpfe teilen" in den Einstellungen an ist).

Was damit passiert (in einem EIGENEN Prozess, damit die laufenden Kämpfe nicht ruckeln):
  1. Jede Aufzeichnung landet als kleine Datei im Eingang (live_daten/eingang/).
  2. Der Lern-Prozess spielt sie exakt nach (ai/replay.py). Passt das Ergebnis nicht, wird sie
     verworfen. Sonst lernt der Champion aus beiden Boxern.
  3. Nach jedem Kampf trainiert er zusätzlich ein paar Kämpfe gegen die Bots ("Wiederholung"),
     damit er Gelerntes nicht verlernt.
  4. Alle paar Kämpfe wird geprüft, wie stark er gegen alle Bots ist. Nur wenn er nicht
     schlechter geworden ist, wird der neue Stand VERÖFFENTLICHT (live_daten/champion.json,
     /api/champion). Wurde er deutlich schlechter, geht er zum letzten guten Stand zurück.
  5. Die Spiele (EXE) holen sich beim Start den neuesten veröffentlichten Champion.

live_daten/ liegt nicht im Git: Ein neues Deploy ersetzt nur Dateien aus dem Repository, der
gelernte Stand bleibt. Mit der Umgebungsvariable KI_DATEN lässt sich ein anderer Ordner wählen.
Wird ein neuer Champion ins Repository gepusht (neu trainiert), fängt der Server mit ihm neu an.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

from ai.q_agent import QAgent, model_path
from ai.replay import replay, verify
from shared import config

CHECK_EVERY = 20           # nach so vielen gelernten Kämpfen wird geprüft (und evtl. veröffentlicht)
REHEARSAL = 4              # so viele Bot-Kämpfe nach jedem gelernten Kampf (nichts verlernen)
CHECK_MATCHES = 30         # Kämpfe pro Bot bei der Prüfung
TOLERANCE = 0.03           # so viel schlechter darf eine Prüfung zufällig ausfallen
REVERT_BELOW = 0.08        # deutlich schlechter: zurück zum letzten guten Stand
MAX_INBOX = 2000           # mehr wartende Kämpfe nimmt der Server nicht an
MAX_RECORD_BYTES = 200_000
STUFE = "champion"


def data_dir() -> Path:
    return Path(os.environ.get("KI_DATEN") or config.LIVE_DATA_DIR)


def inbox_dir() -> Path:
    return data_dir() / "eingang"


def published_model() -> Path:
    return data_dir() / "champion.json"


def info_path() -> Path:
    return data_dir() / "champion_info.json"


def _hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _write_json(path: Path, data) -> None:
    """Atomar schreiben: erst eine Hilfsdatei, dann umbenennen (nie halbe Dateien)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


# ------------------------------------------------------------------ Eingang (Server-Prozess)
def submit(record: dict) -> bool:
    """Legt eine Kampf-Aufzeichnung in den Eingang. Schnell – das Lernen macht der andere Prozess."""
    try:
        text = json.dumps(record, separators=(",", ":"))
        if len(text) > MAX_RECORD_BYTES:
            return False
        folder = inbox_dir()
        folder.mkdir(parents=True, exist_ok=True)
        if sum(1 for _ in folder.glob("*.json")) >= MAX_INBOX:
            return False
        name = f"{time.time_ns()}_{uuid.uuid4().hex[:6]}"
        (folder / f"{name}.tmp").write_text(text, encoding="utf-8")
        os.replace(folder / f"{name}.tmp", folder / f"{name}.json")
        return True
    except OSError:
        return False


_info_cache: tuple[float, dict] = (0.0, {})


def champion_info() -> dict:
    """Stand des Champion-Trainings (für die Webseite und die Update-Prüfung der Spiele)."""
    global _info_cache
    try:
        mtime = info_path().stat().st_mtime
    except OSError:
        return {"version": 0, "learned": 0, "waiting": _waiting()}
    if mtime != _info_cache[0]:
        try:
            _info_cache = (mtime, json.loads(info_path().read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return {"version": 0, "learned": 0, "waiting": _waiting()}
    return {**_info_cache[1], "waiting": _waiting()}


def _waiting() -> int:
    try:
        return sum(1 for _ in inbox_dir().glob("*.json"))
    except OSError:
        return 0


def champion_bytes() -> bytes:
    """Der veröffentlichte Champion – oder der aus dem Repository, falls noch keiner gelernt hat."""
    for path in (published_model(), model_path(STUFE)):
        try:
            return path.read_bytes()
        except OSError:
            continue
    return b""


# ------------------------------------------------------------------ Lern-Prozess
class LiveTrainer:
    def __init__(self, base_model: Path | None = None):
        from server.trainer import Trainer
        self.base_model = base_model or model_path(STUFE)
        self.reaction = config.DIFFICULTIES[STUFE]["reaction_ticks"]
        self.info = self._load()
        self.trainer = Trainer(self.agent, STUFE, total=10**9, seed=int(time.time()),
                               epsilon_start=0.05)
        self.since_check = 0

    # ---------------------------------------------------------- Laden / Veröffentlichen
    def _load(self) -> dict:
        base_hash = _hash(self.base_model)
        try:
            info = json.loads(info_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        if info.get("base_hash") == base_hash and published_model().exists():
            self.agent = QAgent.load(published_model())
            log(f"Lerne weiter mit Champion-Version {info.get('version')} "
                f"({info.get('learned', 0)} gelernte Kämpfe)")
            return info
        # Erster Start oder ein neuer Champion wurde ins Repository gepusht: mit ihm anfangen
        self.agent = QAgent.load_or_new(self.base_model)
        info = {"version": int(info.get("version", 0)) + 1, "base_hash": base_hash, "learned": 0,
                "rejected": 0, "sources": {}, "strength": None, "checks": 0,
                "updated": _now(), "episodes": self.agent.episodes}
        self._publish(info)
        log(f"Champion-Training startet mit dem Modell aus dem Repository (Version {info['version']})")
        return info

    def _publish(self, info: dict) -> None:
        snapshot = QAgent.from_dict(self.agent.to_dict())
        snapshot.epsilon = config.DIFFICULTIES[STUFE]["epsilon"]
        published_model().parent.mkdir(parents=True, exist_ok=True)
        snapshot.save(published_model())
        info.update(updated=_now(), episodes=self.agent.episodes)
        _write_json(info_path(), info)
        self.info = info

    # ---------------------------------------------------------- Lernen
    def learn_file(self, path: Path) -> bool:
        """Eine Aufzeichnung nachspielen und daraus lernen. False = verworfen."""
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            left, right = verify(record)
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            self.info["rejected"] = self.info.get("rejected", 0) + 1
            return False
        finally:
            path.unlink(missing_ok=True)
        replay(left, right, self.agent, self.reaction)
        source = str(record.get("source", "?")).split(":")[0]
        self.info["learned"] = self.info.get("learned", 0) + 1
        self.info.setdefault("sources", {})[source] = self.info["sources"].get(source, 0) + 1
        for _ in range(REHEARSAL):                      # Wiederholung gegen die Bots
            self.trainer.run_episode("adaptiv", _NoWriter())
        self.since_check += 1
        return True

    def check(self, strength: float | None = None) -> str:
        """Prüfen und je nach Ergebnis veröffentlichen, behalten oder zurückgehen."""
        from server.trainer import check_strength
        strength = check_strength(self.agent, self.reaction, CHECK_MATCHES) if strength is None else strength
        best = self.info.get("strength")
        self.since_check = 0
        self.info["checks"] = self.info.get("checks", 0) + 1
        if best is None or strength >= best - TOLERANCE:
            self.info["version"] = self.info.get("version", 0) + 1
            self.info["strength"] = round(strength if best is None else max(strength, best), 4)
            self._publish(self.info)
            log(f"Champion-Version {self.info['version']} veröffentlicht (Stärke {strength:.0%})")
            return "veroeffentlicht"
        if strength < best - REVERT_BELOW:
            self.agent.__dict__.update(QAgent.load(published_model()).__dict__)
            log(f"Stärke {strength:.0%} statt {best:.0%}: zurück zum letzten guten Stand")
            _write_json(info_path(), self.info)
            return "zurueck"
        log(f"Stärke {strength:.0%} (bester {best:.0%}): noch nicht veröffentlicht")
        _write_json(info_path(), self.info)
        return "behalten"

    def work(self, limit: int = 50) -> int:
        """Ein Durchgang: wartende Kämpfe lernen, bei Bedarf prüfen. Gibt die Zahl zurück."""
        done = 0
        for path in sorted(inbox_dir().glob("*.json"))[:limit]:
            done += self.learn_file(path)
            if self.since_check >= CHECK_EVERY:
                self.check()
        if done:
            _write_json(info_path(), self.info)
        return done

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


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def log(text: str) -> None:
    stamp = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] [Champion] {text}", flush=True)


def run_worker() -> None:
    """Einstieg des Lern-Prozesses (startet der Mehrspieler-Server)."""
    if hasattr(os, "nice"):
        try:
            os.nice(10)                   # niedrigere Priorität als die Kämpfe
        except OSError:
            pass
    import server.trainer as trainer
    trainer.PRINT_EVERY = 10**9          # keine Fortschrittszeilen der Bot-Wiederholung
    LiveTrainer().run_forever()


def start_worker():
    """Startet den Lern-Prozess im Hintergrund (eigener Prozess = kein Ruckeln im Kampf)."""
    import multiprocessing
    process = multiprocessing.Process(target=run_worker, name="champion-training", daemon=True)
    process.start()
    return process
