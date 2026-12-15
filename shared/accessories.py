"""Accessoires für den Spind – Spiel und Server benutzen diese Liste gemeinsam.

Kronen verdient man online: +1 für jeden gewonnenen Kampf (Duell oder Turnierkampf). Damit kauft
man im Spind Accessoires, die der eigene Boxer im Kampf trägt (online sieht sie auch der Gegner).
Die KRONE selbst kann man nicht kaufen: Sie trägt, wer zuletzt ein Turnier gewonnen hat – bis er
ein Turnier verliert.

Jedes Accessoire hat einen Platz (Kopf, Augen, Bauch). Pro Platz trägt man höchstens eines;
die Krone sitzt auf dem Kopf und verdrängt dort eine Mütze.
"""

from __future__ import annotations

# Schlüssel -> (Anzeigename, Preis in Kronen, Platz)
ITEMS = {
    "stirnband": ("STIRNBAND", 3, "kopf"),
    "brille": ("SONNENBRILLE", 5, "augen"),
    "cap": ("CAP", 8, "kopf"),
    "zylinder": ("ZYLINDER", 15, "kopf"),
    "guertel": ("MEISTERGÜRTEL", 25, "bauch"),
}
CROWN = "krone"            # nicht kaufbar: Turniersieger (oder wer den Kronenträger besiegt)
SLOTS = ("kopf", "augen", "bauch")


def label(key: str) -> str:
    return "KRONE" if key == CROWN else ITEMS[key][0] if key in ITEMS else key.upper()


def price(key: str) -> int:
    return ITEMS[key][1]


def slot(key: str) -> str:
    return "kopf" if key == CROWN else ITEMS[key][2]


def clean_outfit(items, owned=None, crown: bool = False) -> list[str]:
    """Was der Boxer wirklich trägt: nur bekannte (und ggf. gekaufte) Teile, pro Platz eines.
    Mit Krone sitzt sie auf dem Kopf (eine Mütze fällt dann weg)."""
    worn: dict[str, str] = {}
    if crown:
        worn["kopf"] = CROWN
    for key in items or ():
        if key in ITEMS and (owned is None or key in owned) and slot(key) not in worn:
            worn[slot(key)] = key
    return [worn[s] for s in SLOTS if s in worn]


def outfit_text(outfit) -> str:
    """Für den Sprite-Namen: ["krone", "brille"] -> "krone+brille"."""
    return "+".join(sorted(outfit))
