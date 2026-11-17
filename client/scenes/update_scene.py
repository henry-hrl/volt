"""Update-Bildschirm: neue Version herunterladen (mit Fortschrittsbalken) und neu starten."""

from __future__ import annotations

from pathlib import Path

import pygame

from client import audio, updater
from client.render import palette as pal
from client.render.hud import UI_HEIGHT, UI_WIDTH, dim, panel
from client.scenes.base import MENU_BACK, MENU_CONFIRM, Scene
from shared.version import GAME_VERSION


class UpdateScene(Scene):
    music = "menu"

    def __init__(self, app, info: dict, target: Path | None = None, download_factory=None,
                 installer=None):
        super().__init__(app)
        self.info = info
        self.target = target or updater.download_target()
        self.download = (download_factory or updater.Download)(info, self.target)
        # in Tests ersetzbar (startet sonst das Hilfsskript, das die EXE austauscht)
        self.installer = installer or updater.install_and_restart

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if self.download.done and self.download.ok and event.key in MENU_CONFIRM:
            audio.play("menu_select")
            self.installer(self.target)
            self.quit_requested = True    # Spiel beenden – das Hilfsskript tauscht die EXE aus
        elif event.key in MENU_BACK or (self.download.done and event.key in MENU_CONFIRM):
            from client.scenes.menus import TitleScene
            self.next_scene = TitleScene(self.app)

    def draw_world(self, world: pygame.Surface) -> None:
        from client.scenes.menus import draw_arena
        draw_arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 160)
        font.draw(ui, "UPDATE", (UI_WIDTH // 2, 24), pal.YELLOW, scale=5, align="center")
        font.draw(ui, f"VERSION {GAME_VERSION}  >  {self.info.get('version', '?')}", (UI_WIDTH // 2, 76),
                  pal.WHITE, scale=2, align="center")
        box = pygame.Rect(80, 112, UI_WIDTH - 160, 120)
        panel(ui, box)
        bar = pygame.Rect(box.left + 24, box.top + 46, box.width - 48, 18)
        pygame.draw.rect(ui, pal.BLACK, bar.inflate(4, 4))
        pygame.draw.rect(ui, pal.NIGHT, bar)
        filled = bar.copy()
        filled.width = int(bar.width * self.download.progress)
        pygame.draw.rect(ui, pal.GREEN if self.download.ok else pal.YELLOW, filled)
        for x in range(bar.left + 24, bar.right, 24):          # Segmente wie im HUD
            pygame.draw.line(ui, pal.BLACK, (x, bar.top), (x, bar.bottom - 1))
        size = self.info.get("size") or 0
        megabytes = f"{size / 1024 / 1024:.1f} MB".replace(".", ",") if size else ""
        if not self.download.done:
            dots = "." * (1 + (self.tick // 20) % 3)
            font.draw(ui, f"LADE HERUNTER {dots}", (UI_WIDTH // 2, box.top + 16), pal.WHITE, align="center")
            font.draw(ui, f"{self.download.progress:.0%}   {megabytes}", (UI_WIDTH // 2, box.top + 76),
                      pal.GREY, align="center")
            hint = "ESC: ABBRECHEN"
        elif self.download.ok:
            font.draw(ui, "FERTIG UND GEPRÜFT!", (UI_WIDTH // 2, box.top + 16), pal.GREEN, align="center")
            font.draw(ui, "BEIM NEUSTART WIRD DIE ALTE VERSION ERSETZT.", (UI_WIDTH // 2, box.top + 76),
                      pal.GREY, align="center")
            font.draw(ui, "DEINE EINSTELLUNGEN UND DEIN SPIELERPROFIL BLEIBEN ERHALTEN.",
                      (UI_WIDTH // 2, box.top + 90), pal.GREY, align="center")
            hint = "ENTER: JETZT NEU STARTEN   ESC: SPÄTER"
        else:
            font.draw(ui, "DOWNLOAD FEHLGESCHLAGEN", (UI_WIDTH // 2, box.top + 16), pal.RED, align="center")
            font.draw(ui, self.download.error.upper()[:80], (UI_WIDTH // 2, box.top + 76), pal.GREY,
                      align="center")
            hint = "ENTER/ESC: ZURÜCK"
        font.draw(ui, hint, (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")
        from client.scenes.base import draw_back_button, draw_button
        draw_back_button(ui, font)
        if self.download.done and self.download.ok:
            draw_button(ui, font, (UI_WIDTH // 2 - 90, box.bottom + 10, 180, 22), "JETZT NEU STARTEN",
                        keys=(pygame.K_RETURN,))
