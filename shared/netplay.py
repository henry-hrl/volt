"""Mehrspieler: Nachrichten zwischen Spiel und Mehrspieler-Server.

Grundidee ("server-autoritativ"):
  * Der SERVER rechnet den Kampf mit derselben Engine wie im Einzelspieler.
  * Die Spieler schicken nur ihre Tastendrücke (press/release).
  * Der Server schickt 60-mal pro Sekunde den kompletten Spielzustand ("state") an beide.
  * Jedes Spiel überträgt diesen Zustand auf eine eigene Engine-Kopie und zeichnet sie.
So sehen beide Spieler garantiert dasselbe, und niemand kann schummeln.

Alle Nachrichten sind JSON-Objekte mit einem Feld "type":

  Spiel -> Server
    {"type": "hello"}                           "Bist du ein KI-im-Ring-Server?" (Prüfung)
    {"type": "create", "mode": "duel",          Party erstellen. mode: "duel" oder "tournament",
     "public": false, "size": 4,                public: steht sie in der Liste?, size: Turniergröße,
     "name": "HENRY"}                           name: Name des Spielers
    {"type": "join", "code": "4821",            Party oder Turnier beitreten
     "name": "MAX"}
    {"type": "list"}                            öffentliche Partys und Turniere abfragen
    {"type": "start_tournament"}                Ersteller startet das Turnier vorzeitig
    {"type": "press", "action": "JAB"}          Taste gedrückt
    {"type": "release", "action": "BLOCK"}      Taste losgelassen
    {"type": "release_all"}                     alle Tasten loslassen (z. B. Menü geöffnet)
    {"type": "rematch"}                         Revanche gewünscht
    {"type": "leave"}                           Party verlassen

  Server -> Spiel
    {"type": "welcome", "game": "ki-im-ring",       Antwort auf "hello"
     "version": 1, "parties": 3}
    {"type": "party", "code": "4821", "role": 0}    Party erstellt/beigetreten
                                                    (role 0 = links, 1 = rechts)
    {"type": "start", "role": 0,                    ein Kampf beginnt (opponent = Name des
     "opponent": "MAX", "mode": "duel"}             Gegners; im Turnier zusätzlich "round")
    {"type": "list", "rooms": [{"code": "4821",     Antwort auf "list"
      "mode": "duel", "host": "HENRY",
      "players": 1, "size": 2}]}
    {"type": "tournament", "state": "running",      Stand des Turniers (Teilnehmer, Turnierbaum,
     "players": [...], "rounds": [...], ...}        Sieger) – kommt bei jeder Änderung
    {"type": "forfeit_win"}                         Turnier: der Gegner hat aufgegeben
    {"type": "state", ...}                          Spielzustand eines Ticks (siehe snapshot)
    {"type": "rematch_request"}                     der Gegner möchte eine Revanche
    {"type": "opponent_left"}                       der Gegner ist weg
    {"type": "error", "message": "..."}
"""

from __future__ import annotations

from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind, GameEvent, MatchPhase
from shared.fighter import ACTIONABLE_STATES, STATE_INFO, FighterState, FighterStats

CODE_LENGTH = 4
GAME_ID = "ki-im-ring"       # daran erkennt das Spiel einen passenden Server
PROTOCOL_VERSION = 2         # wird erhöht, wenn sich die Nachrichten ändern
#   Version 1: Duelle mit Code.   Version 2: öffentliche Partys, Turniere, Spielernamen.
STAT_NAMES = ("punches_thrown", "punches_landed", "damage_dealt", "damage_taken", "blocks",
              "dodges", "whiffs", "counters", "punches_dodged")


# ------------------------------------------------------------------ Ereignisse
def encode_events(events: list[GameEvent]) -> list[list]:
    return [[e.kind.value, e.attacker, e.defender, e.action.value if e.action else None,
             round(e.damage, 2), e.counter] for e in events]


def decode_events(data: list) -> list[GameEvent]:
    return [GameEvent(EventKind(kind), attacker, defender, Action(action) if action else None,
                      damage, counter) for kind, attacker, defender, action, damage, counter in data]


# ------------------------------------------------------------------- Zustand
def snapshot(engine: Engine, events: list[GameEvent]) -> dict:
    """Macht aus dem Zustand der Engine eine "state"-Nachricht."""
    message = {
        "type": "state",
        "t": engine.tick_count,
        "round": engine.round,
        "left": engine.round_ticks_left,
        "phase": engine.phase.value,
        "timer": engine.phase_timer,
        "winner": engine.winner,
        "reason": engine.result_reason,
        "f": [[round(f.x, 2), round(f.hp, 2), round(f.stamina, 2), f.state.value, f.state_timer]
              for f in engine.fighters],
        "ev": encode_events(events),
    }
    if engine.is_over:  # die Statistik braucht man nur für den Ergebnisbildschirm
        message["stats"] = [[getattr(f.stats, name) for name in STAT_NAMES] for f in engine.fighters]
    return message


def may_skip(message: dict) -> bool:
    """Darf der Server diese Nachricht weglassen, wenn ein Spiel hinterherhängt?
    Nur Zwischenstände eines Kampfs – der letzte (mit "stats") muss immer ankommen."""
    return message.get("type") == "state" and "stats" not in message


def apply_snapshot(engine: Engine, message: dict) -> list[GameEvent]:
    """Überträgt eine "state"-Nachricht auf die lokale Engine-Kopie.
    Gibt die Ereignisse dieses Ticks zurück (für Effekte und Sound)."""
    engine.tick_count = message["t"]
    engine.round = message["round"]
    engine.round_ticks_left = message["left"]
    engine.phase = MatchPhase(message["phase"])
    engine.phase_timer = message["timer"]
    engine.winner = message["winner"]
    engine.result_reason = message["reason"]
    for fighter, (x, hp, stamina, state, timer) in zip(engine.fighters, message["f"]):
        fighter.x, fighter.hp, fighter.stamina = x, hp, stamina
        fighter.state = FighterState(state)
        fighter.phase, fighter.current_attack = STATE_INFO[fighter.state]
        fighter.can_act = fighter.state in ACTIONABLE_STATES
        fighter.state_timer = timer
    for fighter, values in zip(engine.fighters, message.get("stats", [])):
        fighter.stats = FighterStats(**dict(zip(STAT_NAMES, values)))
    return decode_events(message.get("ev", []))


# Hoster, die nur verschlüsselte Verbindungen anbieten (Render, fps.ms)
SECURE_HOSTS = (".onrender.com", ".hostedbyfps.com")


def server_url(text: str, default_port: int) -> str:
    """Macht aus der eingetippten Adresse die WebSocket-Adresse.

    Im eigenen Netzwerk wird unverschlüsselt verbunden (ws://rechner:8766). Server bei einem
    Hoster sind nur verschlüsselt erreichbar (wss://, Port 443). Das wird erkannt an:
    "wss://" oder "https://" am Anfang, Port 443 oder einer Hoster-Adresse wie *.onrender.com
    oder *.hostedbyfps.com.
    """
    cleaned = text.strip().lower()
    secure = cleaned.startswith(("wss://", "https://"))
    host, port = parse_address(cleaned, 0)
    if host.endswith(SECURE_HOSTS) or port == 443:
        secure = True
    if port == 0:
        port = 443 if secure else default_port
    scheme = "wss" if secure else "ws"
    return f"{scheme}://{host}:{port}"


def http_url(text: str, path: str, default_port: int) -> str:
    """Web-Adresse auf demselben Server, z. B. für die Versions-Abfrage und den Download:
    ws://rechner:8766 -> http://rechner:8766/api/version, wss://... -> https://..."""
    websocket = server_url(text, default_port)
    scheme, rest = websocket.split("://", 1)
    host, port = rest.rsplit(":", 1)
    web_scheme = "https" if scheme == "wss" else "http"
    standard = (web_scheme == "https" and port == "443") or (web_scheme == "http" and port == "80")
    address = host if standard else f"{host}:{port}"
    return f"{web_scheme}://{address}/{path.lstrip('/')}"


NAME_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ0123456789 -_"   # erlaubte Zeichen in Spielernamen


def clean_name(raw, fallback: str = "SPIELER") -> str:
    """Macht aus einem beliebigen Text einen erlaubten Spielernamen (Großbuchstaben, kurz).
    Spiel und Server benutzen dieselbe Funktion – der Server prüft trotzdem selbst nach."""
    text = str(raw or "").upper().replace("ß", "SS")
    text = "".join(ch for ch in text if ch in NAME_CHARS).strip()
    return text[:config.PLAYER_NAME_LENGTH].strip() or fallback


def parse_address(text: str, default_port: int) -> tuple[str, int]:
    """"192.168.1.20:8766" -> ("192.168.1.20", 8766). Ohne Port gilt der Standard-Port."""
    text = text.strip().lower()
    for prefix in ("ws://", "wss://", "http://", "https://"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = text.rstrip("/")
    if not text:
        raise ValueError("Adresse fehlt")
    host, _, port_text = text.partition(":")
    if not host:
        raise ValueError("Rechnername fehlt")
    port = default_port
    if port_text:
        if not port_text.isdigit() or not 0 < int(port_text) < 65536:
            raise ValueError("Port muss eine Zahl von 1 bis 65535 sein")
        port = int(port_text)
    return host, port
