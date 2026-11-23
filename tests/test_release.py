"""Tests für Versionsnummern, EXE-Daten, Download über den Server und das Update im Spiel."""

import hashlib
import json
import os
import time
import urllib.error
import urllib.request

import pygame
import pytest

from client import updater, userdata
from client.app import App
from client.scenes.menus import TitleScene
from client.scenes.update_scene import UpdateScene
from client.settings import Settings
from server import downloads
from shared import config, netplay
from shared.version import GAME_VERSION, is_newer, is_valid, parse_version
from tests.test_multiplayer import server_address  # noqa: F401  (Fixture: echter Server im Thread)
from tools import build_exe


# ------------------------------------------------------------------ Versionen
def test_version_numbers_compare_correctly():
    assert parse_version("1.10.2") == (1, 10, 2) and parse_version("v2.0") == (2, 0)
    assert parse_version("kaputt") == (0,)
    assert is_newer("1.10.0", "1.9.9") and is_newer("2.0", "1.99.99") and is_newer("1.0.1", "1.0")
    assert not is_newer("1.0.0", "1.0.0") and not is_newer("1.0", "1.0.0") and not is_newer("x", "1.0.0")
    assert is_valid("1.2.3") and not is_valid("1.2") and not is_valid("1.2.x")
    assert is_valid(GAME_VERSION)


def test_web_address_of_the_server():
    assert netplay.http_url("volt.hostedbyfps.com", "/api/version", 8766) == "https://volt.hostedbyfps.com/api/version"
    assert netplay.http_url("192.168.1.20", "download", 8766) == "http://192.168.1.20:8766/download"
    assert netplay.http_url("https://volt.hostedbyfps.com/", "/download", 8766) == "https://volt.hostedbyfps.com/download"


# ------------------------------------------------------------ Daten der EXE
def make_bundle(folder, server="volt.hostedbyfps.com"):
    (folder / "models").mkdir(parents=True)
    (folder / "logs").mkdir()
    (folder / "models" / "champion.json").write_text('{"episodes": 5}', encoding="utf-8")
    (folder / "logs" / "training_champion.csv").write_text("episode\n1\n", encoding="utf-8")
    (folder / "defaults.json").write_text(json.dumps({"multiplayer_server": server}), encoding="utf-8")
    return folder


def test_exe_copies_its_data_on_first_start(tmp_path):
    bundle, data = make_bundle(tmp_path / "bundle"), tmp_path / "daten"
    assert userdata.prepare(bundle, data, frozen=True) is True
    assert (data / "models" / "champion.json").read_text(encoding="utf-8") == '{"episodes": 5}'
    assert (data / "logs" / "training_champion.csv").exists()
    assert (data / "version.txt").read_text(encoding="utf-8") == GAME_VERSION
    assert userdata.prepare(bundle, data, frozen=True) is False      # zweiter Start: nichts zu tun
    assert userdata.prepare(bundle, data, frozen=False) is False     # ohne EXE: nie


def test_update_replaces_models_but_keeps_player_data(tmp_path):
    bundle, data = make_bundle(tmp_path / "bundle"), tmp_path / "daten"
    userdata.prepare(bundle, data, frozen=True)
    (data / "models" / "champion.json").write_text('{"episodes": 999}', encoding="utf-8")
    (data / "models" / "profiles").mkdir()
    (data / "models" / "profiles" / "standard.json").write_text("{}", encoding="utf-8")
    (data / "logs" / "live_kaempfe.csv").write_text("eigene Kämpfe", encoding="utf-8")
    (data / "version.txt").write_text("0.9.0", encoding="utf-8")       # alte Version installiert
    assert userdata.prepare(bundle, data, frozen=True) is True
    assert (data / "models" / "champion.json").read_text(encoding="utf-8") == '{"episodes": 5}'
    assert (data / "models" / "profiles" / "standard.json").exists()
    assert (data / "logs" / "live_kaempfe.csv").read_text(encoding="utf-8") == "eigene Kämpfe"


def test_exe_brings_its_default_server(tmp_path):
    userdata.prepare(make_bundle(tmp_path / "bundle"), tmp_path / "daten", frozen=True)
    assert config.MULTIPLAYER_SERVER == "volt.hostedbyfps.com"
    assert Settings().multiplayer_server == "volt.hostedbyfps.com"     # neue Spieler: gleich richtig


# --------------------------------------------------------- Download auf dem Server
def publish_fake_exe(version="9.9.9", content=b"MZ-neue-version" * 100, sha=None):
    folder = config.DOWNLOAD_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "KI-im-Ring.exe").write_bytes(content)
    info = {"version": version, "file": "KI-im-Ring.exe", "size": len(content),
            "sha256": sha or hashlib.sha256(content).hexdigest()}
    (folder / "version.json").write_text(json.dumps(info), encoding="utf-8")
    return content


def test_download_info_without_and_with_exe():
    assert downloads.latest() is None
    assert downloads.version_info()["download"] is None
    content = publish_fake_exe()
    info = downloads.version_info()
    assert info["download"]["version"] == "9.9.9" and info["download_path"] == "/download"
    assert info["download"]["size"] == len(content)
    assert downloads.exe_bytes()[1] == content


def test_damaged_exe_is_not_offered_for_download():
    publish_fake_exe(sha="0" * 64)
    assert downloads.exe_bytes() is None


def get(address, path):
    with urllib.request.urlopen(f"http://{address}{path}", timeout=10) as response:
        return response.status, dict(response.headers), response.read()


def test_server_routes_for_version_and_download(server_address):  # noqa: F811
    with pytest.raises(urllib.error.HTTPError) as error:
        get(server_address, "/download")
    assert error.value.code == 404
    content = publish_fake_exe()
    status, headers, body = get(server_address, "/api/version")
    assert json.loads(body)["download"]["version"] == "9.9.9"
    status, headers, body = get(server_address, "/download")
    assert status == 200 and body == content
    assert 'filename="KI-im-Ring.exe"' in headers["Content-Disposition"]
    assert headers["X-Game-Version"] == "9.9.9"
    assert "Spiel laden" in get(server_address, "/")[2].decode("utf-8")           # kleiner Knopf oben rechts


# ------------------------------------------------------------- Update im Spiel
def wait(thing, seconds=10):
    deadline = time.monotonic() + seconds
    while not thing.done and time.monotonic() < deadline:
        time.sleep(0.02)
    assert thing.done


def test_update_check_finds_a_newer_version(server_address):  # noqa: F811
    publish_fake_exe(version="9.9.9")
    check = UpdateCheck_for(server_address)
    assert check.available["version"] == "9.9.9"
    assert check.available["url"] == f"http://{server_address}/download"


def UpdateCheck_for(address, current=GAME_VERSION):
    check = updater.UpdateCheck(address, current=current)
    wait(check)
    return check


def test_update_check_ignores_same_or_older_versions(server_address):  # noqa: F811
    publish_fake_exe(version="1.0.0")
    assert UpdateCheck_for(server_address, current="1.0.0").available is None
    assert UpdateCheck_for(server_address, current="2.0.0").available is None


def test_update_check_survives_an_unreachable_server():
    check = UpdateCheck_for("127.0.0.1:1")
    assert check.available is None and check.error


def test_download_saves_and_verifies_the_new_exe(server_address, tmp_path):  # noqa: F811
    content = publish_fake_exe()
    info = UpdateCheck_for(server_address).available
    target = tmp_path / "KI-im-Ring.neu.exe"
    download = updater.Download(info, target)
    wait(download)
    assert download.ok and download.progress == 1.0 and target.read_bytes() == content
    broken = updater.Download({**info, "sha256": "f" * 64}, tmp_path / "kaputt.exe")
    wait(broken)
    assert not broken.ok and "Prüfsumme" in broken.error and not (tmp_path / "kaputt.exe").exists()


def test_swap_script_replaces_and_restarts(tmp_path):
    old, new = tmp_path / "KI-im-Ring.exe", tmp_path / "KI-im-Ring.neu.exe"
    script = updater.write_swap_script(old, new, [4242, 4241], folder=tmp_path)
    text = script.read_text(encoding="utf-8")
    assert 'PID eq 4242' in text and 'PID eq 4241' in text
    assert f'move /y "{new}" "{old}"' in text and f'start "" "{old}"' in text
    assert "VERSUCHE" in text and "\r\n" in script.read_bytes().decode("utf-8")
    assert "_MEIPASS2" not in updater.clean_environment()
    assert updater.download_target(old) == new


# ------------------------------------------------------------- Bildschirme
@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    application = App()
    application.use_server = False
    return application


class FakeCheck:
    done = True

    def __init__(self, available):
        self.available = available


class FakeDownload:
    def __init__(self, info, target, ok=True):
        self.info, self.target, self.done, self.ok, self.progress, self.error = info, target, True, ok, 1.0, ""


def render(scene):
    world, ui = pygame.Surface((320, 180)), pygame.Surface((640, 360), pygame.SRCALPHA)
    scene.update()
    scene.draw_world(world)
    scene.draw_ui(ui)


def key(scene, k):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, unicode="", mod=0))


INFO = {"version": "9.9.9", "size": 27_000_000, "url": "http://example.invalid/download"}


def test_title_shows_the_update_and_opens_the_download_page(app, monkeypatch):
    opened = []
    monkeypatch.setattr(updater, "open_download_page", opened.append)
    title = TitleScene(app)
    assert title.update_available() is None
    app.update_check = FakeCheck(INFO)
    render(title)
    key(title, pygame.K_u)                    # ohne EXE: Browser öffnen
    assert opened == [INFO] and title.next_scene is None


def test_title_starts_the_update_in_the_exe(app, monkeypatch):
    monkeypatch.setattr(config, "FROZEN", True)
    monkeypatch.setattr(updater, "Download", lambda info, target: FakeDownload(info, target))
    app.update_check = FakeCheck(INFO)
    title = TitleScene(app)
    key(title, pygame.K_u)
    assert isinstance(title.next_scene, UpdateScene)


def test_update_scene_restarts_after_a_successful_download(app, tmp_path):
    installed = []
    scene = UpdateScene(app, INFO, target=tmp_path / "neu.exe",
                        download_factory=lambda info, target: FakeDownload(info, target),
                        installer=installed.append)
    render(scene)
    key(scene, pygame.K_RETURN)
    assert installed == [tmp_path / "neu.exe"] and scene.quit_requested


def test_update_scene_goes_back_when_the_download_failed(app, tmp_path):
    scene = UpdateScene(app, INFO, target=tmp_path / "neu.exe",
                        download_factory=lambda info, target: FakeDownload(info, target, ok=False),
                        installer=lambda path: pytest.fail("darf nicht installieren"))
    render(scene)
    key(scene, pygame.K_RETURN)
    assert isinstance(scene.next_scene, TitleScene) and not scene.quit_requested


# ------------------------------------------------------------ Build-Skript
def test_build_helpers(tmp_path, monkeypatch):
    version_file = tmp_path / "version.py"
    version_file.write_text('GAME_VERSION = "1.2.3"\n', encoding="utf-8")
    monkeypatch.setattr(build_exe, "VERSION_FILE", version_file)
    assert build_exe.current_version() == "1.2.3" and build_exe.suggest_next("1.2.3") == "1.2.4"
    build_exe.set_version("2.0.0")
    assert build_exe.current_version() == "2.0.0"
    with pytest.raises(ValueError):
        build_exe.set_version("zwei")
    monkeypatch.setattr(build_exe, "BUILD_DIR", tmp_path / "build")
    data = build_exe.prepare_bundle_data("volt.hostedbyfps.com")
    assert (data / "models" / "champion.json").exists()
    assert json.loads((data / "defaults.json").read_text(encoding="utf-8")) == {
        "multiplayer_server": "volt.hostedbyfps.com"}
    exe = tmp_path / "KI-im-Ring.exe"
    exe.write_bytes(b"abc")
    info = build_exe.file_info(exe, "2.0.0")
    assert info["sha256"] == hashlib.sha256(b"abc").hexdigest() and info["size"] == 3
