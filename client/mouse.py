"""Maussteuerung für alle Menüs.

Idee: Alles, was man anklicken kann, meldet sich beim Zeichnen als "Klickfläche" an
(ein Rechteck auf der 640x360-UI-Ebene). Ein Klick löst dann einfach die Taste aus, die man
sonst drücken würde – meistens Enter. Dadurch funktionieren alle Bildschirme mit der Maus,
ohne dass jede Szene eigenen Maus-Code braucht; die Tastatur-Logik bleibt die einzige.

    Maus über einen Eintrag bewegen  -> Eintrag wird ausgewählt (wie mit W/S)
    Linksklick                        -> auswählen und bestätigen
    Rechtsklick                       -> zurück (wie ESC)
    Mausrad                           -> hoch / runter

Im laufenden Kampf ist die Maus aus (und unsichtbar); im Pausenmenü geht sie wieder.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pygame

UI_SIZE = (640, 360)                 # Größe der UI-Ebene (in diesen Koordinaten wird geklickt)
MOUSE_EVENTS = (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL)
MAX_SPOTS = 400                      # Schutz, falls ohne begin_frame gezeichnet wird (Tests)


@dataclass
class Spot:
    """Eine anklickbare Fläche."""

    rect: pygame.Rect
    keys: tuple = (pygame.K_RETURN,)          # Tasten, die ein Klick auslöst; (Taste, Strg/Alt...)
    hover: Callable[[], None] | None = None   # beim Darüberfahren (z. B. Eintrag auswählen)
    action: Callable[[], None] | None = None  # statt Tasten: direkt etwas tun
    owner: object = None                      # die Szene, die die Fläche gezeichnet hat


_spots: list[Spot] = []
_owner: object = None
_hand = False


def begin_frame(owner) -> None:
    """Vor dem Zeichnen: alte Flächen vergessen. 'owner' ist die Szene, die jetzt zeichnet."""
    global _owner
    _spots.clear()
    _owner = owner


def add(rect, keys=(pygame.K_RETURN,), hover=None, action=None) -> pygame.Rect:
    """Meldet eine Klickfläche an (in UI-Koordinaten). Später angemeldete liegen obenauf."""
    if len(_spots) >= MAX_SPOTS:
        del _spots[:MAX_SPOTS // 2]
    rect = pygame.Rect(rect)
    _spots.append(Spot(rect, tuple(keys), hover, action, _owner))
    return rect


def spots() -> list[Spot]:
    return list(_spots)


def spot_at(pos, owner=None) -> Spot | None:
    """Die oberste Fläche unter dieser Stelle (nur Flächen der aktuellen Szene)."""
    for spot in reversed(_spots):
        if (owner is None or spot.owner is owner) and spot.rect.collidepoint(pos):
            return spot
    return None


def to_ui(pos, window_size) -> tuple[int, int]:
    """Fensterkoordinaten (z. B. 1280x720) -> Koordinaten der UI-Ebene (640x360)."""
    width, height = window_size
    return pos[0] * UI_SIZE[0] // max(1, width), pos[1] * UI_SIZE[1] // max(1, height)


def ui_position() -> tuple[int, int] | None:
    """Wo die Maus gerade auf der UI-Ebene steht (None ohne Fenster)."""
    surface = pygame.display.get_surface()
    if surface is None or not pygame.mouse.get_focused():
        return None
    return to_ui(pygame.mouse.get_pos(), surface.get_size())


def hovered(rect) -> bool:
    """Steht die Maus gerade über diesem Rechteck? (für hervorgehobene Knöpfe)"""
    position = ui_position()
    return position is not None and pygame.Rect(rect).collidepoint(position)


def key_event(key: int, mod: int = 0) -> pygame.event.Event:
    """Ein "künstlicher" Tastendruck, wie ihn die Szenen von der Tastatur kennen."""
    return pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, unicode="", scancode=0)


def translate(event: pygame.event.Event, owner, window_size) -> list[pygame.event.Event]:
    """Macht aus einem Maus-Ereignis die passenden Tastendrücke für die Szene 'owner'."""
    if event.type == pygame.MOUSEMOTION:
        spot = spot_at(to_ui(event.pos, window_size), owner)
        _set_hand(spot is not None)
        if spot is not None and spot.hover is not None:
            spot.hover()
        return []
    if event.type == pygame.MOUSEBUTTONDOWN:
        if event.button == 3:                                  # Rechtsklick = zurück
            return [key_event(pygame.K_ESCAPE)]
        if event.button != 1:
            return []
        spot = spot_at(to_ui(event.pos, window_size), owner)
        if spot is None:
            return []
        if spot.hover is not None:
            spot.hover()
        if spot.action is not None:
            spot.action()
            return []
        return [key_event(*key) if isinstance(key, tuple) else key_event(key) for key in spot.keys]
    if event.type == pygame.MOUSEWHEEL and event.y:
        return [key_event(pygame.K_UP if event.y > 0 else pygame.K_DOWN)]
    return []


def _set_hand(hand: bool) -> None:
    """Zeigt über anklickbaren Flächen die Hand statt des Pfeils."""
    global _hand
    if hand == _hand:
        return
    _hand = hand
    try:
        pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND if hand else pygame.SYSTEM_CURSOR_ARROW)
    except (pygame.error, AttributeError):
        pass
