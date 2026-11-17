"""Ergebnisbildschirm: Sieger, Grund und eine Statistik-Tabelle beider Boxer."""

from __future__ import annotations

import pygame

from client.render import palette as pal
from client.render.hud import UI_WIDTH, dim, panel
from client.render.ring import FLOOR_Y
from client.scenes.base import Menu, Scene
from client.scenes.menus import MENU_BOXER_X
from shared.engine import Engine
from shared.fighter import FighterState

SKINS = ("player", "ai")


class ResultScene(Scene):
    skins = SKINS      # welche Boxer links/rechts gezeichnet werden
    my_index = 0       # auf welcher Seite "ich" stehe (für SIEG / NIEDERLAGE)

    def __init__(self, app, engine: Engine, names: tuple[str, str], skins: tuple | None = None,
                 colors: tuple | None = None):
        super().__init__(app)
        self.engine = engine
        self.names = names
        if skins is not None:
            self.skins = skins            # eingefärbte Boxer wie im Kampf
        self.colors = colors or (pal.PLAYER_COLOR, pal.AI_COLOR)
        self.menu = Menu([("REVANCHE", "rematch"), ("HAUPTMENÜ", "menu")])

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "rematch":
            from client.scenes.fight_scene import FightScene
            self.next_scene = FightScene(self.app)
        elif choice == "menu" or event.key == pygame.K_ESCAPE:
            from client.scenes.menus import TitleScene
            self.next_scene = TitleScene(self.app)

    # ---------------------------------------------------------------- Texte
    def headline(self) -> tuple[str, tuple]:
        winner = self.engine.winner
        if winner is None:
            return "UNENTSCHIEDEN", pal.YELLOW
        if self.names[0] == "BOT":  # Smoke-Test: Bot gegen Bot
            return f"{self.names[winner]} GEWINNT", pal.YELLOW
        return ("SIEG!", pal.GREEN) if winner == self.my_index else ("NIEDERLAGE", pal.RED)

    def reason(self) -> str:
        engine = self.engine
        if engine.result_reason == "KO":
            return f"DURCH K.O. IN RUNDE {engine.round}"
        if engine.result_reason == "PUNKTE":
            left, right = (f.stats.damage_dealt for f in engine.fighters)
            return f"NACH PUNKTEN ({left:.0f} : {right:.0f} SCHADEN)"
        return engine.result_reason

    def table_rows(self) -> list[tuple[str, str, str]]:
        left, right = (f.stats for f in self.engine.fighters)

        def row(label, getter):
            return label, getter(left), getter(right)

        return [
            row("TREFFER", lambda s: str(s.punches_landed)),
            row("SCHLÄGE", lambda s: str(s.punches_thrown)),
            row("TREFFERQUOTE", lambda s: f"{s.accuracy:.0%}"),
            row("SCHADEN", lambda s: f"{s.damage_dealt:.0f}"),
            row("KONTER", lambda s: str(s.counters)),
            row("GEBLOCKT", lambda s: str(s.blocks)),
            row("AUSGEWICHEN", lambda s: str(s.dodges)),
            row("DANEBEN", lambda s: str(s.whiffs)),
        ]

    # ------------------------------------------------------------- Zeichnen
    def draw_world(self, world: pygame.Surface) -> None:
        app, engine = self.app, self.engine
        app.ring.draw_background(world, self.tick, excitement=0.5 if engine.winner is not None else 0,
                                 logo=False)
        for index, x, facing in ((0, MENU_BOXER_X[0], 1), (1, MENU_BOXER_X[1], -1)):
            lost = engine.winner is not None and engine.winner != index
            state = FighterState.KO if lost and engine.result_reason == "KO" else \
                FighterState.HITSTUN if lost else FighterState.IDLE
            app.ring.draw_shadow(world, x)
            app.sprites.draw_fighter(world, self.skins[index], state, x, FLOOR_Y, facing, self.tick)
        app.ring.draw_foreground(world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 110)
        title, color = self.headline()
        font.draw(ui, title, (UI_WIDTH // 2, 12), color, scale=5, align="center")
        font.draw(ui, self.reason(), (UI_WIDTH // 2, 56), pal.WHITE, align="center")

        table = pygame.Rect(UI_WIDTH // 2 - 130, 70, 260, 182)
        panel(ui, table)
        left_x, mid_x, right_x = table.left + 40, table.centerx, table.right - 40
        font.draw(ui, self.names[0], (left_x, 80), self.colors[0], scale=2, align="center")
        font.draw(ui, self.names[1], (right_x, 80), self.colors[1], scale=2, align="center")
        y = 104
        for label, left, right in self.table_rows():
            font.draw(ui, label, (mid_x, y), pal.GREY, align="center")
            font.draw(ui, left, (left_x, y), pal.WHITE, align="center")
            font.draw(ui, right, (right_x, y), pal.WHITE, align="center")
            y += 18
        self.menu.draw(ui, font, UI_WIDTH // 2, 266, self.tick, gap=24)
