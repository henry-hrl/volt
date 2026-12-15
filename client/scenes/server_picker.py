"""Server-Auswahl als Aufklappliste (Dropdown) – in den Einstellungen und im Mehrspieler-Menü.

    INTERNET     volt.hostedbyfps.com
    PI-WLAN      10.42.0.1:8766
    DIESER PC    127.0.0.1:8766
    (früher benutzte eigene Adressen)
    ANDERE ADRESSE ...   -> Adresse selbst eintippen (ServerAddressScene)

Wird ein Server gewählt, prüft das Spiel erst, ob er erreichbar ist (ServerCheck);
erst dann wird er gespeichert. Jeder Server hat seine eigenen Konten (siehe Settings.use_server).
"""

from __future__ import annotations

import pygame

from client import audio, mouse
from client.multiplayer import ServerCheck
from client.render import palette as pal
from client.scenes.base import MENU_BACK, MENU_CONFIRM, MENU_DOWN, MENU_UP
from shared import config

CUSTOM = "ANDERE ADRESSE ..."
ROW_HEIGHT = 18
MAX_OWN_ADDRESSES = 3


def _same(a: str, b: str) -> bool:
    return a.strip().lower().rstrip("/") == b.strip().lower().rstrip("/")


def server_label(address: str) -> str:
    """Kurzer Name eines Servers ("PI-WLAN") – oder die Adresse selbst, wenn es kein bekannter ist."""
    for label, preset in config.SERVER_PRESETS:
        if _same(address, preset):
            return label
    return address


class ServerPicker:
    """Die Aufklappliste. Die Szene leitet Tasten weiter (handle_key), ruft update() auf und
    zeichnet sie zuletzt (draw), damit sie über allem liegt. Danach liest die Szene 'result':
        "changed" = neuer Server gespeichert ('notice' sagt, was die Prüfung ergab)
        "custom"  = "ANDERE ADRESSE ..." gewählt -> Eingabe-Bildschirm öffnen
    """

    def __init__(self, app, check_factory=None):
        self.app = app
        self.check_factory = check_factory      # in Tests durch eine Attrappe ersetzbar
        self.is_open = False
        self.selected = 0
        self.check = None
        self.checking = -1                      # welche Zeile gerade geprüft wird
        self.target = ""                        # deren Adresse
        self.error = ""
        self.result = ""
        self.notice = ""

    # ---------------------------------------------------------------- Einträge
    def entries(self) -> list[tuple[str, str | None]]:
        """(Anzeigename, Adresse) – Adresse None = selbst eintippen."""
        items: list[tuple[str, str | None]] = list(config.SERVER_PRESETS)
        settings = self.app.settings
        own = [settings.multiplayer_server, *settings.saved_accounts]
        for address in own:
            if address and not any(_same(address, known) for _, known in items) \
                    and len(items) < len(config.SERVER_PRESETS) + MAX_OWN_ADDRESSES:
                items.append((address, address))
        items.append((CUSTOM, None))
        return items

    @property
    def current_label(self) -> str:
        return server_label(self.app.settings.multiplayer_server)

    @property
    def busy(self) -> bool:
        """Offen oder am Prüfen: Dann bekommt die Liste alle Tasten."""
        return self.is_open or self.check is not None

    def open(self) -> None:
        current = self.app.settings.multiplayer_server
        addresses = [address for _, address in self.entries()]
        self.selected = next((i for i, a in enumerate(addresses) if a and _same(a, current)), 0)
        self.is_open, self.error, self.result = True, "", ""
        audio.play("menu_select")

    def close(self) -> None:
        if self.check is not None:
            self.check.cancel()
            self.check, self.checking = None, -1
        self.is_open, self.error = False, ""

    # ----------------------------------------------------------- Eingaben
    def handle_key(self, key: int) -> bool:
        """True, wenn die Taste hier verbraucht wurde."""
        if not self.busy:
            return False
        if self.check is not None:              # während der Prüfung geht nur Abbrechen
            if key in MENU_BACK:
                self.close()
            return True
        entries = self.entries()
        if key in MENU_UP or key in MENU_DOWN:
            self.selected = (self.selected + (-1 if key in MENU_UP else 1)) % len(entries)
            self.error = ""
            audio.play("menu_move")
        elif key in MENU_CONFIRM:
            self.choose(self.selected)
        elif key in MENU_BACK:
            self.close()
        return True

    def hover(self, index: int) -> None:
        if index != self.selected and self.check is None:
            self.selected, self.error = index, ""
            audio.play("menu_move")

    def choose(self, index: int) -> None:
        if self.check is not None:
            return
        self.selected = index
        address = self.entries()[index][1]
        audio.play("menu_select")
        if address is None:
            self.close()
            self.result = "custom"
        elif _same(address, self.app.settings.multiplayer_server):
            self.close()
        else:
            self.error = ""
            self.check, self.checking, self.target = (self.check_factory or ServerCheck)(address), index, address

    # -------------------------------------------------------------- Logik
    def update(self) -> None:
        if self.check is None:
            return
        self.check.update()
        if not self.check.done:
            return
        check = self.check
        self.check, self.checking = None, -1
        if not check.ok:
            self.error = check.message.upper()
            return
        settings = self.app.settings
        settings.multiplayer_server = self.target
        settings.apply()
        settings.save()
        self.is_open, self.result, self.notice = False, "changed", check.message.upper()

    # ----------------------------------------------------------- Zeichnen
    def draw_box(self, ui, font, rect, selected: bool = False, tick: int = 0) -> pygame.Rect:
        """Das zugeklappte Feld: "PI-WLAN  v". Ein Klick klappt die Liste auf."""
        rect = pygame.Rect(rect)
        hot = selected or mouse.hovered(rect) or self.is_open
        pygame.draw.rect(ui, pal.NIGHT if hot else pal.BLACK, rect)
        pygame.draw.rect(ui, pal.YELLOW if hot else pal.WHITE, rect, 1)
        label = self.current_label
        scale = 2 if len(label) <= 14 else 1
        font.draw(ui, label, (rect.left + 8, rect.centery - 7 * scale // 2), pal.YELLOW if hot else pal.WHITE,
                  scale=scale)
        _arrow(ui, rect.right - 14, rect.centery, pal.YELLOW if hot else pal.WHITE, up=self.is_open)
        if not self.busy:
            mouse.add(rect, action=self.open)
        return rect

    def draw_list(self, ui, font, anchor, tick: int) -> None:
        """Die aufgeklappte Liste direkt unter (oder, wenn kein Platz ist, über) 'anchor'."""
        if not self.busy:
            return
        anchor = pygame.Rect(anchor)
        entries = self.entries()
        width = max(anchor.width, 260)
        height = len(entries) * ROW_HEIGHT + 6 + (16 if self.error else 0)
        top = anchor.bottom + 2
        if top + height > ui.get_height() - 4:
            top = anchor.top - 2 - height
        box = pygame.Rect(min(anchor.left, ui.get_width() - width - 4), top, width, height)
        mouse.add(ui.get_rect(), keys=(pygame.K_ESCAPE,))      # daneben klicken = zuklappen
        pygame.draw.rect(ui, pal.BLACK, box)
        pygame.draw.rect(ui, pal.YELLOW, box, 2)
        for i, (label, address) in enumerate(entries):
            row = pygame.Rect(box.left + 3, box.top + 3 + i * ROW_HEIGHT, box.width - 6, ROW_HEIGHT)
            chosen = i == self.selected
            if chosen:
                pygame.draw.rect(ui, pal.NIGHT, row)
            color = pal.YELLOW if chosen else pal.WHITE if address else pal.GREY
            font.draw(ui, label, (row.left + 8, row.top + 2), color, scale=2 if len(label) <= 14 else 1)
            if i == self.checking:
                dots = "." * (1 + (tick // 20) % 3)
                font.draw(ui, f"PRÜFE{dots}", (row.right - 6, row.top + 5), pal.GREEN, align="right")
            elif address and label != address:
                font.draw(ui, address, (row.right - 6, row.top + 5), pal.GREY, align="right")
            if _same(address or "", self.app.settings.multiplayer_server):
                pygame.draw.rect(ui, pal.GREEN, (row.left + 1, row.top + 3, 3, ROW_HEIGHT - 6))
            if self.check is None:
                mouse.add(row, hover=lambda i=i: self.hover(i), action=lambda i=i: self.choose(i))
        if self.error:
            font.draw(ui, self.error, (box.centerx, box.bottom - 15), pal.RED, align="center")


def _arrow(ui, x: int, y: int, color, up: bool = False) -> None:
    """Kleines Dreieck (zu = nach unten, offen = nach oben)."""
    points = [(x - 5, y + 3), (x + 5, y + 3), (x, y - 3)] if up else [(x - 5, y - 2), (x + 5, y - 2), (x, y + 4)]
    pygame.draw.polygon(ui, color, points)
