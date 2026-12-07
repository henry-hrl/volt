"""Power-ups im Mehrspieler: Regeln, die Server und Spiel gemeinsam kennen.

Ist die Option an, hält der Server den Kampf ab und zu an. Beide Boxer bekommen DIESELBE kleine
Aufgabe (ein Minispiel-Duell) – wer sie zuerst löst, bekommt das Power-up, das vorher angesagt
wurde. Danach geht der Kampf genau dort weiter, wo er angehalten wurde (die Uhr steht so lange).

Minispiele:
    MATHE      eine Rechenaufgabe, das Ergebnis eintippen
    TIPPEN     ein Wort / einen kurzen Satz so schnell wie möglich abtippen (wie Typeracer)
    TICTACTOE  die beiden Boxer spielen gegeneinander Tic-Tac-Toe (bei Unentschieden: niemand)

Power-ups:
    KRAFT     für einige Sekunden mehr Schaden
    SCHILD    ein Schild fängt Schaden ab (bis es aufgebraucht oder abgelaufen ist)
    HEILUNG   sofort Lebenspunkte zurück
    AUSDAUER  sofort volle Ausdauer
"""

from __future__ import annotations

import random

from shared import config

# Schlüssel -> (Anzeigename, kurze Erklärung)
POWERUPS = {
    "kraft": ("KRAFT", f"{config.POWERUP_POWER_SECONDS} SEKUNDEN MEHR SCHADEN"),
    "schild": ("SCHILD", f"FÄNGT BIS ZU {config.POWERUP_SHIELD_HP:.0f} SCHADEN AB"),
    "heilung": ("HEILUNG", f"+{config.POWERUP_HEAL_HP:.0f} LEBEN"),
    "ausdauer": ("AUSDAUER", "SOFORT VOLLE AUSDAUER"),
}
GAMES = {"mathe": "MATHE", "tippen": "TIPPEN", "tictactoe": "TIC-TAC-TOE"}
SECONDS = {"mathe": 12, "tippen": 15, "tictactoe": 40}   # Zeit für die Aufgabe
TURN_SECONDS = 6            # Tic-Tac-Toe: so lange hat man pro Zug (sonst setzt der Server zufällig)
WRONG_LOCK_SECONDS = 1.0    # nach einer falschen Antwort kurz gesperrt (kein Durchprobieren)
MARKS = ("X", "O")          # Tic-Tac-Toe: links = X, rechts = O
EMPTY = "."

PHRASES = (
    "KNOCKOUT", "LINKER HAKEN", "RECHTER HAKEN", "UPPERCUT", "DECKUNG HOCH", "KONTER", "PUNKTSIEG",
    "BOXHANDSCHUH", "SCHWERGEWICHT", "RINGRICHTER", "VOLT IST SCHNELL", "GONG ZUR NAECHSTEN RUNDE",
    "AUSWEICHEN", "DOPPELTER JAB", "MEISTERGUERTEL", "KRONE DES TURNIERS", "SEILE IM RUECKEN",
)
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


def label(key: str) -> str:
    return POWERUPS[key][0] if key in POWERUPS else key.upper()


def explain(key: str) -> str:
    return POWERUPS[key][1] if key in POWERUPS else ""


# ------------------------------------------------------------------ Aufgaben
def math_task(rng: random.Random) -> tuple[str, str]:
    """Eine Kopfrechenaufgabe: (Frage, Antwort)."""
    kind = rng.choice("+-x")
    if kind == "+":
        a, b = rng.randint(12, 89), rng.randint(12, 89)
        return f"{a} + {b}", str(a + b)
    if kind == "-":
        a = rng.randint(30, 99)
        b = rng.randint(11, a - 5)
        return f"{a} - {b}", str(a - b)
    a, b = rng.randint(3, 12), rng.randint(3, 12)
    return f"{a} x {b}", str(a * b)


def same_text(typed: str, wanted: str) -> bool:
    """Tipp-Aufgabe: Groß-/Kleinschreibung und Leerzeichen am Rand zählen nicht."""
    return " ".join(str(typed).upper().split()) == " ".join(wanted.upper().split())


def ttt_winner(board: str) -> str | None:
    """"X" oder "O" (drei in einer Reihe), "draw" (voll), sonst None."""
    for a, b, c in LINES:
        if board[a] != EMPTY and board[a] == board[b] == board[c]:
            return board[a]
    return "draw" if EMPTY not in board else None


def ttt_line(board: str) -> tuple[int, int, int] | None:
    """Die Gewinner-Reihe (zum Hervorheben), sonst None."""
    for line in LINES:
        a, b, c = line
        if board[a] != EMPTY and board[a] == board[b] == board[c]:
            return line
    return None
