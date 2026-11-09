"""HUD (Lebens-/Ausdauerbalken, Uhr, Texte) für Meilenstein 1.

Die Texte werden direkt auf das große Fenster gezeichnet (scharfe Systemschrift).
In Meilenstein 2 kommt eine eigene Pixel-Schrift.
"""

from __future__ import annotations

import pygame

from shared import config
from shared.engine import Engine
from shared.fighter import Fighter

WHITE = (240, 240, 240)
GREY = (150, 150, 160)
HP_COLOR = (230, 60, 60)
STAMINA_COLOR = (240, 200, 60)
BAR_BACK = (40, 40, 50)


class Hud:
    """Zeichnet alle Anzeigen. Hält nur die Schriftarten, sonst keinen Zustand."""

    def __init__(self, scale: int):
        self.scale = scale
        self.font_small = pygame.font.Font(None, 28)
        self.font_big = pygame.font.Font(None, 48)
        self.font_huge = pygame.font.Font(None, 110)

    # ------------------------------------------------------------- Hilfen
    def text(self, surface, message, font, color=WHITE, center=None, topleft=None, topright=None):
        image = font.render(message, True, color)
        rect = image.get_rect()
        if center:
            rect.center = center
        elif topright:
            rect.topright = topright
        else:
            rect.topleft = topleft or (0, 0)
        surface.blit(image, rect)

    def _bar(self, surface, x, y, width, height, fraction, color, align_right=False):
        pygame.draw.rect(surface, BAR_BACK, (x, y, width, height))
        filled = int(width * max(0.0, min(1.0, fraction)))
        fill_x = x + width - filled if align_right else x
        pygame.draw.rect(surface, color, (fill_x, y, filled, height))
        pygame.draw.rect(surface, WHITE, (x, y, width, height), 2)

    # ------------------------------------------------------------- HUD
    def draw(self, surface: pygame.Surface, engine: Engine, names: tuple[str, str],
             ai_mode: str) -> None:
        width = surface.get_width()
        bar_width = 440
        for fighter, name in zip(engine.fighters, names):
            right = fighter.index == 1
            x = width - 20 - bar_width if right else 20
            self._bar(surface, x, 20, bar_width, 26, fighter.hp / config.MAX_HP, HP_COLOR, right)
            self._bar(surface, x, 52, bar_width, 12, fighter.stamina / config.MAX_STAMINA,
                      STAMINA_COLOR, right)
            label_pos = {"topright": (width - 20, 70)} if right else {"topleft": (20, 70)}
            self.text(surface, name, self.font_small, **label_pos)

        self.text(surface, str(engine.seconds_left), self.font_big, center=(width // 2, 34))
        self.text(surface, f"Runde {engine.round}/{config.ROUNDS}", self.font_small, GREY,
                  center=(width // 2, 66))
        self.text(surface, f"KI: {ai_mode}", self.font_small, GREY, topright=(width - 20, 92))

    def draw_fighter_states(self, surface: pygame.Surface, engine: Engine) -> None:
        """Zeigt den Automaten-Zustand beider Kämpfer (Ebene 1). Umschalten mit F1."""
        height = surface.get_height()
        for fighter in engine.fighters:
            self._state_line(surface, fighter, height)

    def _state_line(self, surface, fighter: Fighter, height: int) -> None:
        timer = f" ({fighter.state_timer})" if fighter.state_timer else ""
        message = f"Zustand: {fighter.state.value}{timer}"
        if fighter.index == 0:
            self.text(surface, message, self.font_small, topleft=(20, height - 40))
        else:
            self.text(surface, message, self.font_small, topright=(surface.get_width() - 20, height - 40))

    @staticmethod
    def dim_screen(surface: pygame.Surface, alpha: int = 170) -> None:
        """Dunkelt das Bild ab, damit Texte darüber gut lesbar sind."""
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((0, 0, 0, alpha))
        surface.blit(shade, (0, 0))

    def draw_banner(self, surface: pygame.Surface, message: str, sub: str = "") -> None:
        """Große Einblendung in der Bildmitte (z. B. "RUNDE 1", "K.O.!")."""
        center_x, center_y = surface.get_width() // 2, surface.get_height() // 2 - 60
        self.text(surface, message, self.font_huge, (0, 0, 0), center=(center_x + 4, center_y + 4))
        self.text(surface, message, self.font_huge, WHITE, center=(center_x, center_y))
        if sub:
            self.text(surface, sub, self.font_small, WHITE, center=(center_x, center_y + 60))
