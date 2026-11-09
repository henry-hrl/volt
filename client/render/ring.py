"""Hintergrund: Halle, Scheinwerfer, Publikum, Ring mit Seilen und Pfosten.

Der unbewegliche Teil wird einmal vorgezeichnet und nur noch kopiert (schnell).
Das Publikum wird jedes Bild neu gezeichnet, damit es bei harten Treffern jubeln kann.
"""

from __future__ import annotations

import math
import random

import pygame

from client.render import palette as pal
from client.render.pixel_font import PixelFont
from shared import config

FLOOR_Y = 140           # Hier stehen die Füße der Kämpfer
MAT_TOP = 128           # Hintere Kante der Ringmatte
MAT_BOTTOM = 148        # Vordere Kante der Ringmatte
BACK_POSTS = (24, 296)  # x der hinteren Ringpfosten
FRONT_POSTS = (6, 314)  # x der vorderen Ringpfosten
ROPE_HEIGHTS = (14, 24, 34)  # Abstand der Seile über der Matte (hinten)


def _dither_triangle(surface, color, apex, left, right) -> None:
    """Scheinwerferkegel als Schachbrett-Raster (so sparten alte Spiele Farben)."""
    mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.polygon(mask, (255, 255, 255, 255), [apex, left, right])
    for y in range(surface.get_height()):
        for x in range(y % 2, surface.get_width(), 2):
            if mask.get_at((x, y))[3]:
                surface.set_at((x, y), color)


class RingRenderer:
    def __init__(self, font: PixelFont):
        self.font = font
        self.hall = self._build_hall()
        self.ring_back = self._build_ring_back()
        self.foreground = self._build_foreground()
        rng = random.Random(7)  # fester Startwert: Publikum sieht immer gleich aus
        self.crowd = []
        for row, (base_y, color) in enumerate(((78, pal.SLATE), (90, pal.PURPLE), (102, pal.BLACK))):
            x = rng.randint(0, 6)
            while x < config.INTERNAL_WIDTH + 8:
                self.crowd.append((x, base_y + rng.randint(-2, 2), color, rng.randint(3, 5), row))
                x += rng.randint(9, 13)
        self.flashes: list[list] = []
        self.rng = random.Random()

    # ---------------------------------------------------------- statische Teile
    def _build_hall(self) -> pygame.Surface:
        """Dunkle Halle mit zwei Scheinwerferkegeln (hinter dem Publikum)."""
        surface = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT))
        surface.fill(pal.NIGHT)
        for apex_x, spread in ((80, 70), (240, 70)):
            _dither_triangle(surface, pal.PURPLE, (apex_x, 0), (apex_x - spread, MAT_TOP),
                             (apex_x + spread, MAT_TOP))
        return surface

    def _build_ring_back(self) -> pygame.Surface:
        """Matte, Ringschürze, hintere Pfosten und Seile (vor dem Publikum, hinter den Kämpfern)."""
        surface = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT), pygame.SRCALPHA)
        # Matte (von leicht oben gesehen) und Ringschürze
        pygame.draw.rect(surface, pal.GREY, (0, MAT_TOP, config.INTERNAL_WIDTH, MAT_BOTTOM - MAT_TOP))
        for y in range(MAT_TOP + 1, MAT_BOTTOM, 2):
            for x in range((y // 2) % 4, config.INTERNAL_WIDTH, 4):
                surface.set_at((x, y), pal.SLATE)
        pygame.draw.line(surface, pal.WHITE, (0, MAT_BOTTOM), (config.INTERNAL_WIDTH, MAT_BOTTOM))
        pygame.draw.rect(surface, pal.DARK_BLUE, (0, MAT_BOTTOM + 1, config.INTERNAL_WIDTH, 40))
        pygame.draw.line(surface, pal.BLUE, (0, MAT_BOTTOM + 3), (config.INTERNAL_WIDTH, MAT_BOTTOM + 3))
        # Hintere Pfosten mit Eckpolstern (blaue Ecke = Spieler, rote Ecke = KI)
        for x, pad in zip(BACK_POSTS, (pal.BLUE, pal.RED)):
            top = MAT_TOP - ROPE_HEIGHTS[-1] - 6
            pygame.draw.rect(surface, pal.BLACK, (x - 2, top - 1, 5, MAT_TOP - top + 2))
            pygame.draw.rect(surface, pal.GREY, (x - 1, top, 3, MAT_TOP - top))
            pygame.draw.rect(surface, pad, (x - 2, top + 4, 5, ROPE_HEIGHTS[-1] - 2))
        for height, color in zip(ROPE_HEIGHTS, (pal.WHITE, pal.RED, pal.WHITE)):
            y = MAT_TOP - height
            pygame.draw.line(surface, color, (BACK_POSTS[0] + 2, y), (BACK_POSTS[1] - 2, y))
        return surface

    def _build_foreground(self) -> pygame.Surface:
        """Vordere Pfosten und seitliche Seile: werden ÜBER die Kämpfer gezeichnet (Tiefe)."""
        surface = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT), pygame.SRCALPHA)
        for back_x, front_x, pad in zip(BACK_POSTS, FRONT_POSTS, (pal.BLUE, pal.RED)):
            front_bottom = MAT_BOTTOM + 4
            top = front_bottom - ROPE_HEIGHTS[-1] - 14
            for height, color in zip(ROPE_HEIGHTS, (pal.WHITE, pal.RED, pal.WHITE)):
                back_y = MAT_TOP - height
                front_y = front_bottom - height - 6
                pygame.draw.line(surface, color, (back_x, back_y), (front_x, front_y))
            pygame.draw.rect(surface, pal.BLACK, (front_x - 3, top - 1, 7, front_bottom - top + 2))
            pygame.draw.rect(surface, pal.GREY, (front_x - 2, top, 5, front_bottom - top))
            pygame.draw.rect(surface, pad, (front_x - 3, top + 5, 7, ROPE_HEIGHTS[-1]))
        return surface

    # ------------------------------------------------------------ Zeichnen
    def draw_background(self, surface: pygame.Surface, tick: int, excitement: float = 0.0,
                        logo: bool = True) -> None:
        """excitement (0..1): wie aufgeregt das Publikum ist (springt und fotografiert).
        logo: Schriftzug auf der Ringschürze (in Menüs aus, damit Texte Platz haben)."""
        surface.blit(self.hall, (0, 0))
        for x, y, color, radius, row in self.crowd:
            jump = 0
            if excitement > 0 and (x + row * 5) % 3 == 0:
                jump = int(abs(math.sin(tick * 0.4 + x)) * 3 * excitement)
            head_y = y - jump
            pygame.draw.rect(surface, color, (x - radius - 1, head_y + radius, radius * 2 + 3, 20))
            pygame.draw.circle(surface, color, (x, head_y), radius)
        self._draw_camera_flashes(surface, excitement)
        surface.blit(self.ring_back, (0, 0))
        if logo:
            self.font.draw(surface, "KI IM RING", (config.INTERNAL_WIDTH // 2, MAT_BOTTOM + 12),
                           pal.YELLOW, scale=2, align="center")

    def _draw_camera_flashes(self, surface: pygame.Surface, excitement: float) -> None:
        if self.rng.random() < 0.02 + 0.3 * excitement:
            self.flashes.append([self.rng.randint(4, 316), self.rng.randint(66, 100), 4])
        for flash in self.flashes:
            x, y, life = flash
            surface.set_at((x, y), pal.WHITE)
            if life > 2:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    surface.set_at((x + dx, y + dy), pal.YELLOW)
            flash[2] -= 1
        self.flashes = [f for f in self.flashes if f[2] > 0]

    def draw_foreground(self, surface: pygame.Surface) -> None:
        surface.blit(self.foreground, (0, 0))

    @staticmethod
    def draw_shadow(surface: pygame.Surface, x: float, width: int = 30) -> None:
        """Dunkler Schatten unter einem Kämpfer."""
        rect = pygame.Rect(0, 0, width, 5)
        rect.center = (round(x), FLOOR_Y)
        pygame.draw.ellipse(surface, pal.SLATE, rect)
