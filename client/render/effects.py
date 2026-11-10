"""Effekte für das Spielgefühl: Bildschirm-Wackeln, Treffer-Blitz, Funken, Texte.

Die Effekte reagieren auf die Ereignisse der Engine (Treffer, Block, Ausweichen, K.O.),
ändern aber NICHTS an den Regeln. Sie sind reine Darstellung.

"Hitstop": Bei harten Treffern friert das Bild für ein paar Ticks ein. Das ist ein
klassischer Trick aus Kampfspielen, damit sich Treffer "wuchtig" anfühlen.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import pygame

from client.render import palette as pal
from client.render.pixel_font import PixelFont
from client.render.ring import FLOOR_Y
from shared import config
from shared.engine import Engine, EventKind, GameEvent

HEAD_HEIGHT = 47   # Trefferpunkt über dem Boden (ungefähr Kopfhöhe)


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: int
    color: tuple


@dataclass
class FloatingText:
    text: str
    x: float
    y: float
    color: tuple
    life: int = 40


class Effects:
    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.particles: list[Particle] = []
        self.texts: list[FloatingText] = []
        self.stars: list[list] = []      # [x, y, Restdauer] – kleine Treffer-Sterne
        self.shake_ticks = 0
        self.shake_strength = 0
        self.hitstop = 0                 # Ticks, in denen die Engine pausiert
        self.flash_ticks = [0, 0]        # Treffer-Blitz pro Kämpfer
        self.screen_flash = 0            # ganzer Bildschirm weiß (K.O.)
        self.excitement = 0.0            # Publikum: 0 = ruhig, 1 = tobt

    # ------------------------------------------------------------ Ereignisse
    def on_events(self, events: list[GameEvent], engine: Engine) -> None:
        for event in events:
            handler = {
                EventKind.HIT: self._on_hit,
                EventKind.BLOCK: self._on_block,
                EventKind.DODGE: self._on_dodge,
                EventKind.KO: self._on_ko,
                EventKind.GUARD_BREAK: self._on_guard_break,
            }.get(event.kind)
            if handler:
                handler(event, engine)

    def _impact_point(self, event: GameEvent, engine: Engine) -> tuple[float, float]:
        defender = engine.fighters[event.defender]
        attacker = engine.fighters[event.attacker]
        return defender.x - attacker.facing * 7, FLOOR_Y - HEAD_HEIGHT

    def _on_hit(self, event: GameEvent, engine: Engine) -> None:
        key = "COUNTER" if event.counter else event.action.value
        self._shake(config.SHAKE_TICKS[key], 2 if key in ("UPPERCUT", "COUNTER") else 1)
        self.hitstop = max(self.hitstop, config.HITSTOP_TICKS[key])
        self.flash_ticks[event.defender] = config.HIT_FLASH_TICKS
        x, y = self._impact_point(event, engine)
        self._burst(x, y, 6 + int(event.damage), (pal.WHITE, pal.YELLOW, pal.ORANGE), speed=2.0)
        self.stars.append([x, y, 6])
        self.excitement = min(1.0, self.excitement + event.damage / 20)
        if event.counter:
            self.texts.append(FloatingText("KONTER!", x, y - 10, pal.ORANGE))

    def _on_block(self, event: GameEvent, engine: Engine) -> None:
        x, y = self._impact_point(event, engine)
        self._burst(x, y, 5, (pal.WHITE, pal.GREY, pal.BLUE), speed=1.2)
        self.texts.append(FloatingText("BLOCK", x, y - 10, pal.GREY, life=25))

    def _on_dodge(self, event: GameEvent, engine: Engine) -> None:
        x, _ = self._impact_point(event, engine)
        self.texts.append(FloatingText("AUSGEWICHEN!", x, FLOOR_Y - 62, pal.GREEN, life=30))

    def _on_guard_break(self, event: GameEvent, engine: Engine) -> None:
        x, y = self._impact_point(event, engine)
        self.texts.append(FloatingText("DECKUNG WEG!", x, y - 18, pal.RED, life=45))

    def _on_ko(self, event: GameEvent, engine: Engine) -> None:
        self._shake(config.SHAKE_TICKS["KO"], 3)
        self.hitstop = max(self.hitstop, config.HITSTOP_TICKS["KO"])
        self.screen_flash = 6
        self.excitement = 1.0

    # --------------------------------------------------------------- Helfer
    def _shake(self, ticks: int, strength: int) -> None:
        if ticks > self.shake_ticks:
            self.shake_ticks, self.shake_strength = ticks, strength

    def _burst(self, x, y, count, colors, speed) -> None:
        for _ in range(count):
            self.particles.append(Particle(
                x, y, self.rng.uniform(-speed, speed), self.rng.uniform(-speed * 1.2, speed * 0.4),
                self.rng.randint(8, 16), self.rng.choice(colors)))

    # ----------------------------------------------------------- pro Tick
    def update(self) -> None:
        self.shake_ticks = max(0, self.shake_ticks - 1)
        self.hitstop = max(0, self.hitstop - 1)
        self.screen_flash = max(0, self.screen_flash - 1)
        self.flash_ticks = [max(0, t - 1) for t in self.flash_ticks]
        self.excitement *= 0.985
        for p in self.particles:
            p.x += p.vx
            p.y += p.vy
            p.vy += 0.15  # Schwerkraft
            p.life -= 1
        self.particles = [p for p in self.particles if p.life > 0]
        for text in self.texts:
            text.y -= 0.4
            text.life -= 1
        self.texts = [t for t in self.texts if t.life > 0]
        for star in self.stars:
            star[2] -= 1
        self.stars = [s for s in self.stars if s[2] > 0]

    def shake_offset(self) -> tuple[int, int]:
        if self.shake_ticks <= 0:
            return 0, 0
        s = self.shake_strength
        return self.rng.randint(-s, s), self.rng.randint(-s, s)

    def is_flashing(self, index: int) -> bool:
        return self.flash_ticks[index] > 0 and self.flash_ticks[index] % 2 == 0

    # ------------------------------------------------------------ Zeichnen
    def draw_world(self, surface: pygame.Surface) -> None:
        for x, y, life in self.stars:
            size = 2 + life
            color = pal.WHITE if life > 3 else pal.YELLOW
            cx, cy = int(x), int(y)
            pygame.draw.line(surface, color, (cx - size, cy), (cx + size, cy))
            pygame.draw.line(surface, color, (cx, cy - size), (cx, cy + size))
            half = size // 2
            pygame.draw.line(surface, color, (cx - half, cy - half), (cx + half, cy + half))
            pygame.draw.line(surface, color, (cx - half, cy + half), (cx + half, cy - half))
        for p in self.particles:
            surface.fill(p.color, (int(p.x), int(p.y), 2 if p.life > 6 else 1, 2 if p.life > 6 else 1))
        if self.screen_flash:
            surface.fill(pal.WHITE)

    def draw_ui(self, ui: pygame.Surface, font: PixelFont) -> None:
        scale = config.UI_SCALE
        for text in self.texts:
            font.draw(ui, text.text, (int(text.x * scale), int(text.y * scale)), text.color, align="center")
