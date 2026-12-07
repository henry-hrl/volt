"""Menü-Szenen: Titel und Schwierigkeitswahl (Statistik und Einstellungen haben eigene Dateien)."""

from __future__ import annotations

import pygame

from client import audio
from client.render import palette as pal
from client.render.hud import UI_HEIGHT, UI_WIDTH, dim, panel
from client.render.ring import FLOOR_Y
from client import mouse
from client.scenes.base import MENU_BACK, Menu, Scene
from shared import config
from shared.version import GAME_VERSION
from shared.fighter import FighterState


MENU_BOXER_X = (66, 254)  # Boxer stehen in Menüs am Rand, damit die Mitte frei bleibt


def draw_arena(scene: Scene, world: pygame.Surface, boxers: bool = True) -> None:
    """Ring als Kulisse für die Menüs, mit zwei wippenden Boxern."""
    app = scene.app
    app.ring.draw_background(world, scene.tick, excitement=0.15, logo=False)
    if boxers:
        from shared import player_colors
        mine, volt = player_colors.DEFAULT, player_colors.AI_DEFAULT
        left = player_colors.skin_name("player", mine, app.settings.worn_outfit())
        right = player_colors.skin_name("ai", volt)
        for x, skin, facing in ((MENU_BOXER_X[0], left, 1), (MENU_BOXER_X[1], right, -1)):
            app.ring.draw_shadow(world, x)
            app.sprites.draw_fighter(world, skin, FighterState.IDLE, x, FLOOR_Y, facing,
                                     scene.tick + (0 if facing > 0 else 12))
    app.ring.draw_foreground(world)


# ---------------------------------------------------------------------------
class TitleScene(Scene):
    music = "menu"
    QUIT_CONFIRM_TICKS = 2 * config.TICKS_PER_SECOND   # so lange gilt ein erstes ESC

    def __init__(self, app):
        super().__init__(app)
        self.quit_armed = 0          # > 0: ESC wurde gerade einmal gedrückt
        self.menu = Menu([("GEGEN DIE KI", "fight"), ("MEHRSPIELER", "multiplayer"),
                          ("TUTORIAL", "tutorial"), ("KI-STATISTIK", "stats"),
                          ("EINSTELLUNGEN", "settings"), ("BEENDEN", "quit")])

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "fight":
            self.next_scene = DifficultyScene(self.app)
        elif choice == "multiplayer":
            from client.scenes.online_scenes import open_multiplayer
            self.next_scene = open_multiplayer(self.app)
        elif choice == "tutorial":
            from client.scenes.tutorial_scene import TutorialScene
            self.next_scene = TutorialScene(self.app)
        elif choice == "stats":
            from client.scenes.stats_scene import StatsScene
            self.next_scene = StatsScene(self.app)
        elif choice == "settings":
            from client.scenes.settings_scene import SettingsScene
            self.next_scene = SettingsScene(self.app)
        elif choice == "quit":
            self.quit_requested = True
        elif event.key == pygame.K_ESCAPE:
            # Ein kurzes ESC soll das Spiel nicht aus Versehen beenden: erst nachfragen.
            if self.quit_armed:
                self.quit_requested = True
            else:
                self.quit_armed = self.QUIT_CONFIRM_TICKS
                audio.play("menu_move")
        elif event.key == pygame.K_u and self.update_available():
            self._start_update()

    def update(self) -> None:
        super().update()
        self.quit_armed = max(0, self.quit_armed - 1)

    # ------------------------------------------------------------- Update
    def update_available(self) -> dict | None:
        """Infos zur neueren Version, wenn die Prüfung beim Start eine gefunden hat."""
        check = getattr(self.app, "update_check", None)
        return check.available if check is not None and check.done else None

    def _start_update(self) -> None:
        from shared import config
        from client import updater
        info = self.update_available()
        audio.play("menu_select")
        if config.FROZEN:
            from client.scenes.update_scene import UpdateScene
            self.next_scene = UpdateScene(self.app, info)
        else:                       # ohne EXE: Download-Seite im Browser öffnen
            updater.open_download_page(info)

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
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 110, 112, 220, 146))
        self.menu.draw(ui, font, UI_WIDTH // 2, 122, self.tick)
        font.draw(ui, "W/S ODER MAUS: AUSWÄHLEN   ENTER/KLICK: BESTÄTIGEN", (UI_WIDTH // 2, 264),
                  pal.WHITE, align="center")
        if self.quit_armed:
            box = pygame.Rect(UI_WIDTH // 2 - 150, 280, 300, 22)
            panel(ui, box, border=pal.ORANGE)
            font.draw(ui, "NOCHMAL ESC ZUM BEENDEN", (UI_WIDTH // 2, box.top + 8), pal.ORANGE, align="center")
        update = self.update_available()
        if update and not self.quit_armed:
            color = pal.YELLOW if (self.tick // 20) % 2 == 0 else pal.ORANGE
            box = pygame.Rect(UI_WIDTH // 2 - 170, 280, 340, 32)
            panel(ui, box, border=color)
            font.draw(ui, f"NEUE VERSION {update.get('version', '')} VERFÜGBAR!", (UI_WIDTH // 2, box.top + 6),
                      color, align="center")
            font.draw(ui, "U ODER KLICKEN: JETZT AKTUALISIEREN", (UI_WIDTH // 2, box.top + 18), pal.WHITE,
                      align="center")
            mouse.add(box, keys=(pygame.K_u,))
        font.draw(ui, f"INFORMATIK-PROJEKT 2026   VERSION {GAME_VERSION}", (UI_WIDTH // 2, UI_HEIGHT - 20),
                  pal.GREY, align="center")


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
    music = "menu"
    def __init__(self, app):
        super().__init__(app)
        items = [(d["label"].upper(), key) for key, d in config.DIFFICULTIES.items()]
        self.menu = Menu(items)
        keys = [key for _, key in items]
        if app.difficulty in keys:
            self.menu.selected = keys.index(app.difficulty)
        self.trained_matches = {key: trained_matches(key) for key in keys}

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if event.key in MENU_BACK:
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
        from client.scenes.base import draw_back_button
        draw_back_button(ui, font)
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 130, 76, 260, 124))
        self.menu.draw(ui, font, UI_WIDTH // 2, 92, self.tick, gap=34)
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
    "DEBUG": "DEBUG-ANSICHT EIN/AUS",
    "PAUSE": "PAUSE",
    "MUTE": "TON AN/AUS",
}
