"""Die Kampf-Szene: verbindet Tastatur, Gegner (Bot), Engine und Darstellung.

Wichtig: Diese Szene enthält KEINE Kampfregeln. Sie sammelt nur die Eingaben,
gibt sie an die Engine weiter und zeichnet anschließend den Zustand der Engine.
"""

from __future__ import annotations

import pygame

from ai.scripted_bots import BOT_TYPES, AggressiveBot, ScriptedBot
from client.input_handler import PlayerInput
from client.render.hud import Hud
from client.render.placeholder import draw_world
from client.scenes.base import Scene
from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind, MatchPhase

FIGHT_BANNER_TICKS = 45  # So lange steht "FIGHT!" nach Rundenbeginn im Bild


def build_key_map() -> dict[int, str]:
    """Wandelt config.CONTROLS (Tastennamen) in pygame-Tastencodes um."""
    return {pygame.key.key_code(name): control for control, name in config.CONTROLS.items()}


class FightScene(Scene):
    def __init__(self, hud: Hud, bot_name: str = "aggressiv", left_bot: ScriptedBot | None = None):
        super().__init__()
        self.hud = hud
        self.bot_name = bot_name
        self.left_bot = left_bot          # Nur im Smoke-Test: Bot statt Spieler
        self.key_map = build_key_map()
        self.show_states = True           # F1: Automaten-Zustände ein/aus
        self.paused = False
        self.start_match()

    def start_match(self) -> None:
        self.engine = Engine()
        self.bot = BOT_TYPES[self.bot_name](seed=None)
        self.player_input = PlayerInput()
        self.fight_banner = 0
        self.last_events = []

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type not in (pygame.KEYDOWN, pygame.KEYUP):
            return
        control = self.key_map.get(event.key)
        if event.type == pygame.KEYUP:
            if control in Action.__members__:
                self.player_input.release(Action[control])
            return

        if control == "PAUSE":
            self._toggle_pause()
        elif control == "FSM_VIEW":
            self.show_states = not self.show_states
        elif self.paused and event.key == pygame.K_q:
            self.quit_requested = True
        elif self.engine.is_over:
            self._handle_result_keys(event.key)
        elif control in Action.__members__:
            self.player_input.press(Action[control])

    def _toggle_pause(self) -> None:
        self.paused = not self.paused
        self.player_input.clear()

    def _handle_result_keys(self, key: int) -> None:
        if key == pygame.K_RETURN:
            self.start_match()
        elif key == pygame.K_b:  # nächsten Bot-Typ wählen
            names = list(BOT_TYPES)
            self.bot_name = names[(names.index(self.bot_name) + 1) % len(names)]
            self.start_match()

    # -------------------------------------------------------------- Logik
    def update(self) -> None:
        if self.paused or self.engine.is_over:
            return
        player = self.engine.fighters[0]
        if self.left_bot is not None:
            left_action = self.left_bot.choose_action(self.engine, 0)
        else:
            left_action = self.player_input.next_action(player.can_act)
        right_action = self.bot.choose_action(self.engine, 1)
        self.last_events = self.engine.step(left_action, right_action)
        self.fight_banner = max(0, self.fight_banner - 1)
        if any(e.kind is EventKind.ROUND_START for e in self.last_events):
            self.fight_banner = FIGHT_BANNER_TICKS

    # ---------------------------------------------------------- Zeichnen
    @property
    def names(self) -> tuple[str, str]:
        left = f"Bot: {self.left_bot.name}" if self.left_bot else "Du"
        return left, f"Bot: {self.bot.name}"

    def draw_world(self, world: pygame.Surface) -> None:
        draw_world(world, self.engine)

    def draw_overlay(self, screen: pygame.Surface) -> None:
        self.hud.draw(screen, self.engine, self.names, "Bot (M1)")
        if self.show_states:
            self.hud.draw_fighter_states(screen, self.engine)
        self._draw_banner(screen)

    def _draw_banner(self, screen: pygame.Surface) -> None:
        engine = self.engine
        if self.paused:
            self.hud.dim_screen(screen)
            self.hud.draw_banner(screen, "PAUSE", "Esc: weiter   Q: beenden")
        elif engine.phase is MatchPhase.INTRO:
            self.hud.draw_banner(screen, f"RUNDE {engine.round}")
        elif engine.phase is MatchPhase.ROUND_BREAK:
            self.hud.draw_banner(screen, "PAUSE", f"Runde {engine.round} vorbei - kurz durchatmen")
        elif engine.is_over:
            self._draw_result(screen)
        elif self.fight_banner:
            self.hud.draw_banner(screen, "FIGHT!")

    def _draw_result(self, screen: pygame.Surface) -> None:
        engine = self.engine
        self.hud.dim_screen(screen)
        if engine.winner is None:
            title, sub = "UNENTSCHIEDEN", engine.result_reason
        else:
            title = "K.O.!" if engine.result_reason == "KO" else "ENTSCHEIDUNG"
            reason = "durch K.O." if engine.result_reason == "KO" else "nach Punkten"
            sub = f"Sieger {reason}: {self.names[engine.winner]}"
        self.hud.draw_banner(screen, title, sub)

        y = screen.get_height() // 2 + 40
        for fighter, name in zip(engine.fighters, self.names):
            s = fighter.stats
            line = (f"{name}: Treffer {s.punches_landed}/{s.punches_thrown} "
                    f"({s.accuracy:.0%})  Schaden {s.damage_dealt:.0f}  "
                    f"Blocks {s.blocks}  Ausgewichen {s.dodges}  Konter {s.counters}")
            self.hud.text(screen, line, self.hud.font_small, center=(screen.get_width() // 2, y))
            y += 30
        self.hud.text(screen, "Enter: Revanche   B: anderer Bot   Esc+Q: beenden",
                      self.hud.font_small, (150, 150, 160), center=(screen.get_width() // 2, y + 20))


def make_smoke_scene(hud: Hud) -> FightScene:
    """Smoke-Test: zwei Bots boxen gegeneinander, niemand muss Tasten drücken."""
    return FightScene(hud, bot_name="defensiv", left_bot=AggressiveBot(seed=1))
