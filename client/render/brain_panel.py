"""Einblendung (F1): Was denkt die KI gerade?

Zeigt den taktischen Zustand, die Vorhersage und die Q-Werte der erlaubten Aktionen.
Meilenstein 5 baut daraus die große Automaten-Ansicht mit Graph.
"""

from __future__ import annotations

import pygame

from ai.brain import Brain
from client.render import palette as pal
from client.render.pixel_font import PixelFont
from shared.actions import ACTION_LABELS

TACTIC_COLORS = {"AGGRESSIV": pal.RED, "DEFENSIV": pal.BLUE, "KONTER": pal.ORANGE,
                 "ERHOLEN": pal.GREEN}
PANEL = pygame.Rect(6, 64, 196, 132)
BAR_MAX = 70


def draw_brain_panel(ui: pygame.Surface, font: PixelFont, brain: Brain) -> None:
    info = brain.info
    shade = pygame.Surface(PANEL.size, pygame.SRCALPHA)
    shade.fill((*pal.BLACK, 200))
    ui.blit(shade, PANEL.topleft)
    pygame.draw.rect(ui, pal.SLATE, PANEL, 1)

    x, y = PANEL.left + 6, PANEL.top + 6
    font.draw(ui, "KI-GEHIRN", (x, y), pal.YELLOW)
    y += 12
    font.draw(ui, "TAKTIK:", (x, y), pal.GREY)
    font.draw(ui, info.tactic, (x + 48, y), TACTIC_COLORS.get(info.tactic, pal.WHITE))
    y += 10
    if info.signal:
        font.draw(ui, f"SIGNAL: {info.signal}", (x, y), pal.GREY)
    y += 12
    if info.predicted is None:
        prediction = "NOCH KEINE DATEN"
    else:
        prediction = f"{ACTION_LABELS[info.predicted]} ({info.predicted_probability:.0%})"
    font.draw(ui, "SPIELER MACHT VERMUTLICH:", (x, y), pal.GREY)
    font.draw(ui, prediction, (x, y + 10), pal.WHITE)
    y += 24
    font.draw(ui, "Q-WERTE (ERLAUBTE AKTIONEN):", (x, y), pal.GREY)
    y += 11
    _draw_q_bars(ui, font, info, x, y)


def _draw_q_bars(ui: pygame.Surface, font: PixelFont, info, x: int, y: int) -> None:
    if not info.q_values:
        return
    biggest = max(1.0, max(abs(v) for v in info.q_values.values()))
    zero_x = x + 58 + BAR_MAX // 2
    for action, value in info.q_values.items():
        chosen = action is info.chosen
        color = pal.YELLOW if chosen else pal.WHITE
        font.draw(ui, (">" if chosen else " ") + ACTION_LABELS[action], (x, y), color, shadow=None)
        length = int(abs(value) / biggest * BAR_MAX / 2)
        bar_color = pal.GREEN if value >= 0 else pal.RED
        left = zero_x if value >= 0 else zero_x - length
        pygame.draw.rect(ui, bar_color, (left, y + 1, max(1, length), 5))
        pygame.draw.line(ui, pal.SLATE, (zero_x, y), (zero_x, y + 6))
        font.draw(ui, f"{value:+.1f}", (x + 58 + BAR_MAX + 4, y), color, shadow=None)
        y += 9
    if info.explored:
        font.draw(ui, "(ZUFÄLLIG GEWÄHLT)", (x, y + 2), pal.ORANGE, shadow=None)
