"""Der Mehrspieler-Server: zwei Menschen boxen über das Netzwerk gegeneinander.

Starten:  start_multiplayer_server.bat   (oder: python -m server.multiplayer_server)

Der Server kann auf einem ANDEREN Rechner laufen als die Spiele (im selben WLAN oder im
Internet). Die Spieler tragen seine Adresse im Spiel unter MEHRSPIELER -> SERVER ein.

Bei einem Hoster wie Render:  Build Command  pip install -r requirements-server.txt
                              Start Command  python -m server.multiplayer_server
(der Port kommt dort automatisch aus der Umgebungsvariable PORT).

Ablauf:
  1. Spieler A wählt "Party erstellen" -> der Server erfindet einen 4-stelligen Code.
  2. Spieler B wählt "Party beitreten" und tippt den Code ein.
  3. Der Server startet eine Engine für diese Party und rechnet den Kampf
     (60 Ticks pro Sekunde). Beide Spiele schicken nur Tastendrücke und bekommen
     jeden Tick den Spielzustand zurück (siehe shared/netplay.py).

PartyManager und Party enthalten die ganze Logik und sind ohne Netzwerk testbar.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import http
import json
import logging
import os
import random
import socket
import sys
import time

import websockets

from shared import config, netplay
from shared.actions import Action
from shared.engine import Engine
from shared.player_input import PlayerInput


def log(text: str) -> None:
    stamp = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {text}", flush=True)


class Player:
    """Ein verbundenes Spiel. 'send' legt eine Nachricht für diesen Spieler bereit."""

    def __init__(self, send):
        self.send = send
        self.party: Party | None = None
        self.role = 0


class Party:
    """Zwei Spieler, ein Code, eine Engine."""

    def __init__(self, code: str, host: Player):
        self.code = code
        self.players: list[Player | None] = [host, None]
        self.engine: Engine | None = None
        self.inputs = [PlayerInput(), PlayerInput()]
        self.rematch = [False, False]
        self.created = time.monotonic()
        self.final_sent = False

    @property
    def full(self) -> bool:
        return all(self.players)

    def broadcast(self, message: dict) -> None:
        for player in self.players:
            if player is not None:
                player.send(message)

    def start(self) -> None:
        """Neuer Kampf: frische Engine, alle Tasten "losgelassen"."""
        self.engine = Engine()
        self.inputs = [PlayerInput(), PlayerInput()]
        self.rematch = [False, False]
        self.final_sent = False
        for player in self.players:
            player.send({"type": "start", "role": player.role})

    def tick(self) -> None:
        """Rechnet einen Tick und schickt den Zustand an beide Spieler."""
        engine = self.engine
        if engine is None or self.final_sent:
            return
        actions = [self.inputs[i].next_action(engine.fighters[i].can_act) for i in (0, 1)]
        events = engine.step(*actions)
        self.broadcast(netplay.snapshot(engine, events))
        if engine.is_over:
            self.final_sent = True   # letzter Zustand (mit Statistik) ist raus


class PartyManager:
    """Verwaltet alle Partys und verarbeitet die Nachrichten der Spieler."""

    def __init__(self, seed: int | None = None):
        self.parties: dict[str, Party] = {}
        self.rng = random.Random(seed)

    # ------------------------------------------------------------ Nachrichten
    def handle(self, player: Player, message: dict) -> None:
        kind = message.get("type") if isinstance(message, dict) else None
        handler = {
            "hello": self._hello, "create": self._create, "join": self._join,
            "press": self._press,
            "release": self._release, "release_all": self._release_all,
            "rematch": self._rematch, "leave": self._leave,
        }.get(kind)
        if handler is None:
            player.send({"type": "error", "message": "Unbekannte Nachricht"})
        else:
            handler(player, message)

    def _hello(self, player: Player, message: dict) -> None:
        """Das Spiel prüft, ob hier wirklich ein passender Server läuft."""
        player.send({"type": "welcome", "game": netplay.GAME_ID,
                     "version": netplay.PROTOCOL_VERSION, "parties": len(self.parties)})

    def _new_code(self) -> str:
        while True:
            code = "".join(self.rng.choice("0123456789") for _ in range(netplay.CODE_LENGTH))
            if code not in self.parties:
                return code

    def _create(self, player: Player, message: dict) -> None:
        if player.party is not None:
            self._leave(player, message)
        if len(self.parties) >= config.MULTIPLAYER_MAX_PARTIES:
            player.send({"type": "error", "message": "Server ist voll"})
            return
        party = Party(self._new_code(), player)
        self.parties[party.code] = party
        player.party, player.role = party, 0
        player.send({"type": "party", "code": party.code, "role": 0})
        log(f"Party {party.code} erstellt ({len(self.parties)} aktiv)")

    def _join(self, player: Player, message: dict) -> None:
        code = str(message.get("code", ""))
        party = self.parties.get(code)
        if party is None:
            player.send({"type": "error", "message": "Party nicht gefunden"})
        elif party.full:
            player.send({"type": "error", "message": "Party ist schon voll"})
        else:
            if player.party is not None:
                self._leave(player, message)
            party.players[1] = player
            player.party, player.role = party, 1
            player.send({"type": "party", "code": party.code, "role": 1})
            log(f"Party {party.code}: zweiter Spieler ist da, der Kampf beginnt")
            party.start()

    def _action(self, message: dict) -> Action | None:
        try:
            return Action(message.get("action"))
        except ValueError:
            return None

    def _press(self, player: Player, message: dict) -> None:
        action = self._action(message)
        if player.party and action and action is not Action.NONE:
            player.party.inputs[player.role].press(action)

    def _release(self, player: Player, message: dict) -> None:
        action = self._action(message)
        if player.party and action:
            player.party.inputs[player.role].release(action)

    def _release_all(self, player: Player, message: dict) -> None:
        if player.party:
            player.party.inputs[player.role].clear()

    def _rematch(self, player: Player, message: dict) -> None:
        party = player.party
        if party is None or not party.full or party.engine is None or not party.engine.is_over:
            return
        party.rematch[player.role] = True
        if all(party.rematch):
            log(f"Party {party.code}: Revanche")
            party.start()
        else:
            party.players[1 - player.role].send({"type": "rematch_request"})

    def _leave(self, player: Player, message: dict) -> None:
        self.disconnect(player)

    def disconnect(self, player: Player) -> None:
        """Ein Spieler ist weg: Der andere wird informiert, die Party aufgelöst."""
        party = player.party
        if party is None:
            return
        player.party = None
        other = party.players[1 - player.role]
        if other is not None:
            other.party = None
            other.send({"type": "opponent_left"})
        if self.parties.pop(party.code, None) is not None:
            log(f"Party {party.code} aufgelöst ({len(self.parties)} aktiv)")

    # ------------------------------------------------------------------ Takt
    def tick_all(self) -> None:
        now = time.monotonic()
        for party in list(self.parties.values()):
            if party.full:
                party.tick()
            elif now - party.created > config.MULTIPLAYER_WAIT_SECONDS:
                party.players[0].send({"type": "error", "message": "Niemand ist beigetreten"})
                self.disconnect(party.players[0])


# ---------------------------------------------------------------------------
# Netzwerk
# ---------------------------------------------------------------------------
async def handle_connection(websocket, manager: PartyManager) -> None:
    outbox: asyncio.Queue = asyncio.Queue()

    def send(message: dict) -> None:
        # Hängt ein Spiel hinterher, werden veraltete Zustände weggelassen.
        if message.get("type") == "state" and outbox.qsize() > 60:
            return
        outbox.put_nowait(message)

    async def writer() -> None:
        while True:
            await websocket.send(json.dumps(await outbox.get(), separators=(",", ":")))

    player = Player(send)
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
        manager.disconnect(player)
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


async def serve(host: str = config.MULTIPLAYER_BIND, port: int = config.MULTIPLAYER_PORT,
                ready: asyncio.Event | None = None, stop: asyncio.Event | None = None) -> None:
    manager = PartyManager()
    serve.manager = manager

    async def handler(websocket):
        await handle_connection(websocket, manager)

    def answer_plain_http(connection, request):
        """Normale Web-Anfragen (Browser, Erreichbarkeits-Prüfung des Hosters) bekommen ein
        freundliches "OK". Nur echte WebSocket-Anfragen werden zum Spiel durchgelassen."""
        if request.headers.get("Upgrade", "").lower() != "websocket":
            text = f"{config.GAME_TITLE} - Mehrspieler-Server läuft ({len(manager.parties)} Partys)\n"
            return connection.respond(http.HTTPStatus.OK, text)
        return None

    # Hoster prüfen den Port oft mit Anfragen, die keine WebSockets sind – das soll das
    # Protokoll nicht mit Fehlermeldungen füllen.
    logging.getLogger("websockets.server").setLevel(logging.CRITICAL)
    async with websockets.serve(handler, host, port, compression=None, max_size=2048,
                                process_request=answer_plain_http) as server:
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
    """Liest Adresse und Port. Hoster wie Render geben den Port in der Umgebungsvariable
    PORT vor; ohne sie gilt der Standard-Port aus config.py."""
    parser = argparse.ArgumentParser(description="Mehrspieler-Server für KI im Ring")
    parser.add_argument("--host", default=config.MULTIPLAYER_BIND,
                        help="Adresse, auf der der Server lauscht (0.0.0.0 = alle)")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("PORT", config.MULTIPLAYER_PORT)))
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
    print("  starten – dort lautet die Adresse dann z. B. mein-server.onrender.com")
    print("  Beenden mit Strg+C")
    try:
        asyncio.run(serve(args.host, args.port))
    except KeyboardInterrupt:
        log("Server beendet.")
    except OSError as error:
        log(f"Server konnte nicht starten (läuft er schon?): {error}")


if __name__ == "__main__":
    main()
