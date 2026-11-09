"""Platzhalter-Grafik für Meilenstein 1: Kämpfer als farbige Rechtecke.

Wird in Meilenstein 2 durch Pixel-Sprites ersetzt. Die Funktionen bekommen nur
den Zustand der Engine und zeichnen ihn, sie verändern NICHTS am Spiel.
"""

from __future__ import annotations

import pygame

from shared import config
from shared.actions import Action, attack_spec
from shared.engine import Engine
from shared.fighter import Fighter, Phase

FLOOR_Y = 140  # y-Koordinate des Ringbodens (interne Auflösung)

COLORS = {
    "background": (20, 18, 40),
    "crowd": (45, 40, 70),
    "floor": (170, 140, 100),
    "apron": (110, 60, 50),
    "rope": (220, 60, 60),
    "post": (200, 200, 210),
    "player": (60, 120, 230),
    "ai": (220, 70, 60),
    "hitstun": (255, 255, 255),
    "block": (120, 220, 120),
    "glove": (240, 230, 220),
    Action.JAB: (250, 220, 80),
    Action.HOOK: (250, 150, 50),
    Action.UPPERCUT: (230, 80, 230),
}

BODY_WIDTH = 20
BODY_HEIGHT = 50
DUCK_HEIGHT = 32


def draw_ring(surface: pygame.Surface) -> None:
    """Hintergrund, Publikum (Kreise), Ringboden, Pfosten und drei Seile."""
    surface.fill(COLORS["background"])
    for i in range(0, config.INTERNAL_WIDTH, 12):  # angedeutete Köpfe im Publikum
        pygame.draw.circle(surface, COLORS["crowd"], (i + 6, 60 + (i * 7) % 9), 5)
    pygame.draw.rect(surface, COLORS["floor"], (0, FLOOR_Y, config.INTERNAL_WIDTH, 12))
    pygame.draw.rect(surface, COLORS["apron"], (0, FLOOR_Y + 12, config.INTERNAL_WIDTH, 28))
    left_post, right_post = config.RING_LEFT - 14, config.RING_RIGHT + 10
    for x in (left_post, right_post):
        pygame.draw.rect(surface, COLORS["post"], (x, 80, 4, FLOOR_Y - 80))
    for y in (88, 102, 116):
        pygame.draw.line(surface, COLORS["rope"], (left_post, y), (right_post + 3, y))


def draw_fighter(surface: pygame.Surface, fighter: Fighter, color_key: str) -> None:
    """Zeichnet einen Kämpfer als Rechteck; Farbe und Form zeigen seinen Zustand."""
    phase = fighter.phase
    x = int(fighter.x)

    if phase is Phase.KO:  # liegt flach auf dem Boden
        pygame.draw.rect(surface, COLORS[color_key], (x - BODY_HEIGHT // 2, FLOOR_Y - 8, BODY_HEIGHT, 8))
        return

    height = DUCK_HEIGHT if phase is Phase.DUCK else BODY_HEIGHT
    body = pygame.Rect(x - BODY_WIDTH // 2, FLOOR_Y - height, BODY_WIDTH, height)
    color = COLORS["hitstun"] if phase is Phase.HITSTUN else COLORS[color_key]
    pygame.draw.rect(surface, color, body)
    pygame.draw.rect(surface, (0, 0, 0), body, 1)

    front_x = body.right if fighter.facing > 0 else body.left
    if phase is Phase.BLOCK:  # Deckung: grüner Balken vor dem Körper
        guard = pygame.Rect(0, body.top + 2, 4, 22)
        guard.centerx = front_x + fighter.facing * 3
        pygame.draw.rect(surface, COLORS["block"], guard)
    _draw_fist(surface, fighter, body, front_x)


def _draw_fist(surface: pygame.Surface, fighter: Fighter, body: pygame.Rect, front_x: int) -> None:
    """Die Faust zeigt die Schlagphase: angezogen, ausgestreckt (aktiv) oder halb zurück."""
    attack = fighter.current_attack
    if attack is None:
        fist_x, fist_y, color = front_x + fighter.facing * 2, body.top + 12, COLORS["glove"]
    else:
        reach = attack_spec(attack).reach - BODY_WIDTH // 2
        extension = {Phase.STARTUP: 0.1, Phase.ACTIVE: 1.0, Phase.RECOVERY: 0.5}[fighter.phase]
        fist_x = front_x + fighter.facing * int(reach * extension)
        fist_y = body.top + (4 if attack is Action.UPPERCUT and fighter.phase is Phase.ACTIVE else 12)
        color = COLORS[attack]
    pygame.draw.rect(surface, color, (fist_x - 3, fist_y - 3, 7, 7))


def draw_world(surface: pygame.Surface, engine: Engine) -> None:
    """Zeichnet Ring und beide Kämpfer auf die kleine interne Fläche."""
    draw_ring(surface)
    draw_fighter(surface, engine.fighters[0], "player")
    draw_fighter(surface, engine.fighters[1], "ai")
