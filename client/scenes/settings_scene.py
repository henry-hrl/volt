"""Einstellungen: Lautstärke, DEBUG-Ansicht und Tastenbelegung.

W/S (oder Pfeile) wählen eine Zeile, A/D ändern den Wert, Enter öffnet/bestätigt.
Jede Änderung wird sofort angewendet und in einstellungen.json gespeichert.
"""

from __future__ import annotations

import pygame

from client import audio
from client.render import palette as pal
from client.render.hud import UI_HEIGHT, UI_WIDTH, dim, panel
from client.scenes.base import MENU_BACK, MENU_CONFIRM, MENU_DOWN, MENU_UP, Scene
from client.settings import RESERVED_KEYS, key_label
from shared import config

MENU_LEFT = (pygame.K_LEFT, pygame.K_a)
MENU_RIGHT = (pygame.K_RIGHT, pygame.K_d)
SIZE_NAMES = list(config.DEBUG_SIZES)          # klein, mittel, gross


def _draw_background(scene: Scene, world: pygame.Surface) -> None:
    from client.scenes.menus import draw_arena
    draw_arena(scene, world, boxers=False)


class SettingsScene(Scene):
    music = "menu"
    ROWS = ("sound", "music", "debug_start", "debug_size", "keys", "reset", "back")
    LABELS = {"sound": "EFFEKTE", "music": "MUSIK", "debug_start": "DEBUG BEIM START",
              "debug_size": "DEBUG-GRÖSSE", "keys": "STEUERUNG", "reset": "STANDARD",
              "back": "ZURÜCK"}

    def __init__(self, app, selected: int = 0):
        super().__init__(app)
        self.settings = app.settings
        self.selected = selected

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        key = event.key
        row = self.ROWS[self.selected]
        if key in MENU_UP or key in MENU_DOWN:
            self.selected = (self.selected + (-1 if key in MENU_UP else 1)) % len(self.ROWS)
            audio.play("menu_move")
        elif key in MENU_LEFT or key in MENU_RIGHT:
            self._change(row, -1 if key in MENU_LEFT else 1)
        elif key in MENU_CONFIRM:
            self._confirm(row)
        elif key in MENU_BACK:
            self._leave()

    def _change(self, row: str, step: int) -> None:
        s = self.settings
        if row == "sound":
            s.sound_volume = round(min(1.0, max(0.0, s.sound_volume + step * 0.1)), 2)
        elif row == "music":
            s.music_volume = round(min(1.0, max(0.0, s.music_volume + step * 0.1)), 2)
        elif row == "debug_start":
            s.debug_at_start = not s.debug_at_start
        elif row == "debug_size":
            index = min(len(SIZE_NAMES) - 1, max(0, SIZE_NAMES.index(s.debug_size) + step))
            s.debug_size = SIZE_NAMES[index]
        else:
            return
        self._store()
        audio.play("hit_light" if row == "sound" else "menu_move")

    def _confirm(self, row: str) -> None:
        audio.play("menu_select")
        if row in ("debug_start", "debug_size"):
            self._change(row, 1 if row == "debug_start" else 0)
        elif row == "keys":
            self.next_scene = KeybindScene(self.app)
        elif row == "reset":
            self.settings.reset()
            self._store()
        elif row == "back":
            self._leave()

    def _store(self) -> None:
        """Sofort anwenden und speichern."""
        self.settings.apply()
        self.settings.save()
        if getattr(self.app, "audio", None) is not None:
            self.app.audio.apply_volume()

    def _leave(self) -> None:
        from client.scenes.menus import TitleScene
        self.next_scene = TitleScene(self.app)

    # ----------------------------------------------------------- Zeichnen
    def value_text(self, row: str) -> str:
        s = self.settings
        values = {
            "sound": f"{s.sound_volume:.0%}",
            "music": f"{s.music_volume:.0%}",
            "debug_start": "AN" if s.debug_at_start else "AUS",
            "debug_size": s.debug_size.upper(),
        }
        return f"< {values[row]} >" if row in values else ""

    def draw_world(self, world: pygame.Surface) -> None:
        _draw_background(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "EINSTELLUNGEN", (UI_WIDTH // 2, 16), pal.YELLOW, scale=4, align="center")
        box = pygame.Rect(110, 62, 420, 228)
        panel(ui, box)
        for i, row in enumerate(self.ROWS):
            y = box.top + 16 + i * 29
            color = pal.YELLOW if i == self.selected else pal.WHITE
            if i == self.selected and (self.tick // 15) % 2 == 0:
                font.draw(ui, ">", (box.left + 12, y), pal.YELLOW, scale=2)
            font.draw(ui, self.LABELS[row], (box.left + 30, y), color, scale=2)
            font.draw(ui, self.value_text(row), (box.right - 16, y), color, scale=2, align="right")
        font.draw(ui, "W/S: WÄHLEN   A/D: ÄNDERN   ENTER: OK   ESC: ZURÜCK",
                  (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")
        font.draw(ui, "WIRD AUTOMATISCH GESPEICHERT", (UI_WIDTH // 2, UI_HEIGHT - 14), pal.GREY,
                  align="center")


class KeybindScene(Scene):
    """Steuerung ansehen und ändern: Zeile wählen, Enter drücken, dann die neue Taste drücken."""

    music = "menu"

    def __init__(self, app):
        super().__init__(app)
        self.settings = app.settings
        self.controls = list(self.settings.controls)
        self.selected = 0
        self.waiting = False         # wartet gerade auf die neue Taste?
        self.message = ""
        self.message_ticks = 0

    @property
    def captures_keys(self) -> bool:
        """Solange auf eine Taste gewartet wird, bekommt diese Szene ALLE Tasten (auch M)."""
        return self.waiting

    def update(self) -> None:
        super().update()
        self.message_ticks = max(0, self.message_ticks - 1)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if self.waiting:
            self._capture(event.key)
        elif event.key in MENU_UP or event.key in MENU_DOWN:
            step = -1 if event.key in MENU_UP else 1
            self.selected = (self.selected + step) % (len(self.controls) + 1)
            audio.play("menu_move")
        elif event.key in MENU_CONFIRM:
            audio.play("menu_select")
            if self.selected == len(self.controls):       # Zeile "ZURÜCK"
                self.next_scene = SettingsScene(self.app, selected=4)
            else:
                self.waiting = True
        elif event.key in MENU_BACK:
            self.next_scene = SettingsScene(self.app, selected=4)

    def _capture(self, key: int) -> None:
        self.waiting = False
        if key == pygame.K_ESCAPE:
            self._say("ABGEBROCHEN")
            return
        name = pygame.key.name(key)
        control = self.controls[self.selected]
        if name in RESERVED_KEYS:
            self._say(f"{key_label(name)} IST FÜR VOLLBILD RESERVIERT")
            return
        try:
            swapped = self.settings.bind(control, name)
        except ValueError:
            self._say("DIESE TASTE GEHT NICHT")
            return
        self.settings.apply()
        self.settings.save()
        audio.play("menu_select")
        if swapped:
            self._say(f"GETAUSCHT MIT: {self._label(swapped)}")
        else:
            self._say("GESPEICHERT")

    def _say(self, text: str) -> None:
        self.message, self.message_ticks = text, 150

    @staticmethod
    def _label(control: str) -> str:
        from client.scenes.menus import CONTROL_LABELS
        return CONTROL_LABELS.get(control, control)

    def draw_world(self, world: pygame.Surface) -> None:
        _draw_background(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "STEUERUNG", (UI_WIDTH // 2, 12), pal.YELLOW, scale=4, align="center")
        box = pygame.Rect(90, 50, 460, 252)
        panel(ui, box)
        rows = self.controls + ["ZURÜCK"]
        for i, control in enumerate(rows):
            y = box.top + 10 + i * 20
            selected = i == self.selected
            color = pal.YELLOW if selected else pal.WHITE
            if selected and (self.tick // 15) % 2 == 0:
                font.draw(ui, ">", (box.left + 10, y + 3), pal.YELLOW)
            if control == "ZURÜCK":
                font.draw(ui, "ZURÜCK", (box.left + 24, y + 3), color)
                continue
            font.draw(ui, self._label(control), (box.left + 24, y + 3), color)
            key_text = "???" if selected and self.waiting else key_label(self.settings.controls[control])
            font.draw(ui, key_text, (box.right - 14, y), pal.ORANGE if selected and self.waiting
                      else color, scale=2, align="right")
        font.draw(ui, "F11: VOLLBILD (FEST)", (box.centerx, box.bottom - 14), pal.GREY, align="center")
        if self.waiting:
            label = self._label(self.controls[self.selected])
            hint = f"NEUE TASTE FÜR '{label}' DRÜCKEN  (ESC = ABBRECHEN)"
        elif self.message_ticks:
            hint = self.message
        else:
            hint = "W/S: WÄHLEN   ENTER: NEU BELEGEN   ESC: ZURÜCK"
        font.draw(ui, hint, (UI_WIDTH // 2, UI_HEIGHT - 22), pal.ORANGE if self.waiting else pal.WHITE,
                  align="center")
