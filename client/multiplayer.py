"""Verbindung vom Spiel zum Mehrspieler-Server.

Die Verbindung läuft in einem Hintergrund-Thread, damit das Spiel nie auf das Netzwerk
warten muss. Das Spiel legt Nachrichten mit send() ab und holt eingetroffene mit poll().
Anders als bei der KI (Frage -> Antwort) schickt der Mehrspieler-Server von sich aus
ständig Spielzustände – deshalb liest und schreibt der Thread gleichzeitig (asyncio).
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading

from shared import config, netplay


class MultiplayerClient:
    CONNECTING, CONNECTED, FAILED, CLOSED = "CONNECTING", "CONNECTED", "FAILED", "CLOSED"

    def __init__(self, address: str | None = None):
        self.address = address or config.MULTIPLAYER_SERVER
        self.state = self.CONNECTING
        self.error = ""
        self.incoming: queue.Queue = queue.Queue()
        self._pending: list[dict] = []          # Nachrichten, die vor dem Verbinden anfielen
        self._loop: asyncio.AbstractEventLoop | None = None
        self._outgoing: asyncio.Queue | None = None
        self._lock = threading.Lock()
        self.thread = threading.Thread(target=self._run, name="Mehrspieler-Verbindung", daemon=True)
        self.thread.start()

    # ------------------------------------------------------------ Spiel-Seite
    def send(self, message: dict) -> None:
        with self._lock:
            if self._loop is None:
                self._pending.append(message)
                return
        self._loop.call_soon_threadsafe(self._outgoing.put_nowait, message)

    def poll(self) -> list[dict]:
        """Alle seit dem letzten Aufruf eingetroffenen Nachrichten."""
        messages = []
        try:
            while True:
                messages.append(self.incoming.get_nowait())
        except queue.Empty:
            pass
        return messages

    def close(self) -> None:
        if self.state in (self.CONNECTING, self.CONNECTED):
            self.send(None)   # None = "bitte beenden"

    # ----------------------------------------------------------- Thread-Seite
    def _run(self) -> None:
        try:
            asyncio.run(self._main())
            self.state = self.CLOSED
        except Exception as error:   # Server aus, falsche Adresse, Verbindung abgerissen ...
            self.error = _describe(error)
            self.state = self.FAILED

    async def _main(self) -> None:
        import websockets
        url = netplay.server_url(self.address, config.MULTIPLAYER_PORT)
        async with websockets.connect(url, compression=None,
                                      open_timeout=config.MULTIPLAYER_CONNECT_TIMEOUT,
                                      close_timeout=0.3) as websocket:
            outgoing: asyncio.Queue = asyncio.Queue()
            with self._lock:
                self._outgoing = outgoing
                self._loop = asyncio.get_running_loop()
                for message in self._pending:
                    outgoing.put_nowait(message)
                self._pending.clear()
            self.state = self.CONNECTED

            async def reader() -> None:
                async for text in websocket:
                    self.incoming.put(json.loads(text))

            async def writer() -> None:
                while True:
                    message = await outgoing.get()
                    if message is None:
                        return
                    await websocket.send(json.dumps(message, separators=(",", ":")))

            tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                task.result()   # Fehler aus reader/writer weiterreichen


class ServerCheck:
    """Prüft im Hintergrund, ob unter einer Adresse ein passender Mehrspieler-Server läuft.

    Ablauf: verbinden, "hello" schicken, auf "welcome" warten. update() muss regelmäßig
    aufgerufen werden; danach stehen done, ok und message bereit.
    """

    def __init__(self, address: str, client: MultiplayerClient | None = None):
        self.address = address
        self.client = client or MultiplayerClient(address)
        self.client.send({"type": "hello"})
        self.done = False
        self.ok = False
        self.message = ""
        self.parties = 0

    def update(self) -> None:
        if self.done:
            return
        for message in self.client.poll():
            kind = message.get("type")
            if kind == "welcome" and message.get("game") == netplay.GAME_ID:
                version = message.get("version", 0)
                if version > netplay.PROTOCOL_VERSION:
                    self._finish(False, "Server und Spiel haben verschiedene Versionen")
                elif version < netplay.PROTOCOL_VERSION:
                    self._finish(True, "Server gefunden (ältere Version)")
                else:
                    self.parties = int(message.get("parties", 0))
                    self._finish(True, "Server gefunden")
            elif kind == "error" and message.get("message") == "Unbekannte Nachricht":
                # Ein Server von vor dieser Prüfung: Er kennt "hello" noch nicht, ist aber einer.
                self._finish(True, "Server gefunden (ältere Version)")
            else:
                self._finish(False, "Das ist kein KI-im-Ring-Server")
            return
        if self.client.state == MultiplayerClient.FAILED:
            self._finish(False, self.client.error or "Server nicht erreichbar")
        elif self.client.state == MultiplayerClient.CLOSED:
            self._finish(False, "Das ist kein KI-im-Ring-Server")

    def _finish(self, ok: bool, message: str) -> None:
        self.done, self.ok, self.message = True, ok, message
        self.client.close()

    def cancel(self) -> None:
        self._finish(False, "Prüfung abgebrochen")


def _describe(error: Exception) -> str:
    """Macht aus einem Netzwerkfehler einen kurzen deutschen Hinweis."""
    from websockets.exceptions import InvalidHandshake
    if isinstance(error, InvalidHandshake):
        return "Dort läuft kein Mehrspieler-Server"
    if isinstance(error, ValueError):
        return f"Adresse ungültig: {error}"
    if isinstance(error, (TimeoutError, asyncio.TimeoutError)):
        return "Server antwortet nicht"
    if isinstance(error, OSError):
        return "Server nicht erreichbar"
    return "Verbindung verloren"
