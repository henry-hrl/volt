"""Minispiel-Duell um ein Power-up – die Einblendung im Online-Kampf.

Der Server hält den Kampf an und schickt "challenge". Diese Klasse zeigt die Aufgabe, nimmt die
Eingaben an und schickt die Antwort ("answer"). Wer zuerst richtig liegt, bekommt das Power-up;
"challenge_over" zeigt kurz, wer gewonnen hat. Danach geht der Kampf weiter.

    MATHE       Ergebnis eintippen, ENTER
    TIPPEN      den Text abtippen, ENTER

Zuschauer (role None) sehen alles, können aber nicht mitspielen.
"""

from __future__ import annotations

from typing import Callable

import pygame

from client import audio
from client.render import palette as pal
from client.render.hud import UI_WIDTH, dim, panel
from client.render.pixel_font import text_size
from shared import config
from shared import powerups as rules

TPS = config.TICKS_PER_SECOND
MAX_TYPED = 30


class MinigameOverlay:
    def __init__(self, message: dict, role: int | None, send: Callable[[dict], None]):
        self.id = message.get("id")
        self.kind = message.get("kind", "mathe")
        self.prize = message.get("prize", "")
        self.question = str(message.get("question", ""))
        self.ticks_left = int(message.get("seconds", rules.SECONDS.get(self.kind, 10)) * TPS)
        self.role = role                 # 0/1 = ich spiele mit, None = ich schaue zu
        self.send = send
        self.typed = ""
        self.wrong_ticks = 0             # rotes Aufblitzen nach falscher Antwort
        self.result: dict | None = None  # "challenge_over"
        self.result_ticks = 0
        self.tick = 0

    # ------------------------------------------------------------ Zustand
    @property
    def active(self) -> bool:
        """Läuft die Aufgabe noch (Eingaben möglich)?"""
        return self.result is None

    @property
    def finished(self) -> bool:
        """Ergebnis ist lange genug zu sehen gewesen: Einblendung kann weg."""
        return self.result is not None and self.result_ticks <= 0

    def update(self) -> None:
        self.tick += 1
        self.wrong_ticks = max(0, self.wrong_ticks - 1)
        if self.result is not None:
            self.result_ticks -= 1
        else:
            self.ticks_left = max(0, self.ticks_left - 1)

    def on_message(self, message: dict) -> None:
        if message.get("id") != self.id:
            return
        kind = message.get("type")
        if kind == "challenge_wrong":
            self.wrong_ticks = TPS // 2
            self.typed = ""
            audio.play("block")
        elif kind == "challenge_over":
            self.result = message
            self.result_ticks = int(message.get("seconds", config.POWERUP_RESULT_SECONDS) * TPS)
            won = message.get("winner")
            audio.play("menu_select" if won is not None and won == self.role else "bell")

    # ------------------------------------------------------------ Eingaben
    def handle_key(self, event: pygame.event.Event) -> None:
        if not self.active or self.role is None or event.type != pygame.KEYDOWN:
            return
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.typed.strip():
                self.send({"type": "answer", "id": self.id, "text": self.typed})
        elif event.key == pygame.K_BACKSPACE:
            self.typed = self.typed[:-1]
        else:
            self._type(getattr(event, "unicode", "") or "")

    def _type(self, chars: str) -> None:
        for char in chars.upper().replace("ß", "SS"):
            if len(self.typed) >= MAX_TYPED:
                return
            if self.kind == "mathe" and (char.isdigit() or (char == "-" and not self.typed)):
                self.typed += char
            elif self.kind == "tippen" and (char.isalnum() or char == " "):
                self.typed += char

    # ------------------------------------------------------------ Zeichnen
    def draw(self, ui: pygame.Surface, font, names: tuple[str, str], colors: tuple) -> None:
        dim(ui, 150)
        box = pygame.Rect(UI_WIDTH // 2 - 200, 66, 400, 220)
        panel(ui, box)
        font.draw(ui, "POWER-UP-DUELL!", (box.centerx, box.top + 10), pal.YELLOW, scale=3, align="center")
        font.draw(ui, f"PREIS: {rules.label(self.prize)} - {rules.explain(self.prize)}",
                  (box.centerx, box.top + 38), pal.GREEN, align="center")
        game = rules.GAMES.get(self.kind, self.kind.upper())
        seconds = -(-self.ticks_left // TPS)
        font.draw(ui, f"{game}", (box.left + 14, box.top + 54), pal.WHITE)
        if self.active:
            font.draw(ui, f"NOCH {seconds} S", (box.right - 14, box.top + 54),
                      pal.RED if seconds <= 3 else pal.WHITE, align="right")
            total = rules.SECONDS.get(self.kind, 10) * TPS
            bar = pygame.Rect(box.left + 14, box.top + 66, box.width - 28, 3)
            pygame.draw.rect(ui, pal.NIGHT, bar)
            pygame.draw.rect(ui, pal.YELLOW, (bar.left, bar.top, int(bar.width * self.ticks_left / total), 3))
        area = pygame.Rect(box.left + 14, box.top + 76, box.width - 28, box.height - 90)
        self._draw_typing(ui, font, area)
        if self.result is not None:
            self._draw_result(ui, font, box, names, colors)

    def _draw_typing(self, ui, font, area: pygame.Rect) -> None:
        question = f"{self.question} = ?" if self.kind == "mathe" else self.question
        scale = 4 if self.kind == "mathe" else 3 if len(question) <= 16 else 2
        font.draw(ui, question, (area.centerx, area.top + 6), pal.WHITE, scale=scale, align="center")
        if self.role is None:
            font.draw(ui, "DIE BOXER TIPPEN UM DIE WETTE ...", (area.centerx, area.top + 70), pal.GREY,
                      align="center")
            return
        field = pygame.Rect(area.centerx - 150, area.top + 50, 300, 34)
        border = pal.RED if self.wrong_ticks else pal.SLATE
        pygame.draw.rect(ui, pal.BLACK, field)
        pygame.draw.rect(ui, border, field, 2)
        cursor = "_" if self.active and (self.tick // 15) % 2 == 0 else ""
        if self.kind == "tippen":   # richtiger Anfang grün, ab dem ersten Fehler rot
            wanted = self.question.upper()
            good = 0
            while good < len(self.typed) and good < len(wanted) and self.typed[good] == wanted[good]:
                good += 1
            x = field.centerx - text_size(self.typed + cursor, 2)[0] // 2
            if good:
                x = font.draw(ui, self.typed[:good], (x, field.top + 10), pal.GREEN, scale=2).right
            font.draw(ui, self.typed[good:] + cursor, (x, field.top + 10), pal.RED, scale=2)
        else:
            font.draw(ui, self.typed + cursor, (field.centerx, field.top + 10), pal.WHITE, scale=2,
                      align="center")
        if not self.active:
            return
        hint = "FALSCH! NOCHMAL ..." if self.wrong_ticks else "ENTER: ABSCHICKEN"
        font.draw(ui, hint, (area.centerx, field.bottom + 8), pal.RED if self.wrong_ticks else pal.GREY,
                  align="center")

    def _draw_result(self, ui, font, box: pygame.Rect, names, colors) -> None:
        result = self.result
        strip = pygame.Rect(box.left + 10, box.bottom - 46, box.width - 20, 36)
        pygame.draw.rect(ui, pal.BLACK, strip)
        pygame.draw.rect(ui, pal.YELLOW, strip, 2)
        winner = result.get("winner")
        prize = rules.label(result.get("prize", self.prize))
        if winner in (0, 1):
            who = "DU BEKOMMST" if winner == self.role else f"{names[winner]} BEKOMMT"
            font.draw(ui, f"{who} {prize}!", (strip.centerx, strip.top + 5), colors[winner], scale=2,
                      align="center")
        else:
            reason = result.get("reason") or "NIEMAND"
            font.draw(ui, f"{reason} - KEIN POWER-UP", (strip.centerx, strip.top + 5), pal.WHITE, scale=2,
                      align="center")
        answer = result.get("answer")
        if answer and self.kind == "mathe":
            font.draw(ui, f"LÖSUNG: {self.question} = {answer}", (strip.centerx, strip.top + 24), pal.GREY,
                      align="center")
        else:
            font.draw(ui, "GLEICH GEHT DER KAMPF WEITER ...", (strip.centerx, strip.top + 24), pal.GREY,
                      align="center")


def draw_buffs(ui: pygame.Surface, font, buffs: list, tick: int) -> None:
    """Unter den Lebensbalken: was gerade wirkt (KRAFT mit Sekunden, SCHILD mit Punkten)."""
    for role, active in enumerate(buffs[:2]):
        if not isinstance(active, dict) or not active:
            continue
        parts = []
        if "kraft" in active:
            parts.append((f"KRAFT {active['kraft']} SEK", pal.ORANGE))
        if "schild" in active:
            parts.append((f"SCHILD {active['schild']}", pal.BLUE))
        right = role == 1
        x = UI_WIDTH - 16 if right else 16
        y = 62
        for text, color in parts:
            if (tick // 10) % 2 and text.startswith("KRAFT") and active["kraft"] <= 2:
                color = pal.WHITE                               # läuft gleich ab
            width = font.draw(ui, text, (x, y), color, align="right" if right else "left").width
            x = x - width - 10 if right else x + width + 10
