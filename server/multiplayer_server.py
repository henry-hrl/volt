"""Der Mehrspieler-Server: Menschen boxen über das Netzwerk gegeneinander.

Starten:  start_multiplayer_server.bat   (oder: python -m server.multiplayer_server)

Der Server kann auf einem ANDEREN Rechner laufen als die Spiele (im selben WLAN oder im
Internet). Die Spieler tragen seine Adresse im Spiel unter EINSTELLUNGEN -> SERVER ein.

Bei fps.ms startet ihn app.py (der Port kommt aus der Umgebungsvariable SERVER_PORT).

Diese Datei enthält nur den Netzwerk-Teil:
  * WebSocket-Verbindungen der Spiele  -> Nachrichten an den PartyManager weitergeben
  * der Takt: 60-mal pro Sekunde alle Kämpfe weiterrechnen
  * normale Web-Anfragen (Browser)     -> Webseite mit Live-Statistik (server/website.py)
                                          und Admin-Bereich /admin (server/admin.py)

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

from websockets.asyncio.server import broadcast
from websockets.datastructures import Headers
from websockets.http11 import Response

from server import admin, admin_page, downloads, live_training, website
from server.multiplayer_rooms import (Match, Party, PartyManager, Player, Tournament,  # noqa: F401
                                      log)
from shared import config, netplay


SEND_BUFFER_LIMIT = 64 * 1024   # so viel darf pro Spiel unterwegs sein, bevor Zwischenstände entfallen


async def handle_connection(websocket, manager: PartyManager) -> None:
    def write(text: str, skippable: bool) -> None:
        """Direkt in die Leitung schreiben (ohne Warteschlange – das war bei vielen Spielern der
        Flaschenhals). Hängt ein Spiel hinterher, entfallen veraltete Zwischenstände – aber NIE
        der letzte Zustand eines Kampfs (sonst käme das Spiel nie zum Ergebnis)."""
        transport = websocket.transport
        if skippable and transport is not None and transport.get_write_buffer_size() > SEND_BUFFER_LIMIT:
            return
        broadcast([websocket], text)

    player = Player(lambda message: write(json.dumps(message, separators=(",", ":")),
                                          netplay.may_skip(message)))
    player.send_state = lambda message, text: write(text, netplay.may_skip(message))
    # Admin-Bereich: Spieler rauswerfen = Verbindung schließen
    player.close = lambda: asyncio.ensure_future(websocket.close(1008, "Vom Admin entfernt"))
    manager.connect(player)
    try:
        async for text in websocket:
            try:
                message = json.loads(text)
            except json.JSONDecodeError:
                send({"type": "error", "message": "Kein gültiges JSON"})
                continue
            if isinstance(message, dict) and message.get("type") in PartyManager.ACCOUNT_MESSAGES:
                # Konten liegen in der Datenbank: im eigenen Thread, der Kampf-Takt läuft weiter
                reply = await asyncio.to_thread(manager.account_request, player, message)
                player.send(reply)
                continue
            manager.handle(player, message)
    except websockets.ConnectionClosed:
        pass
    finally:
        manager.drop(player)


async def ticker(manager: PartyManager, busy=None) -> None:
    """Der Herzschlag des Servers: 60-mal pro Sekunde alle Partys weiterrechnen.
    Misst nebenbei, ob er pünktlich ist, und meldet dem Champion-Training (busy), wie viele
    Kämpfe gerade laufen – solange gekämpft wird, pausiert das Training."""
    interval = 1.0 / config.TICKS_PER_SECOND
    next_time = time.monotonic()
    ticks = 0
    while True:
        started = time.monotonic()
        manager.tick_all()
        manager.timing.record(started - next_time, time.monotonic() - started)
        ticks += 1
        if busy is not None and ticks % 15 == 0:
            busy.value = manager.running_matches()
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
        /admin              Admin-Bereich (Passwort nötig, siehe server/admin.py)
        /api/admin/...      dessen Daten und Aktionen
    """
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None
    path, _, query = request.path.partition("?")
    if path.startswith("/api/admin/"):
        return _admin_response(connection, request, manager, path, query)   # Coroutine: wird abgewartet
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
    elif path in ("/admin", "/admin/"):
        body, content_type = admin_page.render_page(), "text/html"
    else:
        return connection.respond(http.HTTPStatus.NOT_FOUND, "Diese Seite gibt es nicht.\n")
    response = connection.respond(http.HTTPStatus.OK, body)
    del response.headers["Content-Type"]
    response.headers["Content-Type"] = f"{content_type}; charset=utf-8"
    response.headers["Cache-Control"] = "no-store"
    return response


async def _admin_response(connection, request, manager: PartyManager, path: str, query: str):
    status, data = await admin.handle(path, query, request.headers, manager)
    response = connection.respond(http.HTTPStatus(status), json.dumps(data, ensure_ascii=False))
    del response.headers["Content-Type"]
    response.headers["Content-Type"] = "application/json; charset=utf-8"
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
                training: bool = False, busy=None) -> None:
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
        tick_task = asyncio.create_task(ticker(manager, busy))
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
    """Liest Adresse und Port. fps.ms gibt den Port in SERVER_PORT vor; ohne die Variable gilt
    der Standard-Port aus config.py."""
    parser = argparse.ArgumentParser(description="Mehrspieler-Server für KI im Ring")
    parser.add_argument("--host", default=config.MULTIPLAYER_BIND,
                        help="Adresse, auf der der Server lauscht (0.0.0.0 = alle)")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("SERVER_PORT") or config.MULTIPLAYER_PORT))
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
    print("  Über das Internet: bei fps.ms hosten (Adresse z. B. mein-server.hostedbyfps.com)")
    print("  oder Port im Router freigeben")
    print(f"  Webseite mit Live-Statistik: http://127.0.0.1:{args.port}/")
    print("  Beenden mit Strg+C")
    busy = None
    if not args.ohne_training:
        import multiprocessing
        busy = multiprocessing.Value("i", 0)        # laufende Kämpfe -> Training pausiert
        live_training.start_worker(busy)           # eigener Prozess: Champion lernt aus echten Kämpfen
        live_training.start_info_refresher()       # Datenbank nur im Hintergrund lesen
        print(f"  Champion-Training: an ({live_training.storage_text()}, pausiert während Kämpfen)")
    try:
        asyncio.run(serve(args.host, args.port, training=not args.ohne_training, busy=busy))
    except KeyboardInterrupt:
        log("Server beendet.")
    except OSError as error:
        log(f"Server konnte nicht starten (läuft er schon?): {error}")


if __name__ == "__main__":
    main()
