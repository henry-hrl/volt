"""Zwischenablage (Kopieren und Einfügen mit Strg+C / Strg+V).

Eine eigene kleine Datei, damit alle Texteingaben dieselben zwei Funktionen benutzen
und Tests die Zwischenablage leicht ersetzen können. Geht etwas schief (z. B. ist gerade
ein Bild in der Zwischenablage), passiert einfach nichts.
"""

from __future__ import annotations

import pygame


def get_text() -> str:
    """Text aus der Zwischenablage (leerer Text, wenn keiner da ist)."""
    try:
        return pygame.scrap.get_text() or ""
    except Exception:   # kein Text in der Zwischenablage, kein Fenster ...
        return ""


def set_text(text: str) -> bool:
    """Legt Text in die Zwischenablage. Gibt zurück, ob es geklappt hat."""
    try:
        pygame.scrap.put_text(text)
        return True
    except Exception:
        return False


def is_shortcut(event: pygame.event.Event, key: int) -> bool:
    """Wurde Strg (oder Cmd auf dem Mac) zusammen mit dieser Taste gedrückt?"""
    return event.key == key and bool(getattr(event, "mod", 0) & (pygame.KMOD_CTRL | pygame.KMOD_META))
