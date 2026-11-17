"""Baut aus dem Spiel eine einzelne EXE-Datei für Windows (mit PyInstaller).

Starten:  build_exe.bat           (fragt nach der Versionsnummer)
oder:     python -m tools.build_exe --version 1.1.0 --publish

Was passiert:
  1. Versionsnummer setzen (shared/version.py)
  2. Tests laufen lassen (abschaltbar mit --ohne-tests)
  3. PyInstaller packt Python, pygame-ce, numpy, websockets und das Spiel in EINE Datei.
     Mitgeliefert werden die trainierten Modelle, die Trainings-Logs (für die KI-Statistik)
     und die Voreinstellung für die Server-Adresse.
  4. Kurzer Selbsttest der fertigen EXE (Smoke-Test: Bot gegen KI, ein paar Sekunden)
  5. Mit --publish: EXE und version.json nach downloads/ kopieren. Nach "git push" liefert
     der Mehrspieler-Server (z. B. bei Render) genau diese Datei unter /download aus, und
     alle Spiele mit älterer Version bieten das Update an.

Ergebnis: dist/KI-im-Ring.exe
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shared import version as version_module  # noqa: E402

EXE_NAME = "KI-im-Ring"
DIST_DIR = ROOT / "dist"
# Zwischendateien im Temp-Ordner von Windows: Liegt das Projekt in OneDrive, würde OneDrive
# die vielen Zwischendateien sonst synchronisieren und dabei sperren ("Zugriff verweigert").
BUILD_DIR = Path(tempfile.gettempdir()) / "ki-im-ring-build"
DOWNLOAD_DIR = ROOT / "downloads"
VERSION_FILE = ROOT / "shared" / "version.py"
# Pakete, die nur das Training/die Tests brauchen – sie würden die EXE nur größer machen.
EXCLUDES = ("matplotlib", "tkinter", "pytest", "_pytest", "IPython", "PIL", "pygame.examples",
            "pygame.tests", "numpy.tests", "server.trainer", "tools")


def step(text: str) -> None:
    print(f"\n=== {text} ===", flush=True)


# ---------------------------------------------------------------- Version
def current_version() -> str:
    match = re.search(r'GAME_VERSION = "([^"]+)"', VERSION_FILE.read_text(encoding="utf-8"))
    return match.group(1) if match else "0.0.0"


def set_version(new: str) -> None:
    """Schreibt die neue Versionsnummer in shared/version.py."""
    if not version_module.is_valid(new):
        raise ValueError(f"Ungültige Version '{new}' (Beispiel: 1.2.0)")
    text = VERSION_FILE.read_text(encoding="utf-8")
    text = re.sub(r'GAME_VERSION = "[^"]+"', f'GAME_VERSION = "{new}"', text, count=1)
    VERSION_FILE.write_text(text, encoding="utf-8")


def suggest_next(version: str) -> str:
    parts = list(version_module.parse_version(version)) + [0, 0, 0]
    major, minor, patch = parts[:3]
    return f"{major}.{minor}.{patch + 1}"


def ask_version() -> str:
    """Fragt in der Konsole nach der Versionsnummer (Enter = Vorschlag übernehmen)."""
    current = current_version()
    proposal = suggest_next(current)
    while True:
        answer = input(f"Aktuelle Version {current}. Neue Version? [Enter = {proposal}, "
                       f"'gleich' = {current} behalten]: ").strip()
        if not answer:
            return proposal
        if answer.lower() == "gleich":
            return current
        if version_module.is_valid(answer):
            return answer
        print("  Bitte im Format 1.2.0 eingeben.")


# ---------------------------------------------------------------- Daten
def default_server() -> str:
    """Server-Adresse, die in der EXE voreingestellt wird: die aus den eigenen Einstellungen."""
    try:
        settings = json.loads((ROOT / "einstellungen.json").read_text(encoding="utf-8"))
        return settings.get("multiplayer_server") or ""
    except (OSError, ValueError):
        return ""


def prepare_bundle_data(server: str) -> Path:
    """Stellt die Dateien zusammen, die in die EXE kommen (Modelle, Logs, Voreinstellungen)."""
    data = BUILD_DIR / "bundle"
    if data.exists():
        shutil.rmtree(data)
    (data / "models").mkdir(parents=True)
    (data / "logs").mkdir(parents=True)
    for name in ("anfaenger", "profi", "champion"):
        source = ROOT / "server" / "models" / f"{name}.json"
        if source.exists():
            shutil.copy2(source, data / "models" / source.name)
    logs = ROOT / "server" / "logs"
    for pattern in ("training_*.csv", "training_summary.json"):
        for source in logs.glob(pattern):
            shutil.copy2(source, data / "logs" / source.name)
    (data / "defaults.json").write_text(json.dumps({"multiplayer_server": server}, indent=2),
                                        encoding="utf-8")
    return data


def make_icon() -> Path:
    """Das Fenster-Symbol des Spiels (roter Boxhandschuh) als großes PNG für die EXE."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    from client.main import window_icon
    pygame.init()
    icon = pygame.transform.scale(window_icon(), (256, 256))
    path = BUILD_DIR / "icon.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(icon, str(path))
    return path


# ---------------------------------------------------------------- Bauen
def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        step("PyInstaller installieren")
        subprocess.run([sys.executable, "-m", "pip", "install", "-r",
                        str(ROOT / "requirements-build.txt")], check=True)


def run_tests() -> None:
    step("Tests")
    result = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit("Tests fehlgeschlagen - die EXE wird nicht gebaut.")


def run_pyinstaller(data: Path, icon: Path | None) -> Path:
    step("EXE bauen (dauert 1-3 Minuten)")
    separator = os.pathsep   # ";" unter Windows
    command = [
        sys.executable, "-m", "PyInstaller", str(ROOT / "client" / "main.py"),
        "--name", EXE_NAME, "--onefile", "--windowed", "--noconfirm", "--clean",
        "--distpath", str(DIST_DIR), "--workpath", str(BUILD_DIR / "pyinstaller"),
        "--specpath", str(BUILD_DIR), "--paths", str(ROOT),
        "--add-data", f"{data / 'models'}{separator}models",
        "--add-data", f"{data / 'logs'}{separator}logs",
        "--add-data", f"{data / 'defaults.json'}{separator}.",
        "--add-data", f"{ROOT / 'client' / 'assets'}{separator}client/assets",
        "--collect-submodules", "websockets",
        "--log-level", "WARN",
    ]
    if icon is not None:
        command += ["--icon", str(icon)]
    for module in EXCLUDES:
        command += ["--exclude-module", module]
    subprocess.run(command, cwd=ROOT, check=True)
    exe = DIST_DIR / f"{EXE_NAME}.exe"
    if not exe.exists():
        raise SystemExit("PyInstaller hat keine EXE erzeugt.")
    return exe


def smoke_test(exe: Path) -> None:
    """Startet die fertige EXE kurz im Smoke-Test-Modus (Bot gegen KI) und prüft, dass sie
    sauber beendet wird. Das Fenster ist dabei kurz zu sehen."""
    step("Selbsttest der EXE")
    started = time.perf_counter()
    try:
        result = subprocess.run([str(exe), "--smoke", "--seconds", "3"], timeout=120)
    except subprocess.TimeoutExpired:
        raise SystemExit("Die EXE hat sich im Selbsttest nicht beendet.")
    if result.returncode != 0:
        raise SystemExit(f"Die EXE ist im Selbsttest abgestürzt (Code {result.returncode}).")
    print(f"  OK ({time.perf_counter() - started:.0f} s inklusive Entpacken)")


def file_info(exe: Path, version: str) -> dict:
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    return {"version": version, "file": exe.name, "size": exe.stat().st_size, "sha256": digest,
            "built": datetime.now().isoformat(timespec="seconds")}


def publish(exe: Path, info: dict) -> None:
    """Legt die EXE in downloads/ – von dort liefert der Mehrspieler-Server sie aus."""
    step("Zum Herunterladen bereitstellen (downloads/)")
    DOWNLOAD_DIR.mkdir(exist_ok=True)
    shutil.copy2(exe, DOWNLOAD_DIR / exe.name)
    (DOWNLOAD_DIR / "version.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"  {DOWNLOAD_DIR / exe.name}")


# ---------------------------------------------------------------- Ablauf
def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Baut KI-im-Ring.exe")
    parser.add_argument("--version", help="neue Versionsnummer, z. B. 1.1.0 (sonst wird gefragt)")
    parser.add_argument("--server", help="voreingestellte Server-Adresse (Standard: aus einstellungen.json)")
    parser.add_argument("--publish", action="store_true", help="EXE nach downloads/ kopieren")
    parser.add_argument("--ohne-tests", action="store_true", help="Tests überspringen")
    parser.add_argument("--ohne-selbsttest", action="store_true", help="EXE nicht kurz starten")
    args = parser.parse_args(argv)

    version = args.version or ask_version()
    if version != current_version():
        set_version(version)
        print(f"Version auf {version} gesetzt (shared/version.py)")
    server = args.server if args.server is not None else default_server()
    print(f"Version {version}, voreingestellter Server: {server or '127.0.0.1:8766 (Standard)'}")

    ensure_pyinstaller()
    if not args.ohne_tests:
        run_tests()
    data = prepare_bundle_data(server)
    try:
        icon = make_icon()
    except Exception as error:   # ohne Symbol geht es auch
        print(f"  Hinweis: kein Symbol ({error})")
        icon = None
    exe = run_pyinstaller(data, icon)
    if not args.ohne_selbsttest:
        smoke_test(exe)
    info = file_info(exe, version)
    (DIST_DIR / "version.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    if args.publish:
        publish(exe, info)

    step("Fertig")
    print(f"  EXE: {exe}  ({info['size'] / 1024 / 1024:.1f} MB, Version {version})")
    if args.publish:
        print("  Damit alle das Update bekommen, jetzt hochladen:")
        print(f'    git add shared/version.py downloads && git commit -m "Version {version}" && git push')
        print("  Danach baut Render den Server neu und bietet die neue Version unter /download an.")
    else:
        print("  Zum Verteilen über den Server: build_exe.bat erneut mit Veröffentlichen starten")
        print(f"  (oder: python -m tools.build_exe --version {version} --publish)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
