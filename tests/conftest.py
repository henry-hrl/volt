"""Gemeinsame Hilfsfunktionen für die Tests."""

import pytest

from shared.actions import Action
from shared.engine import Engine


def make_engine(distance: float = 40.0) -> Engine:
    """Engine ohne Intro/Pause, Kämpfer stehen im gewünschten Abstand in Ringmitte."""
    engine = Engine(intro_ticks=0, break_ticks=0)
    engine.fighters[0].x = 140.0
    engine.fighters[1].x = 140.0 + distance
    return engine


def run(engine: Engine, left=Action.NONE, right=Action.NONE, ticks: int = 1) -> list:
    """Lässt die Engine mehrere Ticks mit festen Eingaben laufen, sammelt alle Ereignisse."""
    events = []
    for _ in range(ticks):
        events += engine.step(left, right)
    return events


def press(engine: Engine, left=Action.NONE, right=Action.NONE) -> list:
    """Ein Tick mit Eingabe, danach wird nichts mehr gedrückt (wie ein kurzer Tastendruck)."""
    return engine.step(left, right)


@pytest.fixture
def engine():
    return make_engine()


@pytest.fixture(autouse=True)
def isolated_model_files(tmp_path, monkeypatch):
    """Tests dürfen die echten Modelle und Spielerprofile nie verändern:
    Alle Speicherorte zeigen während der Tests in einen leeren Temp-Ordner."""
    from shared import config
    monkeypatch.setattr(config, "MODEL_DIR", tmp_path / "models")
    monkeypatch.setenv("KI_DATEN", str(tmp_path / "live_daten"))   # Champion-Training nie im Projekt
    # Tests benutzen NIE die echte Champion-Datenbank
    from server import champion_store
    monkeypatch.delenv("CHAMPION_DB", raising=False)
    monkeypatch.setattr(champion_store, "DB_FILE", tmp_path / "champion_db.txt")
    # ... und nie das echte Admin-Passwort
    from server import admin
    monkeypatch.delenv("ADMIN_PASSWORT", raising=False)
    monkeypatch.setattr(admin, "PASSWORD_FILE", tmp_path / "admin_passwort.txt")
    monkeypatch.setattr(admin, "GUARD", admin.Guard())
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path / "models" / "profiles")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(config, "DOWNLOAD_DIR", tmp_path / "downloads")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "einstellungen.json")
    monkeypatch.setattr(config, "CONTROLS", dict(config.CONTROLS))   # Tests dürfen Tasten ändern
    for name in ("SOUND_VOLUME", "MUSIC_VOLUME", "DEBUG_AT_START", "DEBUG_SIZE", "MULTIPLAYER_SERVER",
                 "MULTIPLAYER_SERVER_DEFAULT"):
        monkeypatch.setattr(config, name, getattr(config, name))     # ... und Einstellungen
