"""Spielerfarben.

Jeder Spieler bekommt vom Server ZUFÄLLIG eine Farbe – man kann sie nicht selbst wählen.
In einer Party und in einem Turnier hat jeder eine andere Farbe (keine Duplikate). Die Farbe
färbt Handschuhe und Hose des Boxers UND den Namen (im Kampf, im Ergebnis, im Turnierbaum und
auf der Webseite) – so weiß jeder sofort, welcher Boxer er ist.

Spiel und Server benutzen diese Datei gemeinsam (der Server kennt nur die Schlüssel).
"""

from __future__ import annotations

import random

from shared import palette as pal

# Schlüssel -> (Anzeigename, Farbe, dunklere Farbe für Schatten). 8 Farben = 8 Turnierplätze.
COLORS = {
    "blau": ("BLAU", pal.BLUE, pal.DARK_BLUE),
    "rot": ("ROT", pal.RED, pal.DARK_RED),
    "gruen": ("GRÜN", pal.GREEN, pal.SLATE),
    "gelb": ("GELB", pal.YELLOW, pal.ORANGE),
    "orange": ("ORANGE", pal.ORANGE, pal.BROWN),
    "weiss": ("WEISS", pal.WHITE, pal.GREY),
    "grau": ("GRAU", pal.GREY, pal.SLATE),
    "braun": ("BRAUN", pal.BROWN, pal.BLACK),
}
KEYS = tuple(COLORS)
DEFAULT = "blau"
AI_DEFAULT = "gelb"         # Volt, der Roboter, hat gelbe Handschuhe


def clean(value, fallback: str = DEFAULT) -> str:
    """Nur bekannte Farben zulassen."""
    return value if value in COLORS else fallback


def label(key: str) -> str:
    return COLORS[clean(key)][0]


def rgb(key: str) -> tuple:
    return COLORS[clean(key)][1]


def shade(key: str) -> tuple:
    return COLORS[clean(key)][2]


def pick(rng: random.Random, taken=()) -> str:
    """Zufällige Farbe, die noch niemand hat (sind alle vergeben: irgendeine)."""
    free = [key for key in KEYS if key not in set(taken)]
    return rng.choice(free or list(KEYS))


def resolve(left: str, right: str) -> tuple[str, str]:
    """Farben für einen Kampf: Sind beide gleich (sollte nicht vorkommen), nimmt der rechte eine andere."""
    left, right = clean(left), clean(right)
    if left == right:
        right = next(key for key in ("rot", "blau") + KEYS if key != left)
    return left, right


def skin_name(base: str, color: str, outfit=()) -> str:
    """Name des eingefärbten Boxers für die Sprites, z. B. "player-rot" – mit Accessoires aus dem
    Spind z. B. "player-rot~brille+krone" (siehe shared/accessories.py)."""
    from shared.accessories import ITEMS, CROWN, outfit_text
    outfit = [key for key in (outfit or ()) if key in ITEMS or key == CROWN]
    return f"{base}-{clean(color)}" + (f"~{outfit_text(outfit)}" if outfit else "")
