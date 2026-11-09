"""Menü-Szenen: Titel, Schwierigkeitswahl, Steuerung und KI-Statistik."""

from __future__ import annotations

import pygame

from client.render import palette as pal
from client.render.hud import UI_HEIGHT, UI_WIDTH, dim, panel
from client.render.ring import FLOOR_Y
from client.scenes.base import MENU_BACK, MENU_CONFIRM, Menu, Scene
from shared import config
from shared.fighter import FighterState


MENU_BOXER_X = (66, 254)  # Boxer stehen in Menüs am Rand, damit die Mitte frei bleibt


def draw_arena(scene: Scene, world: pygame.Surface, boxers: bool = True) -> None:
    """Ring als Kulisse für die Menüs, mit zwei wippenden Boxern."""
    app = scene.app
    app.ring.draw_background(world, scene.tick, excitement=0.15, logo=False)
    if boxers:
        for x, skin, facing in ((MENU_BOXER_X[0], "player", 1), (MENU_BOXER_X[1], "ai", -1)):
            app.ring.draw_shadow(world, x)
            app.sprites.draw_fighter(world, skin, FighterState.IDLE, x, FLOOR_Y, facing,
                                     scene.tick + (0 if facing > 0 else 12))
    app.ring.draw_foreground(world)


# ---------------------------------------------------------------------------
class TitleScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.menu = Menu([("KAMPF STARTEN", "fight"), ("KI-STATISTIK", "stats"),
                          ("STEUERUNG", "controls"), ("BEENDEN", "quit")])

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "fight":
            self.next_scene = DifficultyScene(self.app)
        elif choice == "stats":
            self.next_scene = StatsScene(self.app)
        elif choice == "controls":
            self.next_scene = ControlsScene(self.app)
        elif choice == "quit" or event.key == pygame.K_ESCAPE:
            self.quit_requested = True

    def draw_world(self, world: pygame.Surface) -> None:
        draw_arena(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        bob = 2 if (self.tick // 30) % 2 else 0
        font.draw(ui, "KI IM RING", (UI_WIDTH // 2 + 4, 26 + bob + 4), pal.DARK_RED, scale=8,
                  align="center", shadow=None)
        font.draw(ui, "KI IM RING", (UI_WIDTH // 2, 26 + bob), pal.YELLOW, scale=8, align="center")
        font.draw(ui, "EIN BOXSPIEL GEGEN EINE LERNENDE KI", (UI_WIDTH // 2, 96), pal.WHITE,
                  align="center")
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 110, 124, 220, 104))
        self.menu.draw(ui, font, UI_WIDTH // 2, 136, self.tick)
        font.draw(ui, "W/S: AUSWÄHLEN   ENTER: BESTÄTIGEN", (UI_WIDTH // 2, 240),
                  pal.WHITE, align="center")
        font.draw(ui, "INFORMATIK-PROJEKT 2026", (UI_WIDTH // 2, UI_HEIGHT - 20), pal.GREY,
                  align="center")


# ---------------------------------------------------------------------------
def trained_matches(difficulty: str) -> int:
    """Liest aus der Modelldatei, wie viele Kämpfe diese KI schon gelernt hat."""
    import json
    from ai.q_agent import model_path
    try:
        return json.loads(model_path(difficulty).read_text(encoding="utf-8")).get("episodes", 0)
    except (OSError, ValueError):
        return 0


class DifficultyScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        items = [(d["label"].upper(), key) for key, d in config.DIFFICULTIES.items()]
        self.menu = Menu(items + [("ZURÜCK", "back")])
        keys = [key for _, key in items]
        if app.difficulty in keys:
            self.menu.selected = keys.index(app.difficulty)
        self.trained_matches = {key: trained_matches(key) for key in keys}

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "back" or event.key in MENU_BACK:
            self.next_scene = TitleScene(self.app)
        elif choice is not None:
            from client.scenes.fight_scene import FightScene
            self.app.difficulty = choice
            self.next_scene = FightScene(self.app)

    def draw_world(self, world: pygame.Surface) -> None:
        draw_arena(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        font.draw(ui, "GEGNER WÄHLEN", (UI_WIDTH // 2, 24), pal.YELLOW, scale=4, align="center")
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 130, 76, 260, 150))
        self.menu.draw(ui, font, UI_WIDTH // 2, 90, self.tick, gap=26)
        key = self.menu.selected_key
        if key in config.DIFFICULTIES:
            info = config.DIFFICULTIES[key]
            font.draw(ui, f"{config.AI_NAME}: {info['description']}", (UI_WIDTH // 2, 240),
                      pal.WHITE, align="center")
            matches = self.trained_matches[key]
            text = f"TRAININGSKÄMPFE: {matches}" if matches else "MODELL NOCH UNTRAINIERT"
            font.draw(ui, text, (UI_WIDTH // 2, 254), pal.GREY, align="center")


# ---------------------------------------------------------------------------
CONTROL_LABELS = {
    "STEP_BACK": "SCHRITT ZURÜCK",
    "STEP_FORWARD": "SCHRITT VOR",
    "JAB": "JAB (SCHNELL, SCHWACH)",
    "HOOK": "HAKEN (MITTEL)",
    "UPPERCUT": "UPPERCUT (LANGSAM, STARK)",
    "DUCK": "DUCKEN (HALTEN)",
    "BLOCK": "BLOCKEN (HALTEN)",
    "FSM_VIEW": "KI-AUTOMAT EIN/AUS",
    "PAUSE": "PAUSE",
}
KEY_LABELS = {"space": "LEERTASTE", "escape": "ESC"}


class _InfoScene(Scene):
    """Bildschirm mit Text, den man mit Enter oder Esc verlässt."""

    title = ""

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and (event.key in MENU_BACK or event.key in MENU_CONFIRM):
            self.next_scene = TitleScene(self.app)

    def draw_world(self, world: pygame.Surface) -> None:
        draw_arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        dim(ui, 120)
        self.app.font.draw(ui, self.title, (UI_WIDTH // 2, 18), pal.YELLOW, scale=4, align="center")
        panel(ui, pygame.Rect(40, 64, UI_WIDTH - 80, 250))
        self.draw_content(ui)
        self.app.font.draw(ui, "ENTER/ESC: ZURÜCK", (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE,
                           align="center")

    def draw_content(self, ui: pygame.Surface) -> None:
        raise NotImplementedError


class ControlsScene(_InfoScene):
    title = "STEUERUNG"

    def draw_content(self, ui: pygame.Surface) -> None:
        font = self.app.font
        y = 80
        for control, key_name in config.CONTROLS.items():
            key_text = KEY_LABELS.get(key_name, key_name.upper())
            font.draw(ui, key_text, (210, y), pal.YELLOW, scale=2, align="right")
            font.draw(ui, CONTROL_LABELS.get(control, control), (230, y + 4), pal.WHITE)
            y += 22
        font.draw(ui, "F11: VOLLBILD", (UI_WIDTH // 2, y + 8), pal.GREY, align="center")


class StatsScene(_InfoScene):
    title = "KI-STATISTIK"

    def draw_content(self, ui: pygame.Surface) -> None:
        font = self.app.font
        lines = [
            ("NOCH KEINE TRAININGSDATEN.", pal.WHITE),
            ("", pal.WHITE),
            ("HIER ERSCHEINEN SPÄTER:", pal.GREY),
            ("- DIE LERNKURVE DER KI", pal.WHITE),
            ("- ANZAHL DER TRAININGSKÄMPFE", pal.WHITE),
            ("- SIEGQUOTE PRO SCHWIERIGKEITSSTUFE", pal.WHITE),
            ("", pal.WHITE),
            ("(KOMMT IN MEILENSTEIN 4 UND 5)", pal.SLATE),
        ]
        for i, (text, color) in enumerate(lines):
            font.draw(ui, text, (UI_WIDTH // 2, 90 + i * 22), color, scale=1 if i else 2,
                      align="center")
