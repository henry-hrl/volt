"""Gemeinsame Ressourcen aller Szenen (Schrift, Sprites, Ring, Einstellungen).

Statt dass jede Szene alles neu lädt, bekommt jede Szene dieses App-Objekt.
"""

from __future__ import annotations

from client.render.pixel_font import PixelFont
from client.render.ring import RingRenderer
from client.render.sprites import SpriteBank


class App:
    def __init__(self, smoke: bool = False):
        self.font = PixelFont()
        self.sprites = SpriteBank()
        self.ring = RingRenderer(self.font)
        self.difficulty = "profi"   # zuletzt gewählte Schwierigkeitsstufe
        self.smoke = smoke          # Smoke-Test: Bot gegen Bot, keine Eingaben nötig
        self.use_server = True      # KI über den KI-Server spielen (sonst gleich offline)
        self.last_engine = None     # Engine des letzten Kampfes (für Ergebnis und Smoke-Test)
