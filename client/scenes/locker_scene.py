"""Der Spind: Accessoires mit Kronen kaufen und anziehen.

Kronen gibt es online (+1 für jeden gewonnenen Kampf im Duell oder Turnier). Gekauft und
angezogen wird auf dem Mehrspieler-Server (dort liegt das Konto); das Spiel merkt sich den
letzten Stand, damit der Boxer die Sachen auch offline gegen die KI trägt.

    W/S oder Maus: Accessoire wählen
    ENTER/Klick:   kaufen (wenn die Kronen reichen) – gekauftes an- oder ausziehen
    ESC:           zurück ins Mehrspieler-Menü

Die KRONE kann man nicht kaufen: Sie trägt, wer zuletzt ein Turnier gewonnen hat – oder wer
den Kronenträger online besiegt hat.
"""

from __future__ import annotations

import pygame

from client import audio, mouse
from client.multiplayer import MultiplayerClient
from client.render import palette as pal
from client.render.hud import UI_HEIGHT, UI_WIDTH, dim, panel
from client.render.ring import FLOOR_Y
from client.render.sprites import ANCHOR_X, ANCHOR_Y, frame_name
from client.scenes.base import MENU_BACK, MENU_CONFIRM, MENU_DOWN, MENU_UP, Scene, draw_back_button
from shared import accessories, player_colors
from shared.fighter import FighterState

ITEM_ORDER = sorted(accessories.ITEMS, key=accessories.price)
SLOT_LABELS = {"kopf": "KOPF", "augen": "AUGEN", "bauch": "BAUCH"}
PREVIEW_SCALE = 2
PREVIEW_X = 78           # Boxer in der Vorschau (Welt-Koordinaten)


class LockerScene(Scene):
    music = "menu"

    def __init__(self, app, client_factory=None):
        super().__init__(app)
        from client.scenes.online_scenes import connect
        self.client_factory = client_factory
        self.client = connect(app, client_factory)
        self.ready = False              # Server hat das Konto bestätigt
        self.busy = False               # Kauf / Anziehen wartet auf Antwort
        self.selected = 0
        self.info = ""                  # grüne Meldung (z. B. "GEKAUFT")
        self.error = ""                 # rote Meldung
        self.offline = False

    # ------------------------------------------------------------ Eingaben
    @property
    def item(self) -> str:
        return ITEM_ORDER[self.selected]

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key in MENU_BACK:
            self._back()
        elif event.key in MENU_UP or event.key in MENU_DOWN:
            step = -1 if event.key in MENU_UP else 1
            self.selected = (self.selected + step) % len(ITEM_ORDER)
            audio.play("menu_move")
        elif event.key in MENU_CONFIRM:
            self.use(self.item)

    def _hover(self, index: int) -> None:
        if index != self.selected:
            self.selected = index
            audio.play("menu_move")

    def _back(self) -> None:
        self.client.close()
        from client.scenes.online_scenes import MultiplayerMenuScene
        self.next_scene = MultiplayerMenuScene(self.app, client_factory=self.client_factory)

    def use(self, item: str) -> None:
        """ENTER auf einem Accessoire: kaufen oder an-/ausziehen."""
        settings = self.app.settings
        self.info = self.error = ""
        if self.offline:
            self.error = "OHNE VERBINDUNG ZUM SERVER GEHT DAS NICHT"
            return
        if not self.ready or self.busy:
            self.info = "EINEN MOMENT ..."
            return
        if item not in settings.owned:
            missing = accessories.price(item) - settings.crowns
            if missing > 0:
                self.error = f"DIR FEHLEN NOCH {missing} KRONEN"
                audio.play("menu_move")
                return
            self.client.send({"type": "buy", "item": item})
        else:
            self.client.send({"type": "equip", "outfit": self.toggled(item)})
        self.busy = True
        audio.play("menu_select")

    def toggled(self, item: str) -> list[str]:
        """Neue Auswahl, wenn man 'item' an- oder auszieht (pro Platz nur ein Teil)."""
        chosen = list(self.app.settings.outfit)
        if item in chosen:
            chosen.remove(item)
        else:
            chosen = [key for key in chosen if accessories.slot(key) != accessories.slot(item)] + [item]
        return accessories.clean_outfit(chosen, self.app.settings.owned)

    def preview_outfit(self) -> list[str]:
        """Was der Boxer in der Vorschau trägt: das ausgewählte Teil anprobiert (auch wenn es noch
        nicht gekauft ist). Eine Mütze wird dabei auch über der Krone gezeigt, sonst sähe man sie nicht."""
        settings, item = self.app.settings, self.item
        if item in settings.worn_outfit():
            return settings.worn_outfit()
        slot = accessories.slot(item)
        chosen = [key for key in settings.outfit if key in settings.owned and accessories.slot(key) != slot]
        crown = settings.crown and slot != accessories.slot(accessories.CROWN)
        return accessories.clean_outfit(chosen + [item], crown=crown)

    @property
    def trying_on(self) -> bool:
        """Probiert der Boxer gerade etwas an, das er (noch) nicht trägt?"""
        return self.item not in self.app.settings.worn_outfit()

    # -------------------------------------------------------------- Logik
    def update(self) -> None:
        super().update()
        from client.scenes.online_scenes import ACCOUNT_LOST, NameScene, account_reply
        for message in self.client.poll():
            kind = message.get("type")
            if kind not in ("account", "account_error"):
                continue
            if kind == "account_error" and not self.ready and account_reply(self.app, message):
                self.client.close()
                scene = NameScene(self.app, first=True, client_factory=self.client_factory)
                scene.error = ACCOUNT_LOST
                self.next_scene = scene
                return
            if "crowns" in message:
                account_reply(self.app, {**message, "type": "account"})
            self.busy = False
            if kind == "account_error":
                self.error = str(message.get("message", "FEHLER")).upper()
                continue
            self.ready = True
            bought = message.get("bought")
            if bought in accessories.ITEMS:
                self.info = f"{accessories.label(bought)} GEKAUFT!"
                # gleich anziehen – dafür hat man es ja gekauft
                self.client.send({"type": "equip", "outfit": self.toggled(bought)})
                self.busy = True
        if not self.offline and self.client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED):
            self.offline, self.busy = True, False

    # ----------------------------------------------------------- Zeichnen
    def draw_world(self, world: pygame.Surface) -> None:
        app = self.app
        app.ring.draw_background(world, self.tick, excitement=0.1, logo=False)
        skin = player_colors.skin_name("player", player_colors.DEFAULT, self.preview_outfit())
        image = app.sprites.frame(skin, frame_name(FighterState.IDLE, self.tick), 1)
        big = pygame.transform.scale(image, (image.get_width() * PREVIEW_SCALE,
                                             image.get_height() * PREVIEW_SCALE))
        x = PREVIEW_X
        app.ring.draw_shadow(world, x)
        world.blit(big, (x - ANCHOR_X * PREVIEW_SCALE, FLOOR_Y - ANCHOR_Y * PREVIEW_SCALE + 2))
        app.ring.draw_foreground(world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font, settings = self.app.font, self.app.settings
        dim(ui, 90)
        draw_back_button(ui, font)
        font.draw(ui, "SPIND", (UI_WIDTH // 2, 14), pal.YELLOW, scale=5, align="center")
        if self.trying_on:                   # oben links neben dem Boxer: das wird gerade anprobiert
            font.draw(ui, "VORSCHAU:", (10, 34), pal.GREY)
            font.draw(ui, accessories.label(self.item), (10, 46), pal.YELLOW)
            note = "GEKAUFT" if self.item in settings.owned else "NICHT GEKAUFT"
            font.draw(ui, note, (10, 58), pal.GREEN if self.item in settings.owned else pal.SLATE)
        box = pygame.Rect(300, 62, 316, 236)
        panel(ui, box)
        font.draw(ui, f"DEINE KRONEN: {settings.crowns}", (box.centerx, box.top + 10), pal.YELLOW,
                  scale=2, align="center")
        row_height, top = 26, box.top + 36
        for index, key in enumerate(ITEM_ORDER):
            row = pygame.Rect(box.left + 8, top + index * row_height, box.width - 16, row_height - 4)
            mouse.add(row, keys=(pygame.K_RETURN,), hover=lambda i=index: self._hover(i))
            selected = index == self.selected
            if selected:
                pygame.draw.rect(ui, pal.PURPLE, row)
                pygame.draw.rect(ui, pal.YELLOW, row, 1)
            owned = key in settings.owned
            worn = key in settings.worn_outfit()
            color = pal.YELLOW if selected else pal.WHITE
            font.draw(ui, accessories.label(key), (row.left + 8, row.top + 3), color, scale=2)
            if worn:
                status, status_color = "TRÄGST DU", pal.GREEN
            elif key in settings.outfit and owned:
                status, status_color = "UNTER KRONE", pal.GREEN       # Mütze, gerade von der Krone verdeckt
            elif owned:
                status, status_color = "GEKAUFT", pal.WHITE
            else:
                price = accessories.price(key)
                status = f"{price} KRONEN"
                status_color = pal.YELLOW if price <= settings.crowns else pal.SLATE
            font.draw(ui, status, (row.right - 8, row.top + 7), status_color, align="right")
        crown_top = top + len(ITEM_ORDER) * row_height + 4
        if settings.crown:
            font.draw(ui, "DU TRÄGST DIE KRONE!", (box.centerx, crown_top), pal.YELLOW, align="center")
        else:
            font.draw(ui, "DIE KRONE GIBT ES NICHT ZU KAUFEN:", (box.centerx, crown_top), pal.GREY,
                      align="center")
            font.draw(ui, "GEWINNE EIN TURNIER ODER BESIEGE DEN TRÄGER!", (box.centerx, crown_top + 12),
                      pal.GREY, align="center")
        self._draw_status(ui)

    def _draw_status(self, ui: pygame.Surface) -> None:
        font, settings = self.app.font, self.app.settings
        y = UI_HEIGHT - 46
        if self.error:
            font.draw(ui, self.error, (UI_WIDTH // 2, y), pal.RED, align="center")
        elif self.offline:
            font.draw(ui, "SERVER NICHT ERREICHBAR - DU SIEHST DEINEN LETZTEN STAND", (UI_WIDTH // 2, y),
                      pal.ORANGE, align="center")
        elif self.info:
            font.draw(ui, self.info, (UI_WIDTH // 2, y), pal.GREEN, align="center")
        elif not self.ready:
            dots = "." * (1 + (self.tick // 20) % 3)
            font.draw(ui, f"VERBINDE MIT DEM SERVER {dots}", (UI_WIDTH // 2, y), pal.GREY, align="center")
        else:
            key = self.item
            if key in settings.owned:
                text = "ENTER: AUSZIEHEN" if key in settings.outfit else "ENTER: ANZIEHEN"
            else:
                text = f"ENTER: FÜR {accessories.price(key)} KRONEN KAUFEN"
            text = f"{accessories.label(key)} (PLATZ: {SLOT_LABELS[accessories.slot(key)]})  -  {text}"
            font.draw(ui, text, (UI_WIDTH // 2, y), pal.WHITE, align="center")
        font.draw(ui, "KRONEN: +1 FÜR JEDEN SIEG ONLINE (DUELL ODER TURNIER)", (UI_WIDTH // 2, UI_HEIGHT - 30),
                  pal.GREY, align="center")
        font.draw(ui, "W/S: WÄHLEN   ENTER: KAUFEN / AN- UND AUSZIEHEN   ESC: ZURÜCK",
                  (UI_WIDTH // 2, UI_HEIGHT - 16), pal.WHITE, align="center")

