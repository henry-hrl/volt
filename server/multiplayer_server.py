"""Der Mehrspieler-Server: Menschen boxen über das Netzwerk gegeneinander.

Starten:  start_multiplayer_server.bat   (oder: python -m server.multiplayer_server)

Der Server kann auf einem ANDEREN Rechner laufen als die Spiele (im selben WLAN oder im
Internet). Die Spieler tragen seine Adresse im Spiel unter MEHRSPIELER -> SERVER ein.

Bei einem Hoster wie Render:  Build Command  pip install -r requirements-server.txt
                              Start Command  python -m server.multiplayer_server
(der Port kommt dort automatisch aus der Umgebungsvariable PORT).

Diese Datei enthält nur den Netzwerk-Teil:
  * WebSocket-Verbindungen der Spiele  -> Nachrichten an den PartyManager weitergeben
  * der Takt: 60-mal pro Sekunde alle Kämpfe weiterrechnen
  * normale Web-Anfragen (Browser)     -> Webseite mit Live-Statistik (server/website.py)

Die eigentliche Logik (Partys, Turniere, Kämpfe) steht in server/multiplayer_rooms.py.
"""

from __future__ import annotations

import argparse
import asyncio
import http
import json
import logging
import os
import socket
import sys
import time

import websockets

from websockets.datastructures import Headers
from websockets.http11 import Response

from server import downloads, live_training, website
from server.multiplayer_rooms import (Match, Party, PartyManager, Player, Tournament,  # noqa: F401
                                      log)
from shared import config, netplay


async def handle_connection(websocket, manager: PartyManager) -> None:
    outbox: asyncio.Queue = asyncio.Queue()

    def send(message: dict) -> None:
        # Hängt ein Spiel hinterher, werden veraltete Zustände weggelassen – aber NIE der letzte
        # Zustand eines Kampfs (der mit der Statistik): Ohne ihn bliebe das Spiel im Kampf
        # hängen, käme nie zum Ergebnis und könnte keine Revanche wählen.
        if netplay.may_skip(message) and outbox.qsize() > 60:
            return
        outbox.put_nowait(message)

    async def writer() -> None:
        while True:
            await websocket.send(json.dumps(await outbox.get(), separators=(",", ":")))

    player = Player(send)
    manager.connect(player)
    writer_task = asyncio.create_task(writer())
    try:
        async for text in websocket:
            try:
                message = json.loads(text)
            except json.JSONDecodeError:
                send({"type": "error", "message": "Kein gültiges JSON"})
                continue
            manager.handle(player, message)
    except websockets.ConnectionClosed:
        pass
    finally:
        manager.drop(player)
        writer_task.cancel()


async def ticker(manager: PartyManager) -> None:
    """Der Herzschlag des Servers: 60-mal pro Sekunde alle Partys weiterrechnen."""
    interval = 1.0 / config.TICKS_PER_SECOND
    next_time = time.monotonic()
    while True:
        manager.tick_all()
        next_time += interval
        delay = next_time - time.monotonic()
        if delay < -0.25:           # stark im Rückstand (z. B. PC war kurz eingefroren)
            next_time = time.monotonic()
            delay = 0
        await asyncio.sleep(max(0.0, delay))


def answer_web_request(connection, request, manager: PartyManager):
    """Beantwortet normale Web-Anfragen (Browser, Erreichbarkeits-Prüfung des Hosters).
    Echte WebSocket-Anfragen der Spiele bekommen None und werden durchgelassen.

        /             die Webseite mit Live-Statistik
        /api/stats    die Zahlen als JSON (holt sich die Webseite alle 2 Sekunden)
        /api/version  welche Spielversion es zum Herunterladen gibt (fragt das Spiel ab)
        /download     die Spiel-EXE (siehe server/downloads.py)
        /healthz      kurzes "OK" für die Erreichbarkeits-Prüfung
        /favicon.svg  das Symbol des Spiels (roter Boxhandschuh) für den Browser-Tab
        /api/champion       der neueste (auf dem Server weiter gelernte) Champion als JSON
        /api/champion/info  Version und Stand des Champion-Trainings
    """
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None
    path = request.path.split("?")[0]
    if path == "/download":
        return _download_response(connection)
    if path == "/api/version":
        body, content_type = json.dumps(downloads.version_info(), ensure_ascii=False), "application/json"
    elif path == "/api/stats":
        body, content_type = json.dumps(manager.live_stats(), ensure_ascii=False), "application/json"
    elif path == "/healthz":
        body, content_type = "OK\n", "text/plain"
    elif path in ("/", "/index.html"):
        body, content_type = website.render_page(), "text/html"
    elif path == "/api/champion":
        body, content_type = live_training.champion_bytes().decode("utf-8"), "application/json"
    elif path == "/api/champion/info":
        body, content_type = json.dumps(live_training.champion_info(), ensure_ascii=False), "application/json"
    elif path in ("/favicon.svg", "/favicon.ico"):
        body, content_type = website.favicon_svg(), "image/svg+xml"
    else:
        return connection.respond(http.HTTPStatus.NOT_FOUND, "Diese Seite gibt es nicht.\n")
    response = connection.respond(http.HTTPStatus.OK, body)
    del response.headers["Content-Type"]
    response.headers["Content-Type"] = f"{content_type}; charset=utf-8"
    response.headers["Cache-Control"] = "no-store"
    return response


def _download_response(connection):
    """Schickt die EXE als Datei zum Speichern ("Content-Disposition: attachment")."""
    found = downloads.exe_bytes()
    if found is None:
        return connection.respond(http.HTTPStatus.NOT_FOUND,
                                  "Auf diesem Server liegt noch keine Spiel-Version zum Herunterladen.\n")
    info, data = found
    headers = Headers()
    headers["Content-Type"] = "application/vnd.microsoft.portable-executable"
    headers["Content-Length"] = str(len(data))
    headers["Content-Disposition"] = f'attachment; filename="{info["file"]}"'
    headers["Cache-Control"] = "no-cache"
    headers["X-Game-Version"] = info["version"]
    log(f"Download der Version {info['version']} gestartet")
    return Response(http.HTTPStatus.OK, "OK", headers, data)


async def serve(host: str = config.MULTIPLAYER_BIND, port: int = config.MULTIPLAYER_PORT,
                ready: asyncio.Event | None = None, stop: asyncio.Event | None = None,
                training: bool = False) -> None:
    manager = PartyManager(training=training)
    serve.manager = manager

    async def handler(websocket):
        await handle_connection(websocket, manager)

    def process_request(connection, request):
        return answer_web_request(connection, request, manager)

    # Hoster prüfen den Port oft mit Anfragen, die keine WebSockets sind – das soll das
    # Protokoll nicht mit Fehlermeldungen füllen.
    logging.getLogger("websockets.server").setLevel(logging.CRITICAL)
    # max_size: Kampf-Aufzeichnungen für das Champion-Training sind ein paar KB groß
    async with websockets.serve(handler, host, port, compression=None,
                                max_size=live_training.MAX_RECORD_BYTES + 4096,
                                process_request=process_request) as server:
        serve.port = server.sockets[0].getsockname()[1]
        tick_task = asyncio.create_task(ticker(manager))
        if ready is not None:
            ready.set()
        try:
            await (stop.wait() if stop is not None else asyncio.Future())
        finally:
            tick_task.cancel()


def local_addresses() -> list[str]:
    """IP-Adressen dieses Rechners im lokalen Netz (zum Weitersagen an die Mitspieler)."""
    try:
        names = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    return [ip for ip in names if not ip.startswith("127.")]


def read_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Liest Adresse und Port. Hoster geben den Port in einer Umgebungsvariable vor:
    Render in PORT, fps.ms in SERVER_PORT. Ohne beide gilt der Standard-Port aus config.py."""
    parser = argparse.ArgumentParser(description="Mehrspieler-Server für KI im Ring")
    parser.add_argument("--host", default=config.MULTIPLAYER_BIND,
                        help="Adresse, auf der der Server lauscht (0.0.0.0 = alle)")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("PORT") or os.environ.get("SERVER_PORT")
                                    or config.MULTIPLAYER_PORT))
    parser.add_argument("--ohne-training", action="store_true",
                        help="Champion NICHT mit den Kämpfen weitertrainieren")
    return parser.parse_args(argv)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = read_arguments()
    print("=" * 64)
    print(f"  {config.GAME_TITLE} - Mehrspieler-Server (Port {args.port})")
    print("=" * 64)
    print("  Adresse für die Spiele (MEHRSPIELER -> SERVER):")
    print(f"    auf diesem PC:      127.0.0.1:{args.port}")
    for ip in local_addresses():
        print(f"    im selben Netzwerk: {ip}:{args.port}")
    print("  Über das Internet: Port im Router freigeben oder bei einem Hoster (z. B. Render)")
    print("  starten – dort lautet die Adresse z. B. mein-server.onrender.com oder")
    print("  mein-server.hostedbyfps.com")
    print(f"  Webseite mit Live-Statistik: http://127.0.0.1:{args.port}/")
    print("  Beenden mit Strg+C")
    if not args.ohne_training:
        live_training.start_worker()     # eigener Prozess: Champion lernt aus echten Kämpfen
        print(f"  Champion-Training: an (Daten in {live_training.data_dir()})")
    try:
        asyncio.run(serve(args.host, args.port, training=not args.ohne_training))
    except KeyboardInterrupt:
        log("Server beendet.")
    except OSError as error:
        log(f"Server konnte nicht starten (läuft er schon?): {error}")


if __name__ == "__main__":
    main()
