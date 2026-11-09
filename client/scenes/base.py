"""Grundklasse für Bildschirme ("Szenen") wie Titel, Kampf, Ergebnis.

Auch der Wechsel zwischen Szenen ist ein Automat: Jede Szene kann über
`next_scene` sagen, welche Szene als Nächstes kommt.
"""

from __future__ import annotations

import pygame


class Scene:
    def __init__(self):
        self.next_scene: Scene | None = None  # Gesetzt -> Hauptschleife wechselt die Szene
        self.quit_requested = False

    def handle_event(self, event: pygame.event.Event) -> None:
        """Tastatur- und Fensterereignisse verarbeiten."""

    def update(self) -> None:
        """Genau ein Logik-Tick (1/60 Sekunde)."""

    def draw_world(self, world: pygame.Surface) -> None:
        """Zeichnet auf die kleine 320x180-Fläche (wird danach hochskaliert)."""

    def draw_overlay(self, screen: pygame.Surface) -> None:
        """Zeichnet scharfe Texte direkt auf das große Fenster."""
