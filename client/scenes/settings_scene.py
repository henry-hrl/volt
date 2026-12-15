"""Einstellungen: Lautstärke, DEBUG-Ansicht, Tastenbelegung und Mehrspieler-Server.

W/S (oder Pfeile) wählen eine Zeile, A/D ändern den Wert, Enter öffnet/bestätigt.
Jede Änderung wird sofort angewendet und in einstellungen.json gespeichert.
"""

from __future__ import annotations

import pygame

from client import audio
from client.render import palette as pal
from client.render.hud import UI_HEIGHT, UI_WIDTH, dim, panel
from client import mouse
from client.scenes.base import (MENU_BACK, MENU_CONFIRM, MENU_DOWN, MENU_UP, Scene, draw_back_button,
                                option_row_spots)
from client.scenes.server_picker import ServerPicker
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
    ROWS = ("sound", "music", "debug_start", "debug_size", "keys", "server", "share", "reset")
    LABELS = {"sound": "EFFEKTE", "music": "MUSIK", "debug_start": "DEBUG BEIM START",
              "debug_size": "DEBUG-GRÖSSE", "keys": "STEUERUNG", "server": "SERVER",
              "share": "KÄMPFE TEILEN", "reset": "STANDARD"}
    ROW_GAP = 26

    def __init__(self, app, selected: int = 0, notice: str = ""):
        super().__init__(app)
        self.settings = app.settings
        self.selected = selected
        self.notice = notice          # kurze Meldung, z. B. "Server gespeichert"
        self.notice_tick = 0
        self.server_picker = ServerPicker(app)
        self.server_box = pygame.Rect(0, 0, 0, 0)

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if self.server_picker.handle_key(event.key):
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
        elif row == "share":
            s.share_fights = not s.share_fights
        elif row == "debug_size":
            index = min(len(SIZE_NAMES) - 1, max(0, SIZE_NAMES.index(s.debug_size) + step))
            s.debug_size = SIZE_NAMES[index]
        else:
            return
        self._store()
        audio.play("hit_light" if row == "sound" else "menu_move")

    def _confirm(self, row: str) -> None:
        audio.play("menu_select")
        if row in ("debug_start", "debug_size", "share"):
            self._change(row, 0 if row == "debug_size" else 1)
        elif row == "keys":
            self.next_scene = KeybindScene(self.app)
        elif row == "server":
            self.server_picker.open()
        elif row == "reset":
            self.settings.reset()
            self._store()

    def update(self) -> None:
        super().update()
        picker = self.server_picker
        picker.update()
        if picker.result == "changed":
            self.notice, self.notice_tick = picker.notice, self.tick
        elif picker.result == "custom":
            from client.scenes.online_scenes import ServerAddressScene
            self.next_scene = ServerAddressScene(self.app, back_to="settings")
        picker.result = ""

    def _store(self) -> None:
        """Sofort anwenden und speichern."""
        self.settings.apply()
        self.settings.save()
        if getattr(self.app, "audio", None) is not None:
            self.app.audio.apply_volume()

    def _leave(self) -> None:
        from client.scenes.menus import TitleScene
        self.next_scene = TitleScene(self.app)

    def _select(self, index: int) -> None:
        if index != self.selected:
            self.selected = index
            audio.play("menu_move")

    # ----------------------------------------------------------- Zeichnen
    def value_text(self, row: str) -> str:
        s = self.settings
        if row == "server":
            return self.server_picker.current_label
        values = {
            "sound": f"{s.sound_volume:.0%}",
            "music": f"{s.music_volume:.0%}",
            "debug_start": "AN" if s.debug_at_start else "AUS",
            "share": "AN" if s.share_fights else "AUS",
            "debug_size": s.debug_size.upper(),
        }
        return f"< {values[row]} >" if row in values else ""

    def draw_world(self, world: pygame.Surface) -> None:
        _draw_background(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "EINSTELLUNGEN", (UI_WIDTH // 2, 16), pal.YELLOW, scale=4, align="center")
        draw_back_button(ui, font)
        box = pygame.Rect(110, 62, 420, 222)
        panel(ui, box)
        for i, row in enumerate(self.ROWS):
            y = box.top + 14 + i * self.ROW_GAP
            color = pal.YELLOW if i == self.selected else pal.WHITE
            if i == self.selected and (self.tick // 15) % 2 == 0:
                font.draw(ui, ">", (box.left + 12, y), pal.YELLOW, scale=2)
            font.draw(ui, self.LABELS[row], (box.left + 30, y), color, scale=2)
            value = self.value_text(row)
            if row == "server":          # Aufklappliste statt Text
                self.server_box = pygame.Rect(box.right - 186, y - 4, 172, 22)
                option_row_spots(pygame.Rect(box.left + 6, y - 6, box.width - 12, self.ROW_GAP), None,
                                 lambda i=i: self._select(i))
                self.server_picker.draw_box(ui, font, self.server_box, selected=i == self.selected)
                continue
            value_rect = font.draw(ui, value, (box.right - 16, y), color, scale=2, align="right")
            option_row_spots(pygame.Rect(box.left + 6, y - 6, box.width - 12, self.ROW_GAP),
                             value_rect if value.startswith("<") else None,
                             lambda i=i: self._select(i))
        if self.notice and self.tick - self.notice_tick < 6 * config.TICKS_PER_SECOND:
            font.draw(ui, self.notice, (UI_WIDTH // 2, UI_HEIGHT - 40), pal.GREEN, align="center")
        elif self.ROWS[self.selected] == "share":
            font.draw(ui, "KÄMPFE GEGEN DIE KI AN DEN SERVER SCHICKEN - DER CHAMPION LERNT DARAUS",
                      (UI_WIDTH // 2, UI_HEIGHT - 40), pal.GREY, align="center")
        font.draw(ui, "W/S: WÄHLEN   A/D: ÄNDERN   ENTER: OK   ESC: ZURÜCK",
                  (UI_WIDTH // 2, UI_HEIGHT - 22), pal.WHITE, align="center")
        self.server_picker.draw_list(ui, font, self.server_box, self.tick)     # liegt über allem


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

    @property
    def mouse_enabled(self) -> bool:
        return not self.waiting      # beim Warten auf die neue Taste zählt nur die Tastatur

    def _select(self, index: int) -> None:
        if index != self.selected:
            self.selected = index
            audio.play("menu_move")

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
            self.selected = (self.selected + step) % len(self.controls)
            audio.play("menu_move")
        elif event.key in MENU_CONFIRM:
            audio.play("menu_select")
            self.waiting = True
        elif event.key in MENU_BACK:
            self.next_scene = SettingsScene(self.app, selected=SettingsScene.ROWS.index("keys"))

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
        if not self.waiting:
            draw_back_button(ui, font)
        box = pygame.Rect(90, 50, 460, 252)
        panel(ui, box)
        for i, control in enumerate(self.controls):
            y = box.top + 10 + i * 20
            if not self.waiting:
                mouse.add((box.left + 6, y - 2, box.width - 12, 20), hover=lambda i=i: self._select(i))
            selected = i == self.selected
            color = pal.YELLOW if selected else pal.WHITE
            if selected and (self.tick // 15) % 2 == 0:
                font.draw(ui, ">", (box.left + 10, y + 3), pal.YELLOW)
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
            hint = "W/S ODER MAUS: WÄHLEN   ENTER/KLICK: NEU BELEGEN   ESC: ZURÜCK"
        font.draw(ui, hint, (UI_WIDTH // 2, UI_HEIGHT - 22), pal.ORANGE if self.waiting else pal.WHITE,
                  align="center")
