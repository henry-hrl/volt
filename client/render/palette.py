"""Die eigene 16-Farben-Palette des Spiels.

Alte Spielkonsolen konnten nur wenige Farben gleichzeitig darstellen. Wir beschränken
uns freiwillig auf 16 Farben: Das sorgt für einen einheitlichen Retro-Look.
ALLE Grafiken im Spiel verwenden nur Farben aus dieser Datei.
"""

BLACK = (14, 10, 22)        # Umrisse, Schatten
NIGHT = (30, 24, 52)        # Hintergrund der Halle
PURPLE = (62, 46, 92)       # Publikum
SLATE = (98, 92, 130)       # Publikum hell, Metall-Schatten
WHITE = (244, 240, 228)
SKIN = (232, 176, 128)
SKIN_DARK = (180, 118, 82)
RED = (214, 56, 64)
DARK_RED = (130, 30, 48)
ORANGE = (240, 140, 50)
YELLOW = (250, 214, 90)
GREEN = (92, 196, 96)
BLUE = (64, 120, 220)
DARK_BLUE = (36, 62, 140)
GREY = (164, 168, 186)      # Metall, Ringpfosten
BROWN = (120, 78, 58)       # Haare, Holz

PALETTE = (BLACK, NIGHT, PURPLE, SLATE, WHITE, SKIN, SKIN_DARK, RED,
           DARK_RED, ORANGE, YELLOW, GREEN, BLUE, DARK_BLUE, GREY, BROWN)

# Farben, die eine Bedeutung haben (damit man sie nicht überall neu wählt)
PLAYER_COLOR = BLUE
AI_COLOR = RED
