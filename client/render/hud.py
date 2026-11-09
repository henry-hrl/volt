"""HUD: Lebens- und Ausdauerbalken, Ringuhr, Namen und große Einblendungen.

Alles wird auf die UI-Ebene (640x360) mit der Pixel-Schrift gezeichnet.
Der Lebensbalken hat eine "Schadensspur": Ein heller Rest zeigt kurz, wie viel
gerade abgezogen wurde. So sieht man auch schnelle Treffer gut.
"""

from __future__ import annotations

import pygame

from client.render import palette as pal
from client.render.pixel_font import PixelFont
from shared import config
from shared.actions import attack_spec, Action
from shared.engine import Engine

BAR_WIDTH = 250
UI_WIDTH = config.INTERNAL_WIDTH * config.UI_SCALE
UI_HEIGHT = config.INTERNAL_HEIGHT * config.UI_SCALE


class Hud:
    def __init__(self, font: PixelFont):
        self.font = font
        self.trail_hp = [config.MAX_HP, config.MAX_HP]  # langsam nachlaufender Wert

    def update(self, engine: Engine) -> None:
        for i, fighter in enumerate(engine.fighters):
            if self.trail_hp[i] > fighter.hp:
                self.trail_hp[i] = max(fighter.hp, self.trail_hp[i] - 0.4)
            else:
                self.trail_hp[i] = fighter.hp

    # ---------------------------------------------------------------- Balken
    @staticmethod
    def _bar(ui, x, y, width, height, fraction, color, align_right, trail=None) -> None:
        pygame.draw.rect(ui, pal.BLACK, (x - 2, y - 2, width + 4, height + 4))
        pygame.draw.rect(ui, pal.NIGHT, (x, y, width, height))

        def fill(frac, col):
            filled = int(width * max(0.0, min(1.0, frac)))
            left = x + width - filled if align_right else x
            pygame.draw.rect(ui, col, (left, y, filled, height))
            return left, filled

        if trail is not None:
            fill(trail, pal.WHITE)
        left, filled = fill(fraction, color)
        if filled > 2:  # heller Streifen oben = Retro-Glanz
            pygame.draw.line(ui, pal.WHITE if color != pal.WHITE else pal.GREY,
                             (left, y + 1), (left + filled - 1, y + 1))
        for seg in range(x + 25, x + width, 25):  # Segmente wie bei alten Automaten
            pygame.draw.line(ui, pal.BLACK, (seg, y), (seg, y + height - 1))

    def draw(self, ui: pygame.Surface, engine: Engine, names: tuple[str, str],
             ai_mode: str, tick: int) -> None:
        jab_cost = attack_spec(Action.JAB).stamina_cost
        for fighter, name in zip(engine.fighters, names):
            right = fighter.index == 1
            x = UI_WIDTH - 16 - BAR_WIDTH if right else 16
            name_color = pal.AI_COLOR if right else pal.PLAYER_COLOR
            self.font.draw(ui, name, (UI_WIDTH - 16 if right else 16, 6), name_color, scale=2,
                           align="right" if right else "left")
            self._bar(ui, x, 24, BAR_WIDTH, 12, fighter.hp / config.MAX_HP, pal.RED, right,
                      trail=self.trail_hp[fighter.index] / config.MAX_HP)
            exhausted = fighter.stamina < jab_cost
            stamina_color = pal.ORANGE if exhausted and (tick // 8) % 2 else pal.YELLOW
            self._bar(ui, x, 42, BAR_WIDTH, 5, fighter.stamina / config.MAX_STAMINA,
                      stamina_color, right)
            if exhausted:
                self.font.draw(ui, "ERSCHÖPFT", (x + (BAR_WIDTH if right else 0), 52),
                               pal.ORANGE, align="right" if right else "left")
        self._draw_clock(ui, engine)
        mode_color = {"SERVER": pal.GREEN, "OFFLINE": pal.ORANGE}.get(ai_mode, pal.GREY)
        self.font.draw(ui, f"KI: {ai_mode}", (UI_WIDTH - 8, UI_HEIGHT - 12), mode_color, align="right")

    def _draw_clock(self, ui: pygame.Surface, engine: Engine) -> None:
        box = pygame.Rect(0, 4, 60, 34)
        box.centerx = UI_WIDTH // 2
        pygame.draw.rect(ui, pal.BLACK, box)
        pygame.draw.rect(ui, pal.YELLOW, box, 2)
        color = pal.RED if engine.seconds_left <= 10 else pal.WHITE
        self.font.draw(ui, f"{engine.seconds_left:02d}", (box.centerx, box.top + 7), color, scale=3,
                       align="center")
        self.font.draw(ui, f"RUNDE {engine.round}/{config.ROUNDS}", (box.centerx, box.bottom + 4),
                       pal.GREY, align="center")

    def draw_states(self, ui: pygame.Surface, engine: Engine, names: tuple[str, str]) -> None:
        """Ebene-1-Automat: aktueller Zustand beider Kämpfer (F1 schaltet um)."""
        for fighter, name in zip(engine.fighters, names):
            timer = f" ({fighter.state_timer})" if fighter.state_timer else ""
            text = f"{name}: {fighter.state.value}{timer}"
            if fighter.index == 0:
                self.font.draw(ui, text, (8, UI_HEIGHT - 24), pal.PLAYER_COLOR)
            else:
                self.font.draw(ui, text, (UI_WIDTH - 8, UI_HEIGHT - 24), pal.AI_COLOR, align="right")

    # ----------------------------------------------------------- Einblendungen
    def banner(self, ui: pygame.Surface, text: str, color=pal.WHITE, sub: str = "",
               scale: int = 6, y: int = 110) -> None:
        self.font.draw(ui, text, (UI_WIDTH // 2, y), color, scale=scale, align="center")
        if sub:
            self.font.draw(ui, sub, (UI_WIDTH // 2, y + 8 * scale + 6), pal.WHITE, scale=1,
                           align="center")


def dim(ui: pygame.Surface, alpha: int = 160) -> None:
    """Dunkelt alles darunter ab (für Pause und Menüs)."""
    shade = pygame.Surface(ui.get_size(), pygame.SRCALPHA)
    shade.fill((*pal.BLACK, alpha))
    ui.blit(shade, (0, 0))


def panel(ui: pygame.Surface, rect: pygame.Rect, border=pal.YELLOW) -> None:
    """Dunkler Kasten mit Rahmen, z. B. hinter Menüs."""
    pygame.draw.rect(ui, pal.BLACK, rect)
    pygame.draw.rect(ui, border, rect, 2)
    pygame.draw.rect(ui, pal.PURPLE, rect.inflate(-6, -6), 1)
