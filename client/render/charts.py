"""Liniendiagramme im Pixel-Stil für den Statistik-Bildschirm.

Jedes Diagramm zeigt genau EINE Größe (keine zwei y-Achsen in einem Diagramm),
mit dezentem Gitter, wenigen Achsenbeschriftungen und gestrichelten Linien an den
Grenzen der Trainingsphasen.
"""

from __future__ import annotations

import pygame

from client.render import palette as pal
from client.render.pixel_font import PixelFont


def _nice_number(value: float) -> str:
    if abs(value) >= 1000:
        return f"{value / 1000:.0f}K" if value % 1000 == 0 else f"{value / 1000:.1f}K"
    return f"{value:.0f}"


def draw_line_chart(ui: pygame.Surface, font: PixelFont, rect: pygame.Rect, xs: list[float],
                    ys: list[float], y_range: tuple[float, float], color, title: str,
                    y_ticks: list[float], phases: list[tuple[int, str]] = (),
                    y_suffix: str = "", show_x_axis: bool = True,
                    phase_labels: bool = False) -> None:
    """Zeichnet eine Linie (ys über xs) in das Rechteck rect."""
    font.draw(ui, title, (rect.left, rect.top - 11), pal.WHITE)
    plot = rect.inflate(-34, 0).move(17, 0)   # links Platz für die y-Beschriftung
    low, high = y_range
    x_min, x_max = (xs[0], xs[-1]) if xs else (0, 1)
    x_span = max(1, x_max - x_min)

    def to_x(value: float) -> int:
        return plot.left + round((value - x_min) / x_span * (plot.width - 1))

    def to_y(value: float) -> int:
        share = (min(high, max(low, value)) - low) / (high - low)
        return plot.bottom - 1 - round(share * (plot.height - 1))

    # Gitter (dezent) mit y-Beschriftung
    for tick in y_ticks:
        y = to_y(tick)
        for x in range(plot.left, plot.right, 3):
            ui.set_at((x, y), pal.PURPLE)
        font.draw(ui, f"{_nice_number(tick)}{y_suffix}", (plot.left - 4, y - 3), pal.GREY,
                  align="right", shadow=None)
    pygame.draw.line(ui, pal.SLATE, plot.bottomleft, (plot.right, plot.bottom))

    # Phasengrenzen (gestrichelt); Namen darunter, versetzt, damit sie sich nicht überlappen
    row_ends = [-999, -999]
    for start, name in phases:
        x = to_x(start)
        for y in range(plot.top, plot.bottom, 4):
            ui.set_at((x, y), pal.SLATE)
        if phase_labels:
            label = name.upper()
            width = len(label) * 6
            row = 0 if x > row_ends[0] + 4 else 1 if x > row_ends[1] + 4 else None
            if row is None:            # kein Platz mehr: nur die Linie, kein Name (sonst Textsalat)
                continue
            for y in range(plot.bottom, plot.bottom + 11 + row * 9, 2):
                ui.set_at((x, y), pal.SLATE)
            font.draw(ui, label, (x + 2, plot.bottom + 12 + row * 9), pal.GREY, shadow=None)
            row_ends[row] = x + width

    # Die Linie: pro Pixelspalte ein Punkt (bei tausenden Kämpfen viel schneller)
    if len(xs) >= 2:
        points = []
        index = 0
        for px in range(plot.left, plot.right):
            target = x_min + (px - plot.left) / max(1, plot.width - 1) * x_span
            while index < len(xs) - 1 and xs[index] < target:
                index += 1
            points.append((px, to_y(ys[index])))
        pygame.draw.lines(ui, color, False, points, 1)

    if show_x_axis and xs:
        for value, align in ((x_min, "left"), (x_max, "right")):
            font.draw(ui, _nice_number(value), (to_x(value), plot.bottom + 3), pal.GREY,
                      align=align, shadow=None)
        font.draw(ui, "TRAININGSKÄMPFE", (plot.centerx, plot.bottom + 3), pal.GREY, align="center",
                  shadow=None)
