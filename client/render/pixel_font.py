"""Eine eigene Pixel-Schrift (Bitmap-Font), komplett im Code definiert.

Jedes Zeichen ist 5 Pixel breit und 7 Pixel hoch. "#" = Pixel an, "." = Pixel aus.
Es gibt nur Großbuchstaben (wie bei alten Spielautomaten); Kleinbuchstaben werden
automatisch in Großbuchstaben umgewandelt.
"""

from __future__ import annotations

import pygame

from client.render import palette

GLYPH_WIDTH = 5
GLYPH_HEIGHT = 7
SPACING = 1        # Abstand zwischen zwei Zeichen
LINE_SPACING = 3   # Abstand zwischen zwei Zeilen

_GLYPH_ROWS = {
    "A": ".###. #...# #...# ##### #...# #...# #...#",
    "B": "####. #...# #...# ####. #...# #...# ####.",
    "C": ".###. #...# #.... #.... #.... #...# .###.",
    "D": "####. #...# #...# #...# #...# #...# ####.",
    "E": "##### #.... #.... ####. #.... #.... #####",
    "F": "##### #.... #.... ####. #.... #.... #....",
    "G": ".###. #...# #.... #.### #...# #...# .####",
    "H": "#...# #...# #...# ##### #...# #...# #...#",
    "I": ".###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.",
    "J": "..### ...#. ...#. ...#. ...#. #..#. .##..",
    "K": "#...# #..#. #.#.. ##... #.#.. #..#. #...#",
    "L": "#.... #.... #.... #.... #.... #.... #####",
    "M": "#...# ##.## #.#.# #.#.# #...# #...# #...#",
    "N": "#...# #...# ##..# #.#.# #..## #...# #...#",
    "O": ".###. #...# #...# #...# #...# #...# .###.",
    "P": "####. #...# #...# ####. #.... #.... #....",
    "Q": ".###. #...# #...# #...# #.#.# #..#. .##.#",
    "R": "####. #...# #...# ####. #.#.. #..#. #...#",
    "S": ".#### #.... #.... .###. ....# ....# ####.",
    "T": "##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "U": "#...# #...# #...# #...# #...# #...# .###.",
    "V": "#...# #...# #...# #...# #...# .#.#. ..#..",
    "W": "#...# #...# #...# #.#.# #.#.# #.#.# .#.#.",
    "X": "#...# #...# .#.#. ..#.. .#.#. #...# #...#",
    "Y": "#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..",
    "Z": "##### ....# ...#. ..#.. .#... #.... #####",
    "Ä": ".#.#. ..... .###. #...# ##### #...# #...#",
    "Ö": ".#.#. ..... .###. #...# #...# #...# .###.",
    "Ü": ".#.#. ..... #...# #...# #...# #...# .###.",
    "ß": ".##.. #..#. #.#.. #..#. #...# #...# #.##.",
    "0": ".###. #...# #..## #.#.# ##..# #...# .###.",
    "1": "..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.",
    "2": ".###. #...# ....# ...#. ..#.. .#... #####",
    "3": "####. ....# ....# .###. ....# ....# ####.",
    "4": "...#. ..##. .#.#. #..#. ##### ...#. ...#.",
    "5": "##### #.... ####. ....# ....# #...# .###.",
    "6": ".###. #.... #.... ####. #...# #...# .###.",
    "7": "##### ....# ...#. ..#.. .#... .#... .#...",
    "8": ".###. #...# #...# .###. #...# #...# .###.",
    "9": ".###. #...# #...# .#### ....# ....# .###.",
    " ": "..... ..... ..... ..... ..... ..... .....",
    ".": "..... ..... ..... ..... ..... .##.. .##..",
    ",": "..... ..... ..... ..... .##.. ..#.. .#...",
    ":": "..... .##.. .##.. ..... .##.. .##.. .....",
    "!": "..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..",
    "?": ".###. #...# ....# ...#. ..#.. ..... ..#..",
    "-": "..... ..... ..... .###. ..... ..... .....",
    "+": "..... ..#.. ..#.. ##### ..#.. ..#.. .....",
    "/": "....# ....# ...#. ..#.. .#... #.... #....",
    "%": "##..# ##..# ...#. ..#.. .#... #..## #..##",
    "(": "...#. ..#.. .#... .#... .#... ..#.. ...#.",
    ")": ".#... ..#.. ...#. ...#. ...#. ..#.. .#...",
    "'": "..#.. ..#.. .#... ..... ..... ..... .....",
    '"': ".#.#. .#.#. ..... ..... ..... ..... .....",
    ">": ".#... ..#.. ...#. ....# ...#. ..#.. .#...",
    "<": "...#. ..#.. .#... #.... .#... ..#.. ...#.",
    "=": "..... ..... ##### ..... ##### ..... .....",
    "_": "..... ..... ..... ..... ..... ..... #####",
    "*": "..... #.#.# .###. ##### .###. #.#.# .....",
    "#": ".#.#. ##### .#.#. .#.#. .#.#. ##### .#.#.",
}

# Zeichen -> Liste von 7 Zeilen-Strings
GLYPHS: dict[str, list[str]] = {char: rows.split() for char, rows in _GLYPH_ROWS.items()}


def normalize(text: str) -> str:
    """Großbuchstaben; unbekannte Zeichen werden zu '?'."""
    text = text.replace("ä", "Ä").replace("ö", "Ö").replace("ü", "Ü")
    text = "".join(ch if ch == "ß" else ch.upper() for ch in text)
    return "".join(ch if ch in GLYPHS or ch == "\n" else "?" for ch in text)


def text_size(text: str, scale: int = 1) -> tuple[int, int]:
    """Breite und Höhe eines (auch mehrzeiligen) Textes in Pixeln."""
    lines = normalize(text).split("\n")
    longest = max(len(line) for line in lines)
    width = max(0, longest * (GLYPH_WIDTH + SPACING) - SPACING)
    height = len(lines) * GLYPH_HEIGHT + (len(lines) - 1) * LINE_SPACING
    return width * scale, height * scale


class PixelFont:
    """Zeichnet Texte mit der Pixel-Schrift. Fertige Texte werden zwischengespeichert."""

    def __init__(self):
        self._cache: dict = {}

    def render(self, text: str, color=palette.WHITE, scale: int = 1) -> pygame.Surface:
        key = (text, color, scale)
        if key not in self._cache:
            if len(self._cache) > 2000:  # Speicher nicht unendlich wachsen lassen
                self._cache.clear()
            self._cache[key] = self._render_uncached(text, color, scale)
        return self._cache[key]

    @staticmethod
    def _render_uncached(text: str, color, scale: int) -> pygame.Surface:
        width, height = text_size(text, 1)
        surface = pygame.Surface((max(1, width), height), pygame.SRCALPHA)
        for line_index, line in enumerate(normalize(text).split("\n")):
            top = line_index * (GLYPH_HEIGHT + LINE_SPACING)
            for char_index, char in enumerate(line):
                left = char_index * (GLYPH_WIDTH + SPACING)
                for y, row in enumerate(GLYPHS[char]):
                    for x, pixel in enumerate(row):
                        if pixel == "#":
                            surface.set_at((left + x, top + y), color)
        if scale != 1:
            surface = pygame.transform.scale(surface, (surface.get_width() * scale,
                                                       surface.get_height() * scale))
        return surface

    def draw(self, surface: pygame.Surface, text: str, pos: tuple[int, int],
             color=palette.WHITE, scale: int = 1, align: str = "left",
             shadow=palette.BLACK) -> pygame.Rect:
        """Zeichnet Text mit Schatten. align: "left", "center" oder "right" (bezogen auf pos)."""
        image = self.render(text, color, scale)
        rect = image.get_rect()
        x, y = pos
        if align == "center":
            rect.midtop = (x, y)
        elif align == "right":
            rect.topright = (x, y)
        else:
            rect.topleft = (x, y)
        if shadow is not None:
            surface.blit(self.render(text, shadow, scale), rect.move(scale, scale))
        surface.blit(image, rect)
        return rect
