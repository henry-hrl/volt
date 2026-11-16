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
        host, port = netplay.parse_address(self.address, config.MULTIPLAYER_PORT)
        async with websockets.connect(f"ws://{host}:{port}", compression=None,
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


def _describe(error: Exception) -> str:
    """Macht aus einem Netzwerkfehler einen kurzen deutschen Hinweis."""
    if isinstance(error, ValueError):
        return f"Adresse ungültig: {error}"
    if isinstance(error, (TimeoutError, asyncio.TimeoutError)):
        return "Server antwortet nicht"
    if isinstance(error, OSError):
        return "Server nicht erreichbar"
    return "Verbindung verloren"
