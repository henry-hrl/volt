"""Tests: Raspberry Pi als Server mit eigenem WLAN (pi/), Konten pro Server, Datenbank abschaltbar."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pygame
import pytest

from client.settings import Settings
from server import champion_store
from shared import config

ROOT = Path(__file__).resolve().parent.parent
FPS = "volt.hostedbyfps.com"


# ------------------------------------------------------------------ Konten pro Server
def test_each_server_keeps_its_own_account():
    settings = Settings(multiplayer_server=FPS)
    settings.apply()
    settings.player_name, settings.name_chosen, settings.account_token = "LEA", True, "fpstoken"
    settings.remember_account({"crowns": 9, "crown": True, "owned": ["cap"], "chosen": ["cap"]})
    settings.multiplayer_server = config.PI_SERVER_ADDRESS          # zum Pi wechseln
    settings.apply()
    assert not settings.registered and settings.crowns == 0 and not settings.crown
    assert settings.player_name == "LEA"                            # Name wird vorgeschlagen
    settings.account_token, settings.crowns = "pitoken", 2           # auf dem Pi registriert
    settings.save()
    loaded = Settings.load()
    loaded.apply()
    assert (loaded.account_token, loaded.crowns) == ("pitoken", 2)
    loaded.multiplayer_server = FPS                                   # zurück zu fps.ms
    loaded.apply()
    assert (loaded.account_token, loaded.crowns, loaded.crown, loaded.owned) == ("fpstoken", 9, True, ["cap"])
    loaded.multiplayer_server = config.PI_SERVER_ADDRESS
    loaded.apply()
    assert loaded.account_token == "pitoken"


def test_old_settings_file_keeps_its_account():
    config.SETTINGS_FILE.write_text(json.dumps({"player_name": "MAX", "name_chosen": True,
                                                "account_token": "abc", "crowns": 4,
                                                "multiplayer_server": FPS}), encoding="utf-8")
    settings = Settings.load()
    settings.apply()
    assert settings.registered and settings.account_server == FPS and settings.crowns == 4


def test_registering_binds_the_account_to_the_server(monkeypatch):
    from client.app import App
    from client.scenes.online_scenes import NameScene
    from tests.test_online_ui import key
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    app = App()
    app.settings.multiplayer_server = config.PI_SERVER_ADDRESS
    app.settings.apply()
    scene = NameScene(app)
    scene.text = "LEA"
    scene._registered({"type": "account", "name": "LEA", "token": "pitoken", "crowns": 0})
    assert app.settings.account_server == config.PI_SERVER_ADDRESS


# ------------------------------------------------------------------ Spiel: Server-Liste
def test_server_list_switches_to_the_pi(monkeypatch):
    from client.app import App
    from client.scenes import server_picker
    from client.scenes.online_scenes import MultiplayerMenuScene, ServerAddressScene
    from tests.test_online_ui import FakeClient, key, render
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    monkeypatch.setattr("client.scenes.online_scenes.new_client", lambda *a: FakeClient())
    checked = []

    class Check:
        def __init__(self, address):
            checked.append(address)
            self.done, self.ok, self.message = len(checked) > 1, True, "Server gefunden"

        def update(self):
            self.done = True

        def cancel(self):
            pass
    monkeypatch.setattr(server_picker, "ServerCheck", Check)
    app = App()
    app.settings.player_name, app.settings.account_token = "LEA", "abc"
    menu = MultiplayerMenuScene(app)
    menu.menu.selected = 3
    key(menu, pygame.K_RETURN)                                    # SERVER: Liste klappt auf
    assert menu.server_picker.is_open
    render(menu)
    picker = menu.server_picker
    picker.selected = [address for _, address in picker.entries()].index(config.PI_SERVER_ADDRESS)
    key(menu, pygame.K_RETURN)                                    # PI-WLAN wählen -> wird geprüft
    render(menu)
    assert checked == [config.PI_SERVER_ADDRESS] and config.MULTIPLAYER_SERVER == config.PI_SERVER_ADDRESS
    assert isinstance(menu.next_scene, MultiplayerMenuScene) and menu.next_scene.notice == "SERVER GEFUNDEN"
    assert not app.settings.registered            # auf dem Pi gibt es noch kein Konto -> Name holen
    other = MultiplayerMenuScene(app)
    other.menu.selected = 3
    key(other, pygame.K_RETURN)
    other.server_picker.selected = len(other.server_picker.entries()) - 1
    key(other, pygame.K_RETURN)                                   # ANDERE ADRESSE ...
    other.update()
    assert isinstance(other.next_scene, ServerAddressScene)


# ------------------------------------------------------------------ Server auf dem Pi
def test_database_can_be_switched_off(monkeypatch, tmp_path):
    db_file = tmp_path / "champion_db.txt"
    db_file.write_text("mysql://a:b@h/d\n", encoding="utf-8")
    monkeypatch.setattr(champion_store, "DB_FILE", db_file)
    assert champion_store.database_url() == "mysql://a:b@h/d"
    for value in ("aus", "AUS", "off"):
        monkeypatch.setenv("CHAMPION_DB", value)
        assert champion_store.database_url() == ""


def test_server_runs_without_pygame():
    """Auf dem Pi wird kein pygame installiert (pi/requirements-pi.txt)."""
    code = ("import sys; sys.modules['pygame'] = None; import server.multiplayer_server, "
            "server.live_training, server.powerups, server.accounts; print('ok')")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.stdout.strip() == "ok", result.stderr


def test_pi_files_fit_together():
    setup = (ROOT / "pi" / "einrichten.sh").read_bytes()
    status = (ROOT / "pi" / "status.sh").read_bytes()
    wlan = (ROOT / "pi" / "wlan.sh").read_bytes().decode("utf-8")
    for script in (setup, status, wlan.encode("utf-8")):
        assert b"\r\n" not in script                        # sonst läuft bash auf dem Pi nicht
    text = setup.decode("utf-8")
    ip, port = config.PI_SERVER_ADDRESS.split(":")
    assert f"PI_IP={ip}" in text and f"PORT={port}" in text and str(config.MULTIPLAYER_PORT) == port
    assert "CHAMPION_DB=$DB_WERT" in text and "pi/requirements-pi.txt" in text
    assert f"PI_IP={ip}" in wlan and "pi/wlan.sh" in text
    assert "read -r -p \"Passwort" not in text          # Standard: offenes WLAN, keine Frage
    assert "wifi-sec.pmf disable" in wlan                # sonst klappt WPA mit Windows oft nicht
    requirements = (ROOT / "pi" / "requirements-pi.txt").read_text(encoding="utf-8")
    assert "websockets" in requirements and "pygame" not in requirements.split("\n", 1)[1]
    assert "*.sh text eol=lf" in (ROOT / ".gitattributes").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "win32" and not any(
    (Path(p) / "bash.exe").exists() for p in os.environ.get("PATH", "").split(os.pathsep)),
    reason="bash fehlt")
def test_pi_scripts_have_valid_syntax():
    for name in ("einrichten.sh", "status.sh", "wlan.sh"):
        result = subprocess.run(["bash", "-n", str(ROOT / "pi" / name)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
