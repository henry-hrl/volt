"""Spielerfarben.

Jeder Spieler wählt eine Farbe. Sie färbt Handschuhe und Hose seines Boxers UND seinen Namen
(im Kampf, im Ergebnis, im Turnierbaum und auf der Webseite) – so sieht man sofort, wer wer ist.
Haben zwei Gegner dieselbe Farbe, bekommt der rechte automatisch eine andere (resolve).

Spiel und Server benutzen diese Datei gemeinsam (der Server kennt nur die Schlüssel).
"""

from __future__ import annotations

from shared import palette as pal

# Schlüssel -> (Anzeigename, Farbe, dunklere Farbe für Schatten)
COLORS = {
    "blau": ("BLAU", pal.BLUE, pal.DARK_BLUE),
    "rot": ("ROT", pal.RED, pal.DARK_RED),
    "gruen": ("GRÜN", pal.GREEN, pal.SLATE),
    "gelb": ("GELB", pal.YELLOW, pal.ORANGE),
    "orange": ("ORANGE", pal.ORANGE, pal.BROWN),
    "weiss": ("WEISS", pal.WHITE, pal.GREY),
}
KEYS = tuple(COLORS)
DEFAULT = "blau"
AI_DEFAULT = "gelb"         # Volt, der Roboter, hat gelbe Handschuhe


def clean(value, fallback: str = DEFAULT) -> str:
    """Nur bekannte Farben zulassen (der Server prüft damit auch, was Spiele schicken)."""
    return value if value in COLORS else fallback


def label(key: str) -> str:
    return COLORS[clean(key)][0]


def rgb(key: str) -> tuple:
    return COLORS[clean(key)][1]


def shade(key: str) -> tuple:
    return COLORS[clean(key)][2]


def step(key: str, direction: int) -> str:
    """Nächste / vorige Farbe in der Liste (zum Durchblättern mit A/D)."""
    return KEYS[(KEYS.index(clean(key)) + direction) % len(KEYS)]


def resolve(left: str, right: str) -> tuple[str, str]:
    """Farben für einen Kampf: Sind beide gleich, nimmt der rechte eine andere."""
    left, right = clean(left), clean(right)
    if left == right:
        right = next(key for key in ("rot", "blau") + KEYS if key != left)
    return left, right


def skin_name(base: str, color: str) -> str:
    """Name des eingefärbten Boxers für die Sprites, z. B. "player-rot"."""
    return f"{base}-{clean(color)}"
