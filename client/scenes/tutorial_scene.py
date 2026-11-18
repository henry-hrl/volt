"""Tutorial: Ein kleiner Übungskampf, der die Steuerung Schritt für Schritt vorstellt.

Volt ist hier nur eine Trainingspuppe, die genau das tut, was der aktuelle Schritt braucht
(stehen, sich ducken, Jabs schlagen). Jeder Schritt hat eine kleine Aufgabe – erst wenn sie
geschafft ist, geht es weiter. Niemand kann K.O. gehen, die Rundenuhr steht still.

Das Tutorial startet beim allerersten Spielstart von selbst und lässt sich jederzeit mit ESC
(oder dem Knopf) überspringen. Im Titelmenü kann man es unter TUTORIAL wiederholen.
Die angezeigten Tasten kommen aus den eigenen Einstellungen (Tastenbelegung).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import pygame

from client import audio
from client.render import palette as pal
from client.render.effects import Effects
from client.render.hud import UI_WIDTH, Hud, panel
from client.scenes.base import Menu, Scene, draw_button
from client.scenes.fight_scene import FIGHT_BANNER_TICKS, FightScene, build_key_map, play_sounds
from client.input_handler import PlayerInput
from client.settings import key_label
from shared import config, player_colors
from shared.actions import Action
from shared.engine import Engine, EventKind

CONTINUE_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)   # nicht J/Leertaste: das sind Kampftasten
DONE_TICKS = 70           # so lange steht "GUT GEMACHT!", bevor der nächste Schritt kommt
DUMMY_JAB_EVERY = 75      # so oft schlägt die Trainingspuppe (in Ticks)


def key(control: str) -> str:
    """Taste aus der eigenen Tastenbelegung, z. B. "D" oder "LEERTASTE"."""
    return key_label(config.CONTROLS.get(control, "?"))


@dataclass
class Step:
    title: str
    lines: tuple[str, ...]
    goal: str = "enter"        # enter | near | hit | dodge | block
    count: int = 1             # wie oft das Ziel erreicht werden muss
    action: Action | None = None  # bei "hit": mit welchem Schlag
    dummy: str = "stand"       # stand | duck | jab


def build_steps() -> list[Step]:
    return [
        Step("WILLKOMMEN IM RING!",
             ("IN EIN PAAR KURZEN SCHRITTEN LERNST DU DIE STEUERUNG.",
              "VOLT IST HEUTE NUR DEINE TRAININGSPUPPE.",
              "ENTER: LOS GEHT'S")),
        Step("BEWEGEN",
             (f"{key('STEP_FORWARD')}: SCHRITT NACH VORNE   {key('STEP_BACK')}: SCHRITT ZURÜCK",
              "GEH NAH ZU VOLT HIN!"), goal="near"),
        Step("JAB",
             (f"{key('JAB')}: JAB - SCHNELL, ABER SCHWACH.",
              "TRIFF VOLT 3-MAL MIT DEM JAB!"), goal="hit", count=3, action=Action.JAB),
        Step("HAKEN",
             (f"{key('HOOK')}: HAKEN - LANGSAMER, MACHT MEHR SCHADEN.",
              "TRIFF VOLT 2-MAL MIT DEM HAKEN!"), goal="hit", count=2, action=Action.HOOK),
        Step("UPPERCUT",
             (f"{key('UPPERCUT')}: UPPERCUT - SEHR STARK, ABER KURZE REICHWEITE.",
              "VOLT DUCKT SICH: JAB UND HAKEN GEHEN DRÜBER WEG,",
              "DER UPPERCUT TRIFFT GEDUCKTE SOGAR DOPPELT. TRIFF IHN!"),
             goal="hit", count=1, action=Action.UPPERCUT, dummy="duck"),
        Step("DUCKEN",
             ("VOLT SCHLÄGT JETZT JABS.",
              f"HALTE {key('DUCK')} GEDRÜCKT, DANN GEHEN SIE ÜBER DICH WEG.",
              "WEICHE 2-MAL AUS!"), goal="dodge", count=2, dummy="jab"),
        Step("BLOCKEN",
             (f"HALTE {key('BLOCK')} GEDRÜCKT, UM SCHLÄGE ABZUWEHREN.",
              "BLOCKEN KOSTET AUSDAUER (DER GELBE BALKEN OBEN).",
              "BLOCKE 2 SCHLÄGE!"), goal="block", count=2, dummy="jab"),
        Step("FAST GESCHAFFT!",
             ("JEDER SCHLAG KOSTET AUSDAUER. IST SIE LEER, BIST DU ERSCHÖPFT.",
              f"{config.ROUNDS} RUNDEN MIT JE {config.ROUND_SECONDS} SEKUNDEN. BEI 0 LEBEN IST K.O.,",
              "SONST GEWINNT, WER MEHR SCHADEN GEMACHT HAT.",
              f"{key('PAUSE')}: PAUSE   {key('MUTE')}: TON AUS   F11: VOLLBILD",
              "ENTER: TUTORIAL BEENDEN")),
    ]


class TutorialScene(FightScene):
    """Übungskampf mit Anleitung. Bewusst ohne FightScene.__init__ (keine KI nötig)."""

    debug_available = False
    mouse_enabled = True          # Knöpfe "Überspringen" / "Weiter" anklickbar

    def __init__(self, app):
        Scene.__init__(self, app)
        mine = player_colors.pick(random.Random(), {player_colors.AI_DEFAULT})
        self.skins = (player_colors.skin_name("player", mine), player_colors.skin_name("ai", player_colors.AI_DEFAULT))
        self.colors = (player_colors.rgb(mine), player_colors.rgb(player_colors.AI_DEFAULT))
        self.key_map = build_key_map()
        self.show_states = False
        self.paused = False
        self.pause_menu = Menu([("WEITER", "resume")])
        self.engine = Engine(intro_ticks=0, break_ticks=0)
        self.player_input = PlayerInput()
        self.effects = Effects()
        self.hud = Hud(app.font)
        self.fight_banner = FIGHT_BANNER_TICKS
        self.end_timer = 0
        self.left_bot = None
        self.steps = build_steps()
        self.index = 0
        self.progress = 0          # wie oft das Ziel des Schritts schon erreicht wurde
        self.done_ticks = 0        # > 0: "GUT GEMACHT!" wird angezeigt
        self.jab_timer = 0         # zählt bis zum nächsten Jab der Trainingspuppe

    @property
    def step(self) -> Step:
        return self.steps[self.index]

    @property
    def names(self) -> tuple[str, str]:
        return "DU", config.AI_NAME.upper()

    @property
    def status_text(self) -> str:
        return "TUTORIAL"

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.finish()                         # überspringen
            return
        if event.type == pygame.KEYDOWN and event.key in CONTINUE_KEYS:
            if self.step.goal == "enter" and not self.done_ticks:
                audio.play("menu_select")
                self._next_step()
            return
        if event.type not in (pygame.KEYDOWN, pygame.KEYUP):
            return
        control = self.key_map.get(event.key)
        if control not in Action.__members__:
            return
        if event.type == pygame.KEYUP:
            self.player_input.release(Action[control])
        else:
            self.player_input.press(Action[control])

    def finish(self) -> None:
        """Tutorial vorbei (geschafft oder übersprungen): merken und zum Titel."""
        from client.scenes.menus import TitleScene
        settings = self.app.settings
        settings.tutorial_done = True
        settings.save()
        self.next_scene = TitleScene(self.app)

    def _next_step(self) -> None:
        if self.index == len(self.steps) - 1:
            self.finish()
            return
        self.index += 1
        self.progress = 0
        self.player_input.clear()

    # -------------------------------------------------------------- Logik
    def update(self) -> None:
        Scene.update(self)
        self.effects.update()
        self.hud.update(self.engine)
        self.fight_banner = max(0, self.fight_banner - 1)
        if self.done_ticks:
            self.done_ticks -= 1
            if self.done_ticks == 0:
                self._next_step()
        if self.effects.hitstop == 0:
            self._step_engine()

    def _step_engine(self) -> None:
        engine = self.engine
        left = self.player_input.next_action(engine.fighters[0].can_act)
        events = engine.step(left, self.dummy_action())
        self.effects.on_events(events, engine)
        play_sounds(events)
        self._check_goal(events)
        # Übung: niemand geht K.O., die Uhr steht still, Ausdauer der Puppe bleibt voll
        engine.round_ticks_left = config.ROUND_SECONDS * config.TICKS_PER_SECOND
        for fighter in engine.fighters:
            if fighter.hp < config.MAX_HP * 0.4:
                fighter.hp = config.MAX_HP
        engine.fighters[1].stamina = config.MAX_STAMINA
        engine.fighters[0].stamina = max(engine.fighters[0].stamina, config.MAX_STAMINA * 0.3)

    def dummy_action(self) -> Action:
        """Was die Trainingspuppe in diesem Schritt tut."""
        engine, mode = self.engine, self.step.dummy
        dummy = engine.fighters[1]
        if mode == "duck":
            return Action.DUCK
        if mode == "jab":
            self.jab_timer += 1
            if engine.distance > 40:
                return Action.STEP_FORWARD
            if self.jab_timer >= DUMMY_JAB_EVERY and dummy.can_act:
                self.jab_timer = 0
                return Action.JAB
        return Action.NONE

    def _check_goal(self, events) -> None:
        step = self.step
        if self.done_ticks or step.goal == "enter":
            return
        if step.goal == "near":
            reached = self.engine.distance <= 52
            self.progress = int(reached)
        else:
            for event in events:
                if step.goal == "hit" and event.kind is EventKind.HIT and event.attacker == 0 \
                        and event.action is step.action:
                    self.progress += 1
                elif step.goal == "dodge" and event.kind is EventKind.DODGE and event.defender == 0:
                    self.progress += 1
                elif step.goal == "block" and event.kind is EventKind.BLOCK and event.defender == 0:
                    self.progress += 1
        if self.progress >= step.count:
            self.progress = step.count
            self.done_ticks = DONE_TICKS
            audio.play("menu_select")

    # ---------------------------------------------------------- Zeichnen
    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        self.hud.draw(ui, self.engine, self.names, self.status_text, self.tick, self.colors)
        self.effects.draw_ui(ui, font)
        step = self.step
        height = 34 + 13 * len(step.lines) + (14 if step.count > 1 or step.goal != "enter" else 0)
        box = pygame.Rect(UI_WIDTH // 2 - 230, 76, 460, height)
        panel(ui, box)
        font.draw(ui, f"TUTORIAL {self.index + 1}/{len(self.steps)}", (box.left + 12, box.top + 9), pal.GREY)
        font.draw(ui, step.title, (box.centerx, box.top + 7), pal.YELLOW, scale=2, align="center")
        for i, line in enumerate(step.lines):
            font.draw(ui, line, (box.centerx, box.top + 28 + i * 13), pal.WHITE, align="center")
        if self.done_ticks:
            font.draw(ui, "GUT GEMACHT!", (box.centerx, box.bottom - 15), pal.GREEN, align="center")
        elif step.goal != "enter":
            font.draw(ui, f"GESCHAFFT: {self.progress}/{step.count}", (box.centerx, box.bottom - 15),
                      pal.ORANGE, align="center")
        if step.goal == "enter":
            label = "BEENDEN" if self.index == len(self.steps) - 1 else "WEITER"
            draw_button(ui, font, (box.centerx - 60, box.bottom + 6, 120, 18), f"{label} (ENTER)")
        draw_button(ui, font, (8, ui.get_height() - 26, 164, 18), "ÜBERSPRINGEN (ESC)",
                    keys=(pygame.K_ESCAPE,), border=2)
