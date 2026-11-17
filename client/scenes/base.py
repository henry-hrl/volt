"""Grundklasse für Bildschirme ("Szenen") wie Titel, Kampf, Ergebnis.

Auch der Wechsel zwischen Szenen ist ein Automat: Jede Szene kann über
`next_scene` sagen, welche Szene als Nächstes kommt.

    Titel -> Schwierigkeit -> Kampf -> Ergebnis -> Titel
      |-> Steuerung -> Titel
      |-> KI-Statistik -> Titel
"""

from __future__ import annotations

import pygame

from client import mouse

MENU_UP = (pygame.K_UP, pygame.K_w)
MENU_DOWN = (pygame.K_DOWN, pygame.K_s)
MENU_CONFIRM = (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE, pygame.K_j)
MENU_BACK = (pygame.K_ESCAPE, pygame.K_BACKSPACE)


class Scene:
    music: str | None = None   # "menu" = Menü-Melodie, None = keine Musik
    mouse_enabled = True       # False = Maus aus und unsichtbar (z. B. im laufenden Kampf)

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
    """Einfache Menüliste: hoch/runter wählen, Enter bestätigen – oder mit der Maus anklicken."""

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

    def hover(self, index: int) -> None:
        """Maus steht über einem Eintrag: ihn auswählen."""
        if index != self.selected:
            from client import audio
            self.selected = index
            audio.play("menu_move")

    def draw(self, ui, font, center_x: int, top: int, tick: int, scale: int = 2, gap: int = 22) -> None:
        from client.render import palette as pal
        for i, (label, _) in enumerate(self.items):
            y = top + i * gap
            width = max(150, font.render(label, scale=scale).get_width() + 40)
            text_height = 7 * scale
            mouse.add((center_x - width // 2, y - (gap - text_height) // 2, width, gap),
                      hover=lambda i=i: self.hover(i))
            if i == self.selected:
                font.draw(ui, label, (center_x, y), pal.YELLOW, scale=scale, align="center")
                if (tick // 15) % 2 == 0:
                    width = font.render(label, scale=scale).get_width()
                    font.draw(ui, ">", (center_x - width // 2 - 14 * scale // 2, y), pal.YELLOW,
                              scale=scale)
            else:
                font.draw(ui, label, (center_x, y), pal.WHITE, scale=scale, align="center")


# ---------------------------------------------------------------------------
# Bausteine für die Maus: Knöpfe und Einstellungszeilen
def draw_button(ui, font, rect, label: str, keys=(pygame.K_RETURN,), action=None,
                enabled: bool = True, scale: int = 1, border: int = 1) -> pygame.Rect:
    """Ein Knopf zum Anklicken. Ein Klick löst 'keys' aus (oder ruft 'action' auf)."""
    from client.render import palette as pal
    rect = pygame.Rect(rect)
    hot = enabled and mouse.hovered(rect)
    pygame.draw.rect(ui, pal.NIGHT if hot else pal.BLACK, rect)
    pygame.draw.rect(ui, pal.YELLOW if hot else pal.SLATE if not enabled else pal.WHITE, rect, border)
    if border > 1:                      # doppelter Rahmen wie bei den Menü-Kästen
        pygame.draw.rect(ui, pal.PURPLE, rect.inflate(-2 * border - 2, -2 * border - 2), 1)
    color = pal.SLATE if not enabled else pal.YELLOW if hot else pal.WHITE
    font.draw(ui, label, (rect.centerx, rect.centery - 7 * scale // 2), color, scale=scale,
              align="center")
    if enabled:
        mouse.add(rect, keys=keys, action=action)
    return rect


def draw_back_button(ui, font, label: str = "< ZURÜCK", pos=(8, 8)) -> pygame.Rect:
    """Der EINE Zurück-Knopf oben links (umrandet); ein Klick wirkt wie ESC."""
    width = font.render(label).get_width() + 20
    return draw_button(ui, font, (pos[0], pos[1], width, 19), label, keys=(pygame.K_ESCAPE,), border=2)


def option_row_spots(row: pygame.Rect, value: pygame.Rect | None, select) -> None:
    """Zeile einer Einstellungsliste für die Maus:
    darüberfahren = Zeile wählen, Klick = Enter, Klick links/rechts auf den Wert = A/D."""
    mouse.add(row, keys=(pygame.K_RETURN,), hover=select)
    if value is not None:
        left = pygame.Rect(value.left, row.top, value.width // 2, row.height)
        right = pygame.Rect(left.right, row.top, value.right - left.right, row.height)
        mouse.add(left, keys=(pygame.K_LEFT,), hover=select)
        mouse.add(right, keys=(pygame.K_RIGHT,), hover=select)
