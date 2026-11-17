"""KI-Statistik: Lernkurve aus dem Training und Kennzahlen der KI.

Links zwei Diagramme (Siegquote und Belohnung über die Trainingskämpfe),
rechts die wichtigsten Zahlen: Modelle, Test gegen die Bots, Kämpfe gegen Menschen
und was die KI über den Spieler gelernt hat.
"""

from __future__ import annotations

import pygame

from client import stats_data
from client.render import palette as pal
from client.render.charts import draw_line_chart
from client.render.hud import UI_HEIGHT, UI_WIDTH, dim, panel
from client.scenes.base import MENU_BACK, MENU_CONFIRM, Scene
from shared import config
from shared.actions import ACTION_LABELS
from shared.statistics import rolling_mean

WINDOW = 100  # gleitender Durchschnitt über 100 Kämpfe
CHART_PANEL = pygame.Rect(8, 54, 376, 266)
WIN_CHART = pygame.Rect(16, 72, 360, 90)
REWARD_CHART = pygame.Rect(16, 188, 360, 90)
INFO_PANEL = pygame.Rect(392, 40, 236, 280)


class StatsScene(Scene):
    music = "menu"
    def __init__(self, app):
        super().__init__(app)
        # Alles einmal beim Öffnen laden (nicht in jedem Bild)
        self.stufen = list(config.DIFFICULTIES)
        self.stufe = "champion"
        self.live = stats_data.load_live_stats()
        self.models = stats_data.model_overview()
        self.favourite = stats_data.favourite_player_action()
        self._load_stufe()

    def _load_stufe(self) -> None:
        """Lernkurve und Testergebnis der gewählten Stufe laden."""
        self.log = stats_data.load_training_log(self.stufe)
        self.win_curve = [w * 100 for w in rolling_mean(self.log.wins, WINDOW)]
        self.reward_curve = rolling_mean(self.log.rewards, WINDOW)
        self.summary = stats_data.load_summary(self.stufe)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            step = -1 if event.key in (pygame.K_LEFT, pygame.K_a) else 1
            index = (self.stufen.index(self.stufe) + step) % len(self.stufen)
            self.stufe = self.stufen[index]
            self._load_stufe()
            from client import audio
            audio.play("menu_move")
        elif event.key in MENU_BACK or event.key in MENU_CONFIRM:
            from client.scenes.menus import TitleScene
            self.next_scene = TitleScene(self.app)

    def draw_world(self, world: pygame.Surface) -> None:
        from client.scenes.menus import draw_arena
        draw_arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 190)
        font.draw(ui, "KI-STATISTIK", (UI_WIDTH // 2, 8), pal.YELLOW, scale=4, align="center")
        label = config.DIFFICULTIES[self.stufe]["label"].upper()
        stufe = font.draw(ui, f"< STUFE: {label} >", (CHART_PANEL.centerx, 42), pal.WHITE, align="center")
        from client import mouse
        from client.scenes.base import draw_back_button
        half = stufe.width // 2 + 10
        mouse.add((stufe.centerx - half, stufe.top - 4, half, stufe.height + 8), keys=(pygame.K_LEFT,))
        mouse.add((stufe.centerx, stufe.top - 4, half, stufe.height + 8), keys=(pygame.K_RIGHT,))
        draw_back_button(ui, font)
        panel(ui, CHART_PANEL, border=pal.SLATE)
        if self.log.empty:
            font.draw(ui, "NOCH KEIN TRAINING:", (WIN_CHART.left, 90), pal.WHITE, scale=2)
            font.draw(ui, "TRAIN.BAT STARTEN, DANN ERSCHEINT HIER", (WIN_CHART.left, 120), pal.GREY)
            font.draw(ui, "DIE LERNKURVE DER KI.", (WIN_CHART.left, 132), pal.GREY)
        else:
            self._draw_charts(ui)
        self._draw_facts(ui)
        font.draw(ui, "A/D: STUFE WECHSELN   ENTER/ESC: ZURÜCK", (UI_WIDTH // 2, UI_HEIGHT - 14),
                  pal.WHITE, align="center")

    def _draw_charts(self, ui: pygame.Surface) -> None:
        font = self.app.font
        rewards = self.reward_curve
        low = min(0.0, min(rewards))
        high = max(10.0, max(rewards))
        step = 50 if high - low > 100 else 25
        ticks = [v for v in range(int(low // step * step), int(high) + step, step) if low <= v <= high]
        draw_line_chart(ui, font, WIN_CHART, self.log.episodes, self.win_curve, (0, 100), pal.YELLOW,
                        f"SIEGQUOTE IM TRAINING (SCHNITT {WINDOW} KÄMPFE)", [0, 50, 100],
                        self.log.phases, y_suffix="%", show_x_axis=False)
        draw_line_chart(ui, font, REWARD_CHART, self.log.episodes, rewards, (low, high), pal.GREEN,
                        "BELOHNUNG PRO KAMPF (SCHNITT)", ticks, self.log.phases, phase_labels=True)

    def _draw_facts(self, ui: pygame.Surface) -> None:
        font = self.app.font
        panel(ui, INFO_PANEL, border=pal.SLATE)
        x, right = INFO_PANEL.left + 8, INFO_PANEL.right - 8
        y = INFO_PANEL.top + 8

        def heading(text):
            nonlocal y
            font.draw(ui, text, (x, y), pal.YELLOW)
            y += 12

        def row(label, value, color=pal.WHITE):
            nonlocal y
            font.draw(ui, label, (x, y), pal.GREY)
            font.draw(ui, value, (right, y), color, align="right")
            y += 10

        heading("MODELLE (TRAININGSKÄMPFE)")
        for key, (episodes, states) in self.models.items():
            row(config.DIFFICULTIES[key]["label"].upper(), f"{episodes}" if episodes else "FEHLT")
        champion_states = self.models.get("champion", (0, 0))[1]
        row("ZUSTÄNDE (CHAMPION)", str(champion_states))
        y += 6

        heading(f"TEST OHNE ZUFALL ({config.DIFFICULTIES[self.stufe]['label'].upper()})")
        evaluation = self.summary.get("siegquote_gegen_bots", {})
        if evaluation:
            for bot, rate in evaluation.items():
                row(f"GEGEN {bot.upper()}-BOT", f"{rate:.0%}", _rate_color(rate))
        else:
            row("NOCH KEIN TEST", "-")
        y += 6

        heading("KÄMPFE GEGEN MENSCHEN")
        live = self.live
        row("KÄMPFE", str(live.matches))
        if live.matches:
            row("KI GEWINNT", f"{live.ai_win_rate:.0%}", _rate_color(live.ai_win_rate))
            row("MENSCH GEWINNT", f"{live.player_wins / live.matches:.0%}")
        y += 6

        heading("WAS VOLT ÜBER DICH WEISS")
        action, share = self.favourite
        if action is None:
            font.draw(ui, "NOCH NICHTS - ERST BOXEN!", (x, y), pal.GREY)
        else:
            row("LIEBLINGSAKTION", f"{ACTION_LABELS[action]} ({share:.0%})")


def _rate_color(rate: float):
    return pal.GREEN if rate >= 0.6 else pal.YELLOW if rate >= 0.3 else pal.RED
