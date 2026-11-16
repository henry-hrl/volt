"""Grundklasse für Bildschirme ("Szenen") wie Titel, Kampf, Ergebnis.

Auch der Wechsel zwischen Szenen ist ein Automat: Jede Szene kann über
`next_scene` sagen, welche Szene als Nächstes kommt.

    Titel -> Schwierigkeit -> Kampf -> Ergebnis -> Titel
      |-> Steuerung -> Titel
      |-> KI-Statistik -> Titel
"""

from __future__ import annotations

import pygame

MENU_UP = (pygame.K_UP, pygame.K_w)
MENU_DOWN = (pygame.K_DOWN, pygame.K_s)
MENU_CONFIRM = (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE, pygame.K_j)
MENU_BACK = (pygame.K_ESCAPE, pygame.K_BACKSPACE)


class Scene:
    music: str | None = None   # "menu" = Menü-Melodie, None = keine Musik

    def __init__(self, app):
        self.app = app
        self.next_scene: Scene | None = None  # Gesetzt -> Hauptschleife wechselt die Szene
        self.quit_requested = False
        self.tick = 0                          # Zählt Logik-Ticks (für Animationen)

    def handle_event(self, event: pygame.event.Event) -> None:
        """Tastatur- und Fensterereignisse verarbeiten."""

    def update(self) -> None:
        """Genau ein Logik-Tick (1/60 Sekunde)."""
        self.tick += 1

    def draw_world(self, world: pygame.Surface) -> None:
        """Zeichnet auf die kleine 320x180-Fläche (wird 4-fach hochskaliert)."""

    def draw_ui(self, ui: pygame.Surface) -> None:
        """Zeichnet Texte/HUD auf die 640x360-Ebene (wird 2-fach hochskaliert)."""

    def draw_screen(self, screen: pygame.Surface) -> None:
        """Zeichnet direkt auf das große Fenster (nach dem Hochskalieren). Standard: nichts."""

    def world_offset(self) -> tuple[int, int]:
        """Verschiebung der Spielwelt, z. B. fürs Bildschirm-Wackeln."""
        return 0, 0


class Menu:
    """Einfache Menüliste: hoch/runter wählen, Enter bestätigen."""

    def __init__(self, items: list[tuple[str, str]]):
        self.items = items     # Liste von (Anzeigetext, Schlüssel)
        self.selected = 0

    @property
    def selected_key(self) -> str:
        return self.items[self.selected][1]

    def handle_key(self, key: int) -> str | None:
        """Gibt den Schlüssel des gewählten Eintrags zurück, sobald bestätigt wird."""
        from client import audio
        if key in MENU_UP:
            self.selected = (self.selected - 1) % len(self.items)
            audio.play("menu_move")
        elif key in MENU_DOWN:
            self.selected = (self.selected + 1) % len(self.items)
            audio.play("menu_move")
        elif key in MENU_CONFIRM:
            audio.play("menu_select")
            return self.selected_key
        return None

    def draw(self, ui, font, center_x: int, top: int, tick: int, scale: int = 2, gap: int = 22) -> None:
        from client.render import palette as pal
        for i, (label, _) in enumerate(self.items):
            y = top + i * gap
            if i == self.selected:
                font.draw(ui, label, (center_x, y), pal.YELLOW, scale=scale, align="center")
                if (tick // 15) % 2 == 0:
                    width = font.render(label, scale=scale).get_width()
                    font.draw(ui, ">", (center_x - width // 2 - 14 * scale // 2, y), pal.YELLOW,
                              scale=scale)
            else:
                font.draw(ui, label, (center_x, y), pal.WHITE, scale=scale, align="center")
