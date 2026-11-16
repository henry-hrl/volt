"""Nachrichtenformate zwischen Spiel (Client) und KI-Server.

Alle Nachrichten sind JSON-Objekte mit einem Feld "type". Der Client ist für den
Kampf maßgeblich (er rechnet die Engine); der Server bekommt nur Beobachtungen und
antwortet mit einer Aktion.

Ablauf einer Verbindung:

    Client                                   Server
    ------                                   ------
    {"type": "hello", ...}          ->
                                    <-       {"type": "welcome", ...}
    {"type": "tick", ...}           ->       (jeden Logik-Tick, 60-mal pro Sekunde)
                                    <-       {"type": "action", ...}
    ...
    {"type": "end", ...}            ->       (Kampf vorbei)
                                    <-       {"type": "saved", ...}

Nachrichten im Einzelnen:

hello   : {"type": "hello", "version": 1, "difficulty": "champion", "profile": "standard"}
welcome : {"type": "welcome", "difficulty": "champion", "episodes": 2000, "learn_live": true}
tick    : {"type": "tick", "t": 512, "fighting": true, "can_act": true,
           "situation": {"distance": 41.0, "my_hp": 80.0, "my_stamina": 55.0,
                         "opp_hp": 64.0, "opp_stamina": 30.0, "opp_phase": "recovery",
                         "opp_attack": null},           (Schlag des Gegners, z. B. "HOOK")
           "stats": [12.0, 20.0, 3.0, 1.0, 2.0, 0.0], (Schaden ausgeteilt/erhalten, Blocks,
                                                        Ausweicher, Schläge ins Leere, ausgewichene Schläge)
           "opp_actions": ["JAB"]}                    (neue Aktionen des Spielers)
action  : {"type": "action", "t": 512, "action": "HOOK", "info": {...}}
           info = Gedanken der KI (Taktik, Q-Werte, Vorhersage) für die Anzeige mit F1
end     : {"type": "end", "outcome": "sieg", "reason": "KO", "stats": [...]}
           outcome aus Sicht der KI: "sieg" / "niederlage" / "unentschieden"
saved   : {"type": "saved", "episodes": 2001, "learned": true}
error   : {"type": "error", "message": "..."}
"""

from __future__ import annotations

import json

from shared.actions import Action
from shared.fighter import Phase
from shared.observation import Situation

PROTOCOL_VERSION = 1
MESSAGE_TYPES = ("hello", "welcome", "tick", "action", "end", "saved", "error")


class ProtocolError(ValueError):
    """Eine Nachricht hat nicht das erwartete Format."""


# ------------------------------------------------------------- Kodieren
def encode(message: dict) -> str:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":"))


def decode(text: str) -> dict:
    try:
        message = json.loads(text)
    except json.JSONDecodeError as error:
        raise ProtocolError(f"Kein gültiges JSON: {error}") from error
    if not isinstance(message, dict) or message.get("type") not in MESSAGE_TYPES:
        raise ProtocolError(f"Unbekannte Nachricht: {text[:80]}")
    return message


# ---------------------------------------------------------- Bausteine
def situation_to_dict(situation: Situation) -> dict:
    return {"distance": round(situation.distance, 2), "my_hp": round(situation.my_hp, 2),
            "my_stamina": round(situation.my_stamina, 2), "opp_hp": round(situation.opp_hp, 2),
            "opp_stamina": round(situation.opp_stamina, 2), "opp_phase": situation.opp_phase.value,
            "opp_attack": situation.opp_attack.value if situation.opp_attack else None}


def situation_from_dict(data: dict) -> Situation:
    try:
        attack = data.get("opp_attack")
        return Situation(float(data["distance"]), float(data["my_hp"]), float(data["my_stamina"]),
                         float(data["opp_hp"]), float(data["opp_stamina"]), Phase(data["opp_phase"]),
                         Action(attack) if attack else None)
    except (KeyError, ValueError, TypeError) as error:
        raise ProtocolError(f"Ungültige Situation: {data}") from error


# ------------------------------------------------------------ Nachrichten
def hello(difficulty: str, profile: str) -> dict:
    return {"type": "hello", "version": PROTOCOL_VERSION, "difficulty": difficulty,
            "profile": profile}


def tick_message(t: int, tick_input) -> dict:
    """Wandelt einen ai.brain.TickInput in eine Netzwerknachricht um."""
    return {"type": "tick", "t": t, "fighting": tick_input.fighting, "can_act": tick_input.can_act,
            "situation": situation_to_dict(tick_input.situation) if tick_input.situation else None,
            "stats": [round(v, 3) for v in tick_input.stats],
            "opp_actions": [a.value for a in tick_input.opponent_actions]}


def tick_input_from_message(message: dict):
    """Gegenstück zu tick_message (wird auf dem Server benutzt)."""
    from ai.brain import TickInput
    try:
        situation = message.get("situation")
        return TickInput(
            fighting=bool(message["fighting"]), can_act=bool(message["can_act"]),
            situation=situation_from_dict(situation) if situation else None,
            stats=tuple(float(v) for v in message["stats"]),
            opponent_actions=tuple(Action(a) for a in message.get("opp_actions", [])))
    except (KeyError, ValueError, TypeError) as error:
        raise ProtocolError(f"Ungültige tick-Nachricht: {error}") from error


def action_message(t: int, action: Action, info: dict) -> dict:
    return {"type": "action", "t": t, "action": action.value, "info": info}


def end_message(outcome: str, reason: str, stats: tuple[float, ...]) -> dict:
    return {"type": "end", "outcome": outcome, "reason": reason, "stats": list(stats)}


def error_message(text: str) -> dict:
    return {"type": "error", "message": text}
