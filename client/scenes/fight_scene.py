"""Die Kampf-Szene: verbindet Tastatur, Gegner, Engine, Effekte und Darstellung.

Wichtig: Diese Szene enthält KEINE Kampfregeln. Sie sammelt nur die Eingaben,
gibt sie an die Engine weiter und zeichnet anschließend den Zustand der Engine.
"""

from __future__ import annotations

import pygame

from ai.replay import Recorder
from ai.scripted_bots import ScriptedBot
from client import audio
from client.input_handler import PlayerInput
from client.net import AIController
from client.render import palette as pal
from client.fsm_view import FsmView
from client.render.effects import Effects
from client.render.hud import UI_WIDTH, Hud, dim, panel
from client.render.ring import FLOOR_Y
from client.scenes.base import MENU_BACK, Menu, Scene
from shared import config
from shared.actions import Action
from shared.engine import Engine, EventKind, MatchPhase
from shared.fighter import Phase

FIGHT_BANNER_TICKS = 45      # So lange steht "FIGHT!" nach Rundenbeginn im Bild
POINTS_RESULT_DELAY = 120    # Wartezeit bis zum Ergebnis bei Punktentscheidung
SKINS = ("player", "ai")


def build_key_map() -> dict[int, str]:
    """Wandelt config.CONTROLS (Tastennamen) in pygame-Tastencodes um."""
    return {pygame.key.key_code(name): control for control, name in config.CONTROLS.items()}


def play_sounds(events) -> None:
    """Ordnet den Ereignissen der Engine die passenden Chiptune-Klänge zu."""
    for event in events:
        if event.kind is EventKind.HIT:
            if event.counter:
                audio.play("counter")
            else:
                audio.play("hit_light" if event.action is Action.JAB else "hit_heavy")
        elif event.kind is EventKind.KO:
            audio.play("ko")
            audio.play("crowd")
        else:
            name = {EventKind.BLOCK: "block", EventKind.DODGE: "dodge",
                    EventKind.ATTACK_START: "swing", EventKind.ROUND_START: "bell",
                    EventKind.GUARD_BREAK: "block",
                    EventKind.ROUND_END: "bell_end"}.get(event.kind)
            if name:
                audio.play(name)


class FightScene(Scene):
    skins = SKINS             # welche Boxer links/rechts gezeichnet werden
    debug_available = True    # DEBUG-Ansicht gibt es nur gegen die KI

    def __init__(self, app, left_bot: ScriptedBot | None = None):
        super().__init__(app)
        self.left_bot = left_bot          # Nur im Smoke-Test: Bot statt Spieler
        # Zufällige Farbe für Handschuhe und Namen (nie Volts Gelb)
        import random
        from shared import player_colors
        mine = player_colors.pick(random.Random(), {player_colors.AI_DEFAULT})
        mine, volt = player_colors.resolve(mine, player_colors.AI_DEFAULT)
        self.skins = (player_colors.skin_name("player", mine), player_colors.skin_name("ai", volt))
        self.colors = (player_colors.rgb(mine), player_colors.rgb(volt))
        self.key_map = build_key_map()
        self.show_states = config.DEBUG_AT_START  # F1: DEBUG-Ansicht ein/aus
        self.fsm_view = FsmView(app.font)
        self.paused = False
        self.pause_menu = Menu([("WEITER", "resume"), ("AUFGEBEN", "give_up"),
                                ("SPIEL BEENDEN", "quit")])
        self.engine = Engine()
        # Die KI: über den KI-Server, oder offline im Spiel, falls der Server nicht läuft.
        self.ai = AIController(app.difficulty, use_server=app.use_server)
        self.match_finished = False
        self.recorder = Recorder()        # Tastendrücke beider Boxer (fürs Champion-Training)
        self.player_input = PlayerInput()
        self.effects = Effects()
        self.hud = Hud(app.font)
        self.fight_banner = 0
        self.end_timer = 0

    @property
    def mouse_enabled(self) -> bool:
        """Im laufenden Kampf stört die Maus nur – im Pausenmenü (oder bei Meldungen) geht sie."""
        return self.paused or bool(getattr(self, "notice", ""))

    @property
    def names(self) -> tuple[str, str]:
        left = "BOT" if self.left_bot else config.PLAYER_NAME.upper()
        return left, config.AI_NAME.upper()

    @property
    def status_text(self) -> str:
        """Zeile unten rechts im HUD."""
        # "IM SPIEL" = Volt rechnet direkt im Spiel (normal); "KI-SERVER" = lokaler KI-Server
        return "KI: " + {"SERVER": "KI-SERVER", "OFFLINE": "IM SPIEL", "VERBINDE": "VERBINDE ..."}.get(
            self.ai.mode, self.ai.mode)

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type not in (pygame.KEYDOWN, pygame.KEYUP):
            return
        control = self.key_map.get(event.key)
        if event.type == pygame.KEYUP:
            if control in Action.__members__:
                self.player_input.release(Action[control])
            return
        if self.paused:
            self._handle_pause_key(event.key)
        elif control == "PAUSE":
            self._set_paused(True)
        elif control == "DEBUG":
            self.show_states = not self.show_states
        elif control in Action.__members__:
            self.player_input.press(Action[control])

    def _set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.pause_menu.selected = 0
        self.player_input.clear()

    def _handle_pause_key(self, key: int) -> None:
        choice = self.pause_menu.handle_key(key)
        if choice == "resume" or key in MENU_BACK:
            self._set_paused(False)
        elif choice == "give_up":
            from client.scenes.menus import TitleScene
            self.ai.close()
            self.next_scene = TitleScene(self.app)
        elif choice == "quit":
            self.quit_requested = True

    # -------------------------------------------------------------- Logik
    def update(self) -> None:
        super().update()
        if self.paused:
            return
        self.effects.update()
        self.fsm_view.update(self.ai.info)
        self.hud.update(self.engine)
        self.fight_banner = max(0, self.fight_banner - 1)
        if self.engine.is_over:
            self._finish_match()
            self._count_down_to_result()
        elif self.effects.hitstop == 0:   # Hitstop: Engine kurz anhalten
            self._step_engine()

    def _step_engine(self) -> None:
        engine = self.engine
        if self.left_bot is not None:
            left_action = self.left_bot.choose_action(engine, 0)
        else:
            left_action = self.player_input.next_action(engine.fighters[0].can_act)
        right_action = self.ai.choose_action(engine, 1)
        self.recorder.add(left_action, right_action)
        events = engine.step(left_action, right_action)
        self.ai.on_events(events, engine)
        if self.left_bot is not None:
            self.left_bot.on_events(events, engine)
        self.effects.on_events(events, engine)
        play_sounds(events)
        if any(e.kind is EventKind.ROUND_START for e in events):
            self.fight_banner = FIGHT_BANNER_TICKS

    def _finish_match(self) -> None:
        """Kampf vorbei: KI bewertet ihre letzte Entscheidung, Lernstand wird gespeichert."""
        if self.match_finished:
            return
        self.match_finished = True
        self.ai.end_match(self.engine, save=not self.app.smoke)  # Smoke-Test speichert nichts
        if getattr(self.app, "share_matches", False) and self.app.settings.share_fights \
                and self.left_bot is None:
            # Den Kampf an den Mehrspieler-Server schicken: Dort lernt der Champion daraus.
            from client.champion_sync import share_match
            share_match(self.recorder.record(self.engine, f"ki:{self.app.difficulty}"))

    def _count_down_to_result(self) -> None:
        self.end_timer += 1
        delay = config.KO_SCENE_DELAY_TICKS if self.engine.result_reason != "PUNKTE" \
            else POINTS_RESULT_DELAY
        if self.end_timer >= delay:
            from client.scenes.result_scene import ResultScene
            self.app.last_engine = self.engine
            self.next_scene = ResultScene(self.app, self.engine, self.names, self.skins, self.colors)

    # ---------------------------------------------------------- Zeichnen
    def draw_screen(self, screen: pygame.Surface) -> None:
        """DEBUG-Ansicht in voller Auflösung, damit sie auch verkleinert lesbar bleibt."""
        if self.show_states and not self.paused:
            self.fsm_view.draw_scaled(screen, self.ai.info, self.engine, self.names, config.DEBUG_SIZE)

    def world_offset(self) -> tuple[int, int]:
        return self.effects.shake_offset()

    def draw_world(self, world: pygame.Surface) -> None:
        app, engine = self.app, self.engine
        app.ring.draw_background(world, self.tick, self.effects.excitement)
        for fighter in engine.fighters:
            app.ring.draw_shadow(world, fighter.x)
        # Wer gerade zuschlägt, wird zuletzt (also vorne) gezeichnet.
        order = sorted(engine.fighters, key=lambda f: f.phase in (Phase.ACTIVE, Phase.RECOVERY))
        for fighter in order:
            app.sprites.draw_fighter(world, self.skins[fighter.index], fighter.state, fighter.x, FLOOR_Y,
                                     fighter.facing, engine.tick_count + fighter.index * 12,
                                     flash=self.effects.is_flashing(fighter.index))
        self.effects.draw_world(world)
        app.ring.draw_foreground(world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        self.hud.draw(ui, self.engine, self.names, self.status_text, self.tick, self.colors)
        if self.debug_available and not self.show_states:
            key = config.CONTROLS.get("DEBUG", "f1").upper()
            self.app.font.draw(ui, f"{key}: DEBUG", (8, ui.get_height() - 12), pal.GREY)
        self.effects.draw_ui(ui, font)
        self._draw_banner(ui)
        if self.paused:
            self._draw_pause_menu(ui)

    def _draw_pause_menu(self, ui: pygame.Surface, title: str = "PAUSE") -> None:
        dim(ui)
        self.hud.banner(ui, title, pal.WHITE, scale=5, y=80)
        height = 14 + 22 * len(self.pause_menu.items)
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 110, 140, 220, height))
        self.pause_menu.draw(ui, self.app.font, UI_WIDTH // 2, 152, self.tick)

    def _draw_banner(self, ui: pygame.Surface) -> None:
        engine = self.engine
        if engine.phase is MatchPhase.INTRO:
            text = "LETZTE RUNDE" if engine.round == config.ROUNDS else f"RUNDE {engine.round}"
            self.hud.banner(ui, text, pal.WHITE, scale=5)
        elif engine.phase is MatchPhase.ROUND_BREAK:
            left, right = (f.stats.punches_landed for f in engine.fighters)
            self.hud.banner(ui, "PAUSE", pal.WHITE, scale=5,
                            sub=f"RUNDE {engine.round} VORBEI   TREFFER {left} : {right}")
        elif engine.is_over:
            if engine.result_reason == "PUNKTE":
                self.hud.banner(ui, "ENDE!", pal.YELLOW, sub="ENTSCHEIDUNG NACH PUNKTEN")
            else:
                color = pal.RED if (self.tick // 6) % 2 else pal.YELLOW
                self.hud.banner(ui, "K.O.!", color, scale=10, y=90)
        elif self.fight_banner:
            self.hud.banner(ui, "FIGHT!", pal.YELLOW, scale=7)


def make_smoke_scene(app) -> FightScene:
    """Smoke-Test: zwei Bots boxen gegeneinander, niemand muss Tasten drücken."""
    from ai.scripted_bots import AggressiveBot
    app.difficulty = "champion"
    return FightScene(app, left_bot=AggressiveBot(seed=1))
