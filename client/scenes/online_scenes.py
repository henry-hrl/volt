"""Mehrspieler-Bildschirme: Menü, Party erstellen, öffentliche Partys, Name, Server-Adresse,
Code-Eingabe, Warteraum, Turnier, Online-Kampf und Ergebnis.

    Mehrspieler-Menü -> Party erstellen (Duell/Turnier, privat/öffentlich) -> Warteraum
                     -> Mit Code beitreten -> Code eingeben                 -> Warteraum
                     -> Öffentliche Partys -> Party auswählen               -> Warteraum
    Duell:   Warteraum -> Online-Kampf -> Ergebnis -> Revanche oder Party verlassen
    Turnier: Warteraum -> Turnierbaum -> Online-Kampf -> Ergebnis -> Turnierbaum -> ... -> Sieger

Im Online-Kampf rechnet NICHT dieses Spiel den Kampf, sondern der Mehrspieler-Server.
Die Szene schickt nur Tastendrücke und zeichnet den Zustand, den der Server schickt.
"""

from __future__ import annotations

import pygame

from client import audio, clipboard
from client.multiplayer import MultiplayerClient, ServerCheck
from client.render import palette as pal
from client.render.effects import Effects
from client.render.hud import UI_HEIGHT, UI_WIDTH, Hud, dim, panel
from client.scenes.base import MENU_BACK, MENU_CONFIRM, MENU_DOWN, MENU_UP, Menu, Scene
from client.scenes.fight_scene import FIGHT_BANNER_TICKS, FightScene, build_key_map, play_sounds
from client.scenes.result_scene import ResultScene
from client.settings import valid_address
from shared import config, netplay
from shared.actions import Action
from shared.engine import Engine, EventKind

ONLINE_SKINS = ("player", "player2")     # zwei Menschen: blauer und roter Boxer
NOTICE_TICKS = 240                       # so lange steht eine Meldung, bevor es zurück geht
REMATCH_DECLINED = "DER GEGNER HAT DIE REVANCHE ABGELEHNT"
SIDE_SWAP = {Action.STEP_FORWARD: Action.STEP_BACK, Action.STEP_BACK: Action.STEP_FORWARD}
MENU_LEFT = (pygame.K_LEFT, pygame.K_a)
MENU_RIGHT = (pygame.K_RIGHT, pygame.K_d)
MODE_LABELS = {"duel": "DUELL", "tournament": "TURNIER"}
OLD_SERVER = "DIESER SERVER IST ZU ALT DAFÜR (BITTE AKTUALISIEREN)"


def _arena(scene: Scene, world: pygame.Surface, boxers: bool = True) -> None:
    from client.scenes.menus import draw_arena
    draw_arena(scene, world, boxers=boxers)


def _to_menu(scene: Scene, client: MultiplayerClient | None = None) -> None:
    if client is not None:
        client.send({"type": "leave"})
        client.close()
    scene.next_scene = MultiplayerMenuScene(scene.app)


def _next_message(client) -> dict | None:
    """Holt genau EINE Nachricht des Servers ab (oder None).

    Wichtig beim Szenenwechsel: Kommen zwei Nachrichten gleichzeitig an (z. B. "Turnier-Stand"
    und direkt danach "dein Kampf beginnt"), verarbeitet die alte Szene nur die erste und
    wechselt. Die zweite bleibt hier liegen und wird von der NEUEN Szene abgeholt.
    """
    waiting = vars(client).setdefault("_waiting_messages", [])
    if not waiting:
        waiting.extend(client.poll())
    return waiting.pop(0) if waiting else None


def _party_options(app) -> dict:
    """Zuletzt gewählte Einstellungen für "Party erstellen" (bleiben bis zum Beenden erhalten)."""
    if not hasattr(app, "party_options"):
        app.party_options = {"mode": "duel", "public": False, "size": config.TOURNAMENT_SIZES[0]}
    return app.party_options


# ---------------------------------------------------------------------------
class MultiplayerMenuScene(Scene):
    music = "menu"

    def __init__(self, app, notice: str = ""):
        super().__init__(app)
        self.menu = Menu([("PARTY ERSTELLEN", "create"), ("MIT CODE BEITRETEN", "join"),
                          ("ÖFFENTLICHE PARTYS", "browse"), ("NAME ÄNDERN", "name"),
                          ("SERVER ÄNDERN", "server"), ("ZURÜCK", "back")])
        self.notice = notice      # kurze Meldung, z. B. nach erfolgreicher Server-Prüfung

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "create":
            self.next_scene = CreatePartyScene(self.app)
        elif choice == "join":
            self.next_scene = JoinCodeScene(self.app)
        elif choice == "browse":
            self.next_scene = BrowseScene(self.app)
        elif choice == "name":
            self.next_scene = NameScene(self.app)
        elif choice == "server":
            self.next_scene = ServerAddressScene(self.app)
        elif choice == "back" or event.key in MENU_BACK:
            from client.scenes.menus import TitleScene
            self.next_scene = TitleScene(self.app)

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        font.draw(ui, "MEHRSPIELER", (UI_WIDTH // 2, 14), pal.YELLOW, scale=5, align="center")
        font.draw(ui, "DUELLE UND TURNIERE ÜBER DAS NETZWERK", (UI_WIDTH // 2, 62), pal.WHITE,
                  align="center")
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 140, 80, 280, 148))
        self.menu.draw(ui, font, UI_WIDTH // 2, 92, self.tick)
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 140, 234, 280, 50), border=pal.SLATE)
        font.draw(ui, f"DEIN NAME: {self.app.settings.player_name}", (UI_WIDTH // 2, 242), pal.WHITE,
                  align="center")
        font.draw(ui, f"SERVER: {config.MULTIPLAYER_SERVER}", (UI_WIDTH // 2, 254), pal.GREY,
                  align="center")
        if self.notice and self.tick < 6 * config.TICKS_PER_SECOND:
            font.draw(ui, self.notice, (UI_WIDTH // 2, 268), pal.GREEN, align="center")


# ---------------------------------------------------------------------------
class CreatePartyScene(Scene):
    """Party erstellen: Duell oder Turnier, privat oder öffentlich."""

    music = "menu"
    ROWS = ("mode", "public", "size", "create", "back")
    LABELS = {"mode": "ART", "public": "SICHTBARKEIT", "size": "PLÄTZE", "create": "ERSTELLEN",
              "back": "ZURÜCK"}

    def __init__(self, app):
        super().__init__(app)
        self.options = _party_options(app)
        self.selected = 0

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        key, row = event.key, self.ROWS[self.selected]
        if key in MENU_UP or key in MENU_DOWN:
            step = -1 if key in MENU_UP else 1
            self.selected = (self.selected + step) % len(self.ROWS)
            if self.ROWS[self.selected] == "size" and self.options["mode"] == "duel":
                self.selected = (self.selected + step) % len(self.ROWS)   # Duell hat keine Plätze
            audio.play("menu_move")
        elif key in MENU_LEFT or key in MENU_RIGHT:
            self._change(row, -1 if key in MENU_LEFT else 1)
        elif key in MENU_CONFIRM:
            audio.play("menu_select")
            if row == "create":
                self.next_scene = LobbyScene(self.app, create=dict(self.options))
            elif row == "back":
                self.next_scene = MultiplayerMenuScene(self.app)
            else:
                self._change(row, 1)
        elif key in MENU_BACK:
            self.next_scene = MultiplayerMenuScene(self.app)

    def _change(self, row: str, step: int) -> None:
        options = self.options
        if row == "mode":
            options["mode"] = "tournament" if options["mode"] == "duel" else "duel"
        elif row == "public":
            options["public"] = not options["public"]
        elif row == "size":
            sizes = config.TOURNAMENT_SIZES
            options["size"] = sizes[(sizes.index(options["size"]) + step) % len(sizes)]
        else:
            return
        audio.play("menu_move")

    def value_text(self, row: str) -> str:
        options = self.options
        if row == "mode":
            return f"< {MODE_LABELS[options['mode']]} >"
        if row == "public":
            return "< ÖFFENTLICH >" if options["public"] else "< PRIVAT >"
        if row == "size":
            return f"< {options['size']} SPIELER >" if options["mode"] == "tournament" else "2 SPIELER"
        return ""

    def explanation(self) -> list[str]:
        options = self.options
        lines = []
        if options["mode"] == "duel":
            lines.append("DUELL: ZWEI SPIELER, EIN KAMPF, DANACH REVANCHE MÖGLICH.")
        else:
            lines.append("TURNIER: K.-O.-SYSTEM. WER VERLIERT, SCHEIDET AUS.")
            lines.append("ES STARTET, WENN ALLE PLÄTZE BESETZT SIND (ODER DU ES STARTEST).")
        if options["public"]:
            lines.append("ÖFFENTLICH: STEHT IN DER LISTE - JEDER KANN BEITRETEN.")
        else:
            lines.append("PRIVAT: BEITRETEN GEHT NUR MIT DEM 4-STELLIGEN CODE.")
        return lines

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "PARTY ERSTELLEN", (UI_WIDTH // 2, 16), pal.YELLOW, scale=4, align="center")
        box = pygame.Rect(100, 60, 440, 166)
        panel(ui, box)
        for i, row in enumerate(self.ROWS):
            y = box.top + 16 + i * 29
            disabled = row == "size" and self.options["mode"] == "duel"
            color = pal.SLATE if disabled else pal.YELLOW if i == self.selected else pal.WHITE
            if i == self.selected and (self.tick // 15) % 2 == 0:
                font.draw(ui, ">", (box.left + 12, y), pal.YELLOW, scale=2)
            font.draw(ui, self.LABELS[row], (box.left + 30, y), color, scale=2)
            font.draw(ui, self.value_text(row), (box.right - 16, y), color, scale=2, align="right")
        info = pygame.Rect(60, 236, UI_WIDTH - 120, 58)
        panel(ui, info, border=pal.SLATE)
        for i, line in enumerate(self.explanation()):
            font.draw(ui, line, (UI_WIDTH // 2, info.top + 10 + i * 14), pal.GREY, align="center")
        font.draw(ui, "W/S: WÄHLEN   A/D: ÄNDERN   ENTER: OK   ESC: ZURÜCK",
                  (UI_WIDTH // 2, UI_HEIGHT - 22), pal.WHITE, align="center")


# ---------------------------------------------------------------------------
class NameScene(Scene):
    """Den eigenen Spielernamen eintippen (erscheint im Kampf, im Turnierbaum und in der Liste)."""

    music = "menu"
    captures_keys = True

    def __init__(self, app):
        super().__init__(app)
        self.text = app.settings.player_name
        self.error = ""

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        self.error = ""
        if event.key == pygame.K_ESCAPE:
            self.next_scene = MultiplayerMenuScene(self.app)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._save()
        elif event.key == pygame.K_BACKSPACE:
            self.text = self.text[:-1]
        elif event.key == pygame.K_DELETE:
            self.text = ""
        elif clipboard.is_shortcut(event, pygame.K_v):
            self._type(clipboard.get_text())
        elif not getattr(event, "mod", 0) & (pygame.KMOD_CTRL | pygame.KMOD_META):
            self._type(event.unicode or "")

    def _type(self, chars: str) -> None:
        for char in chars.upper().replace("ß", "SS"):
            if char in netplay.NAME_CHARS and len(self.text) < config.PLAYER_NAME_LENGTH:
                self.text += char

    def _save(self) -> None:
        if not self.text.strip():
            self.error = "DER NAME DARF NICHT LEER SEIN"
            return
        settings = self.app.settings
        settings.player_name = netplay.clean_name(self.text)
        settings.save()
        audio.play("menu_select")
        self.next_scene = MultiplayerMenuScene(self.app, notice=f"NAME GESPEICHERT: {settings.player_name}")

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "DEIN NAME", (UI_WIDTH // 2, 30), pal.YELLOW, scale=4, align="center")
        box = pygame.Rect(UI_WIDTH // 2 - 150, 106, 300, 54)
        panel(ui, box)
        cursor = "_" if (self.tick // 20) % 2 == 0 else " "
        font.draw(ui, self.text + cursor, (UI_WIDTH // 2, box.top + 16), pal.WHITE, scale=3, align="center")
        info = pygame.Rect(60, 176, UI_WIDTH - 120, 56)
        panel(ui, info, border=pal.SLATE)
        font.draw(ui, f"HÖCHSTENS {config.PLAYER_NAME_LENGTH} ZEICHEN: BUCHSTABEN, ZIFFERN, LEERZEICHEN, - UND _",
                  (UI_WIDTH // 2, info.top + 10), pal.GREY, align="center")
        font.draw(ui, "DEIN NAME STEHT IM KAMPF, IM TURNIERBAUM UND BEI ÖFFENTLICHEN PARTYS.",
                  (UI_WIDTH // 2, info.top + 24), pal.GREY, align="center")
        if self.error:
            font.draw(ui, self.error, (UI_WIDTH // 2, info.top + 40), pal.RED, align="center")
        font.draw(ui, "ENTER: SPEICHERN   ENTF: LEEREN   ESC: ABBRECHEN", (UI_WIDTH // 2, UI_HEIGHT - 26),
                  pal.WHITE, align="center")


# ---------------------------------------------------------------------------
class BrowseScene(Scene):
    """Liste der öffentlichen Partys und Turniere. Auswählen und mit Enter beitreten."""

    music = "menu"
    REFRESH_TICKS = 2 * config.TICKS_PER_SECOND     # alle 2 Sekunden neu abfragen
    VISIBLE_ROWS = 8

    def __init__(self, app, client: MultiplayerClient | None = None):
        super().__init__(app)
        self.client = client or MultiplayerClient(config.MULTIPLAYER_SERVER)
        self.client.send({"type": "list"})
        self.rooms: list[dict] | None = None        # None = noch keine Antwort
        self.selected = 0
        self.error = ""

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key in MENU_BACK:
            _to_menu(self, self.client)
        elif self.error or not self.rooms:
            if event.key in MENU_CONFIRM and self.error:
                _to_menu(self, self.client)
        elif event.key in MENU_UP or event.key in MENU_DOWN:
            step = -1 if event.key in MENU_UP else 1
            self.selected = (self.selected + step) % len(self.rooms)
            audio.play("menu_move")
        elif event.key in MENU_CONFIRM:
            audio.play("menu_select")
            room = self.rooms[self.selected]
            self.next_scene = LobbyScene(self.app, code=room["code"], client=self.client)

    def update(self) -> None:
        super().update()
        if self.tick % self.REFRESH_TICKS == 0 and not self.error:
            self.client.send({"type": "list"})
        while (message := _next_message(self.client)) is not None:
            kind = message.get("type")
            if kind == "list":
                chosen = self.rooms[self.selected]["code"] if self.rooms else None
                self.rooms = list(message.get("rooms", []))
                codes = [room["code"] for room in self.rooms]
                # Auswahl bleibt auf derselben Party, auch wenn sich die Liste ändert
                self.selected = codes.index(chosen) if chosen in codes else 0
            elif kind == "error":
                text = message.get("message", "FEHLER")
                self.error = OLD_SERVER if text == "Unbekannte Nachricht" else text.upper()
        if not self.error and self.client.state == MultiplayerClient.FAILED:
            self.error = (self.client.error or "Server nicht erreichbar").upper()
        elif not self.error and self.client.state == MultiplayerClient.CLOSED:
            self.error = "VERBINDUNG GETRENNT"

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "ÖFFENTLICHE PARTYS", (UI_WIDTH // 2, 16), pal.YELLOW, scale=4, align="center")
        box = pygame.Rect(70, 60, 500, 236)
        panel(ui, box)
        columns = (box.left + 34, box.left + 150, box.left + 330, box.right - 20)
        for x, title, align in zip(columns, ("ART", "ERSTELLT VON", "SPIELER", "CODE"),
                                   ("left", "left", "left", "right")):
            font.draw(ui, title, (x, box.top + 12), pal.GREY, align=align)
        pygame.draw.line(ui, pal.SLATE, (box.left + 12, box.top + 24), (box.right - 12, box.top + 24))
        if self.error:
            font.draw(ui, self.error, (UI_WIDTH // 2, box.top + 90), pal.RED, align="center")
            font.draw(ui, f"SERVER: {config.MULTIPLAYER_SERVER}", (UI_WIDTH // 2, box.top + 108),
                      pal.GREY, align="center")
        elif self.rooms is None:
            dots = "." * (1 + (self.tick // 20) % 3)
            font.draw(ui, f"LADE LISTE {dots}", (UI_WIDTH // 2, box.top + 90), pal.GREEN, scale=2,
                      align="center")
            if self.tick > 5 * config.TICKS_PER_SECOND:
                font.draw(ui, "DER SERVER WACHT VIELLEICHT GERADE AUF - DAS KANN BIS ZU 1 MINUTE DAUERN.",
                          (UI_WIDTH // 2, box.top + 124), pal.GREY, align="center")
        elif not self.rooms:
            font.draw(ui, "GERADE WARTET KEINE ÖFFENTLICHE PARTY.", (UI_WIDTH // 2, box.top + 84),
                      pal.WHITE, align="center")
            font.draw(ui, "ERSTELLE SELBST EINE: PARTY ERSTELLEN - SICHTBARKEIT: ÖFFENTLICH",
                      (UI_WIDTH // 2, box.top + 102), pal.GREY, align="center")
        else:
            first = max(0, min(self.selected - self.VISIBLE_ROWS + 1, len(self.rooms) - self.VISIBLE_ROWS))
            for line, room in enumerate(self.rooms[first:first + self.VISIBLE_ROWS]):
                index, y = first + line, box.top + 36 + line * 24
                color = pal.YELLOW if index == self.selected else pal.WHITE
                if index == self.selected and (self.tick // 15) % 2 == 0:
                    font.draw(ui, ">", (box.left + 14, y), pal.YELLOW, scale=2)
                font.draw(ui, MODE_LABELS.get(room.get("mode"), "?"), (columns[0], y), color, scale=2)
                font.draw(ui, str(room.get("host", "?")), (columns[1], y), color, scale=2)
                font.draw(ui, f"{room.get('players', '?')}/{room.get('size', '?')}", (columns[2], y),
                          color, scale=2)
                font.draw(ui, str(room.get("code", "")), (columns[3], y), color, scale=2, align="right")
            if len(self.rooms) > self.VISIBLE_ROWS:
                font.draw(ui, f"{self.selected + 1} VON {len(self.rooms)}", (box.right - 14, box.bottom - 14),
                          pal.GREY, align="right")
        hint = "ENTER/ESC: ZURÜCK" if self.error else "W/S: WÄHLEN   ENTER: BEITRETEN   ESC: ZURÜCK"
        font.draw(ui, hint, (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")
        if not self.error:
            font.draw(ui, "DIE LISTE AKTUALISIERT SICH VON SELBST.", (UI_WIDTH // 2, UI_HEIGHT - 12),
                      pal.GREY, align="center")


# ---------------------------------------------------------------------------
class ServerAddressScene(Scene):
    """Adresse des Mehrspieler-Servers eingeben (tippen oder mit Strg+V einfügen).

    Gespeichert wird erst, wenn die Prüfung bestanden ist: Das Spiel verbindet sich mit der
    Adresse und fragt, ob dort wirklich ein KI-im-Ring-Server läuft (siehe ServerCheck).
    """

    music = "menu"
    captures_keys = True          # alle Tasten gehen an diese Szene (auch M)
    ALLOWED = "abcdefghijklmnopqrstuvwxyz0123456789.-:/"
    MAX_LENGTH = 48

    def __init__(self, app, check_factory=ServerCheck):
        super().__init__(app)
        self.text = app.settings.multiplayer_server
        self.error = ""
        self.info = ""                      # kurze Rückmeldung, z. B. "KOPIERT"
        self.check: ServerCheck | None = None
        self.check_ticks = 0
        self.check_factory = check_factory  # in Tests durch eine Attrappe ersetzbar

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if self.check is not None:           # während der Prüfung geht nur Abbrechen
            if event.key == pygame.K_ESCAPE:
                self.check.cancel()
                self.check, self.error = None, "PRÜFUNG ABGEBROCHEN"
            return
        self.info = ""
        if event.key == pygame.K_ESCAPE:
            self.next_scene = MultiplayerMenuScene(self.app)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._start_check()
        elif event.key == pygame.K_BACKSPACE:
            self.text = self.text[:-1]
        elif event.key == pygame.K_DELETE:
            self.text = ""
        elif clipboard.is_shortcut(event, pygame.K_v):
            self._paste()
        elif clipboard.is_shortcut(event, pygame.K_c) or clipboard.is_shortcut(event, pygame.K_x):
            if clipboard.set_text(self.text):
                self.info = "IN DIE ZWISCHENABLAGE KOPIERT"
            if event.key == pygame.K_x:
                self.text = ""
        elif not getattr(event, "mod", 0) & (pygame.KMOD_CTRL | pygame.KMOD_META):
            self._type((event.unicode or "").lower())

    def _type(self, chars: str) -> None:
        for char in chars:
            if char in self.ALLOWED and len(self.text) < self.MAX_LENGTH:
                self.text += char

    def _paste(self) -> None:
        """Fügt den Text aus der Zwischenablage ein (nur erlaubte Zeichen, ohne Leerzeichen)."""
        pasted = "".join(c for c in clipboard.get_text().strip().lower() if c in self.ALLOWED)
        if pasted:
            self._type(pasted)
            self.info = "EINGEFÜGT"
        else:
            self.info = "IN DER ZWISCHENABLAGE IST KEINE ADRESSE"

    # ------------------------------------------------------------ Prüfung
    def _start_check(self) -> None:
        if not valid_address(self.text):
            self.error = "UNGÜLTIGE ADRESSE (BEISPIEL: 192.168.1.20:8766)"
            return
        self.error = ""
        self.check = self.check_factory(self.text)
        self.check_ticks = 0

    def update(self) -> None:
        super().update()
        if self.check is None:
            return
        self.check_ticks += 1
        self.check.update()
        if not self.check.done:
            return
        check, self.check = self.check, None
        if not check.ok:
            self.error = check.message.upper()
            return
        settings = self.app.settings
        settings.multiplayer_server = self.text
        settings.apply()
        settings.save()
        audio.play("menu_select")
        self.next_scene = MultiplayerMenuScene(self.app, notice=check.message.upper())

    # ----------------------------------------------------------- Zeichnen
    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "SERVER-ADRESSE", (UI_WIDTH // 2, 30), pal.YELLOW, scale=4, align="center")
        box = pygame.Rect(40, 106, UI_WIDTH - 80, 44)
        panel(ui, box, border=pal.SLATE if self.check else pal.YELLOW)
        cursor = "_" if (self.tick // 20) % 2 == 0 and not self.check else " "
        scale = 2 if len(self.text) < 44 else 1
        font.draw(ui, self.text + cursor, (box.left + 12, box.top + (15 if scale == 2 else 19)),
                  pal.WHITE, scale=scale)
        # Dunkler Kasten hinter Hinweisen und Meldungen (sonst laufen die Ringseile durch den Text)
        panel(ui, pygame.Rect(40, 160, UI_WIDTH - 80, 84), border=pal.SLATE)
        if self.check is not None:
            dots = "." * (1 + (self.tick // 20) % 3)
            font.draw(ui, f"PRÜFE SERVER {dots}", (UI_WIDTH // 2, 176), pal.GREEN, scale=2,
                      align="center")
            if self.check_ticks > 5 * config.TICKS_PER_SECOND:
                font.draw(ui, "DER SERVER WACHT VIELLEICHT GERADE AUF - DAS KANN BIS ZU 1 MINUTE DAUERN.",
                          (UI_WIDTH // 2, 212), pal.GREY, align="center")
            font.draw(ui, "ESC: ABBRECHEN", (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")
            return
        font.draw(ui, "GLEICHER PC: 127.0.0.1:8766   IM NETZWERK: IP DES SERVER-PCS",
                  (UI_WIDTH // 2, 170), pal.GREY, align="center")
        font.draw(ui, "IM INTERNET (Z. B. RENDER): MEIN-SERVER.ONRENDER.COM",
                  (UI_WIDTH // 2, 184), pal.GREY, align="center")
        font.draw(ui, "BEIM SPEICHERN WIRD GEPRÜFT, OB DER SERVER ERREICHBAR IST.",
                  (UI_WIDTH // 2, 198), pal.GREY, align="center")
        if self.error:
            font.draw(ui, self.error, (UI_WIDTH // 2, 222), pal.RED, align="center")
        elif self.info:
            font.draw(ui, self.info, (UI_WIDTH // 2, 222), pal.GREEN, align="center")
        font.draw(ui, "STRG+V: EINFÜGEN   STRG+C: KOPIEREN   ENTF: LEEREN", (UI_WIDTH // 2, UI_HEIGHT - 40),
                  pal.GREY, align="center")
        font.draw(ui, "ENTER: PRÜFEN UND SPEICHERN   ESC: ABBRECHEN", (UI_WIDTH // 2, UI_HEIGHT - 26),
                  pal.WHITE, align="center")


# ---------------------------------------------------------------------------
class JoinCodeScene(Scene):
    """Den 4-stelligen Party-Code eintippen."""

    music = "menu"
    captures_keys = True

    def __init__(self, app):
        super().__init__(app)
        self.code = ""

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key == pygame.K_ESCAPE:
            self.next_scene = MultiplayerMenuScene(self.app)
        elif event.key == pygame.K_BACKSPACE:
            self.code = self.code[:-1]
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if len(self.code) == netplay.CODE_LENGTH:
                audio.play("menu_select")
                self.next_scene = LobbyScene(self.app, code=self.code)
        elif clipboard.is_shortcut(event, pygame.K_v):
            digits = "".join(c for c in clipboard.get_text() if c.isdigit())
            if digits:   # eingefügter Code ersetzt die bisherige Eingabe
                self.code = digits[:netplay.CODE_LENGTH]
                audio.play("menu_move")
        else:
            char = event.unicode or ""
            if char.isdigit() and len(self.code) < netplay.CODE_LENGTH:
                self.code += char
                audio.play("menu_move")

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "PARTY BEITRETEN", (UI_WIDTH // 2, 30), pal.YELLOW, scale=4, align="center")
        font.draw(ui, "CODE DES MITSPIELERS EINGEBEN:", (UI_WIDTH // 2, 92), pal.WHITE, align="center")
        _draw_code_boxes(ui, font, self.code, 120, cursor=(self.tick // 20) % 2 == 0)
        ready = len(self.code) == netplay.CODE_LENGTH
        font.draw(ui, "ENTER: BEITRETEN" if ready else "ZIFFERN TIPPEN", (UI_WIDTH // 2, 210),
                  pal.GREEN if ready else pal.GREY, scale=2, align="center")
        font.draw(ui, "STRG+V: EINFÜGEN   RÜCKTASTE: LÖSCHEN   ESC: ZURÜCK", (UI_WIDTH // 2, UI_HEIGHT - 26),
                  pal.WHITE, align="center")


def _draw_code_boxes(ui, font, code: str, top: int, cursor: bool = False) -> None:
    """Vier große Kästchen mit den Ziffern des Party-Codes."""
    size, gap = 56, 12
    left = UI_WIDTH // 2 - (netplay.CODE_LENGTH * size + (netplay.CODE_LENGTH - 1) * gap) // 2
    for i in range(netplay.CODE_LENGTH):
        box = pygame.Rect(left + i * (size + gap), top, size, 66)
        pygame.draw.rect(ui, pal.BLACK, box)
        pygame.draw.rect(ui, pal.YELLOW if i < len(code) else pal.SLATE, box, 2)
        if i < len(code):
            font.draw(ui, code[i], (box.centerx, box.top + 12), pal.WHITE, scale=6, align="center")
        elif i == len(code) and cursor:
            font.draw(ui, "_", (box.centerx, box.top + 12), pal.GREY, scale=6, align="center")


# ---------------------------------------------------------------------------
class LobbyScene(Scene):
    """Warteraum: verbindet sich, erstellt eine Party (oder tritt bei) und wartet auf den Start.
    Bei einem Turnier geht es von hier direkt zum Turnier-Bildschirm (TournamentScene)."""

    music = "menu"

    def __init__(self, app, code: str | None = None, client: MultiplayerClient | None = None,
                 create: dict | None = None):
        super().__init__(app)
        self.joining = code is not None
        self.code = code or ""
        self.role = 1 if self.joining else 0
        self.public = bool(create and create.get("public"))
        self.client = client or MultiplayerClient(config.MULTIPLAYER_SERVER)
        name = app.settings.player_name
        if self.joining:
            self.client.send({"type": "join", "code": code, "name": name})
        else:
            self.client.send({"type": "create", "name": name, **(create or {})})
        self.status = "VERBINDE MIT DEM SERVER ..."
        self.error = ""
        self.in_party = False
        self.copied_ticks = 0     # zeigt kurz "CODE KOPIERT!"

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key in MENU_BACK or (self.error and event.key in MENU_CONFIRM):
            _to_menu(self, self.client)
        elif clipboard.is_shortcut(event, pygame.K_c) and self.in_party and not self.joining:
            if clipboard.set_text(self.code):
                self.copied_ticks = 2 * config.TICKS_PER_SECOND
                audio.play("menu_select")

    def update(self) -> None:
        super().update()
        self.copied_ticks = max(0, self.copied_ticks - 1)
        while (message := _next_message(self.client)) is not None:
            kind = message.get("type")
            if kind == "party":
                self.code, self.role, self.in_party = message["code"], message["role"], True
                self.public = bool(message.get("public", self.public))
                self.status = "WARTE AUF DEN MITSPIELER ..."
            elif kind == "tournament":
                audio.play("menu_select")
                self.next_scene = TournamentScene(self.app, self.client, message)
                return
            elif kind == "start":
                audio.play("menu_select")
                self.next_scene = OnlineFightScene(self.app, self.client, message["role"], self.code,
                                                   opponent=message.get("opponent"))
                return
            elif kind == "error":
                self.error = message.get("message", "FEHLER").upper()
            elif kind == "opponent_left":
                self.error = "DER MITSPIELER IST GEGANGEN"
        if not self.error and self.client.state == MultiplayerClient.FAILED:
            self.error = (self.client.error or "Server nicht erreichbar").upper()
        elif not self.error and self.client.state == MultiplayerClient.CLOSED:
            self.error = "VERBINDUNG GETRENNT"

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        title = "PARTY BEITRETEN" if self.joining else "PARTY ERSTELLEN"
        font.draw(ui, title, (UI_WIDTH // 2, 30), pal.YELLOW, scale=4, align="center")
        if self.error:
            box = pygame.Rect(60, 112, UI_WIDTH - 120, 90)
            panel(ui, box, border=pal.SLATE)
            font.draw(ui, self.error, (UI_WIDTH // 2, box.top + 16), pal.RED, scale=2, align="center")
            font.draw(ui, f"SERVER: {config.MULTIPLAYER_SERVER}", (UI_WIDTH // 2, box.top + 50), pal.GREY,
                      align="center")
            font.draw(ui, "LÄUFT DER MEHRSPIELER-SERVER? STIMMT DIE ADRESSE?", (UI_WIDTH // 2, box.top + 64),
                      pal.GREY, align="center")
            font.draw(ui, "ENTER/ESC: ZURÜCK", (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE,
                      align="center")
            return
        box = pygame.Rect(60, 80, UI_WIDTH - 120, 186)
        panel(ui, box, border=pal.SLATE)
        if self.in_party and not self.joining:
            font.draw(ui, "DEIN PARTY-CODE:", (UI_WIDTH // 2, 92), pal.WHITE, align="center")
            _draw_code_boxes(ui, font, self.code, 108)
            if self.copied_ticks:
                font.draw(ui, "CODE KOPIERT!", (UI_WIDTH // 2, 184), pal.GREEN, align="center")
            else:
                font.draw(ui, "SAG DEINEM MITSPIELER DIESEN CODE.   STRG+C: KOPIEREN",
                          (UI_WIDTH // 2, 184), pal.GREY, align="center")
            visibility = ("ÖFFENTLICH: DIE PARTY STEHT AUCH IN DER LISTE." if self.public
                          else "PRIVAT: BEITRETEN GEHT NUR MIT DIESEM CODE.")
            font.draw(ui, visibility, (UI_WIDTH // 2, 198), pal.GREY, align="center")
        dots = "." * (1 + (self.tick // 20) % 3)
        font.draw(ui, self.status.rstrip(". ") + " " + dots, (UI_WIDTH // 2, 222), pal.GREEN,
                  scale=2, align="center")
        if not self.in_party and self.tick > 5 * config.TICKS_PER_SECOND:
            font.draw(ui, "DER SERVER WACHT VIELLEICHT GERADE AUF - DAS KANN BIS ZU 1 MINUTE DAUERN.",
                      (UI_WIDTH // 2, 248), pal.GREY, align="center")
        font.draw(ui, "ESC: ABBRECHEN", (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")


# ---------------------------------------------------------------------------
class TournamentScene(Scene):
    """Turnier: erst die Teilnehmerliste (Warten), dann der Turnierbaum.

    Der Server schickt bei jeder Änderung den kompletten Stand ("tournament"-Nachricht):
    Teilnehmer, alle Paarungen mit Ergebnis und am Ende den Sieger. Diese Szene zeichnet ihn nur.
    Beginnt der eigene Kampf ("start"-Nachricht), geht es in den Online-Kampf.
    """

    music = "menu"

    def __init__(self, app, client: MultiplayerClient, state: dict):
        super().__init__(app)
        self.client = client
        self.state = state
        self.received_tick = 0       # wann der Stand ankam (für den Countdown zur nächsten Runde)
        self.error = ""
        self.notice = ""
        self.copied_ticks = 0

    # ---------------------------------------------------------------- Abfragen
    @property
    def me(self) -> str:
        return self.state.get("you", "")

    @property
    def is_host(self) -> bool:
        return self.state.get("host") == self.me

    def seconds_to_next_round(self) -> int:
        elapsed = (self.tick - self.received_tick) // config.TICKS_PER_SECOND
        return max(0, int(self.state.get("next_in", 0)) - elapsed)

    def still_in(self) -> bool:
        """Bin ich noch im Turnier (also nicht ausgeschieden)?"""
        for fixtures in self.state.get("rounds", []):
            for fixture in fixtures:
                if fixture["decided"] and self.me in (fixture["a"], fixture["b"]):
                    winner = fixture[fixture["winner"]] if fixture["winner"] else None
                    if winner != self.me:
                        return False
        return True

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key in MENU_BACK or (self.error and event.key in MENU_CONFIRM):
            _to_menu(self, self.client)
        elif clipboard.is_shortcut(event, pygame.K_c):
            if clipboard.set_text(self.state.get("code", "")):
                self.copied_ticks = 2 * config.TICKS_PER_SECOND
                audio.play("menu_select")
        elif event.key in MENU_CONFIRM and self.state.get("state") == "waiting" and self.is_host:
            if len(self.state.get("players", [])) >= 2:
                self.client.send({"type": "start_tournament"})
                audio.play("menu_select")
            else:
                self.notice = "ZUM STARTEN BRAUCHT ES MINDESTENS 2 SPIELER"

    def update(self) -> None:
        super().update()
        self.copied_ticks = max(0, self.copied_ticks - 1)
        while (message := _next_message(self.client)) is not None:
            kind = message.get("type")
            if kind == "tournament":
                self.state, self.received_tick, self.notice = message, self.tick, ""
            elif kind == "start":
                audio.play("bell")
                self.next_scene = OnlineFightScene(self.app, self.client, message["role"],
                                                   self.state.get("code", ""),
                                                   opponent=message.get("opponent"),
                                                   tournament=self.state,
                                                   round_name=message.get("round", ""))
                return
            elif kind == "error":
                text = message.get("message", "FEHLER").upper()
                if text == "DAS TURNIER WURDE GESCHLOSSEN":
                    self.error = text
                else:
                    self.notice = text
        if not self.error and self.client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED):
            self.error = "VERBINDUNG ZUM SERVER VERLOREN"

    # ----------------------------------------------------------- Zeichnen
    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 170)
        state = self.state
        font.draw(ui, "TURNIER", (UI_WIDTH // 2, 8), pal.YELLOW, scale=4, align="center")
        visibility = "ÖFFENTLICH" if state.get("public") else "PRIVAT"
        copied = "   CODE KOPIERT!" if self.copied_ticks else ""
        font.draw(ui, f"CODE {state.get('code', '')}   {visibility}   DU: {self.me}{copied}",
                  (UI_WIDTH // 2, 44), pal.GREEN if self.copied_ticks else pal.GREY, align="center")
        if self.error:
            font.draw(ui, self.error, (UI_WIDTH // 2, 150), pal.RED, scale=2, align="center")
            font.draw(ui, "ENTER/ESC: ZURÜCK", (UI_WIDTH // 2, UI_HEIGHT - 16), pal.WHITE, align="center")
            return
        if state.get("state") == "waiting":
            self._draw_waiting(ui)
        else:
            self._draw_bracket(ui)
            self._draw_status_line(ui)
        if self.notice:
            font.draw(ui, self.notice, (UI_WIDTH // 2, UI_HEIGHT - 30), pal.ORANGE, align="center")
        font.draw(ui, "ESC: TURNIER VERLASSEN   STRG+C: CODE KOPIEREN", (UI_WIDTH // 2, UI_HEIGHT - 16),
                  pal.WHITE, align="center")

    def _draw_waiting(self, ui: pygame.Surface) -> None:
        font = self.app.font
        players, size = self.state.get("players", []), self.state.get("size", 4)
        box = pygame.Rect(120, 62, 400, 214)
        panel(ui, box)
        font.draw(ui, f"TEILNEHMER {len(players)}/{size}", (UI_WIDTH // 2, box.top + 12), pal.YELLOW,
                  scale=2, align="center")
        for slot in range(size):
            column, row = slot % 2, slot // 2
            x = box.left + 36 + column * 190
            y = box.top + 44 + row * 26
            if slot < len(players):
                name = players[slot]
                color = pal.YELLOW if name == self.me else pal.WHITE
                suffix = " *" if name == self.state.get("host") else ""
                font.draw(ui, f"{slot + 1}. {name}{suffix}", (x, y), color, scale=2)
            else:
                font.draw(ui, f"{slot + 1}. ...", (x, y), pal.SLATE, scale=2)
        font.draw(ui, "* = ERSTELLER", (box.right - 14, box.bottom - 30), pal.GREY, align="right")
        dots = "." * (1 + (self.tick // 20) % 3)
        if self.is_host:
            text = "ENTER: JETZT STARTEN (FREIE PLÄTZE WERDEN FREILOSE)"
            color = pal.GREEN if len(players) >= 2 else pal.GREY
        else:
            text, color = f"WARTE AUF DEN START {dots}", pal.GREEN
        font.draw(ui, text, (UI_WIDTH // 2, box.bottom - 16), color, align="center")

    def _draw_bracket(self, ui: pygame.Surface) -> None:
        """Der Turnierbaum: eine Spalte pro Runde, Linien verbinden die Paarungen."""
        font = self.app.font
        rounds = self.state.get("rounds", [])
        if not rounds:
            return
        panel(ui, pygame.Rect(8, 54, UI_WIDTH - 16, 240), border=pal.SLATE)
        area = pygame.Rect(16, 78, UI_WIDTH - 32, 210)
        column_width = area.width // len(rounds)
        box_w, box_h = min(210, column_width - 22), 40
        centers: list[list[tuple[int, int]]] = []
        for r, fixtures in enumerate(rounds):
            title = {1: "FINALE", 2: "HALBFINALE", 4: "VIERTELFINALE"}.get(len(fixtures), f"RUNDE {r + 1}")
            cx = area.left + r * column_width + column_width // 2
            color = pal.YELLOW if r == self.state.get("round") and self.state.get("state") == "running" \
                else pal.GREY
            font.draw(ui, title, (cx, 62), color, align="center")
            centers.append([(cx, area.top + int((i + 0.5) * area.height / len(fixtures)))
                            for i in range(len(fixtures))])
        for r in range(len(rounds) - 1):          # Verbindungslinien zur nächsten Runde
            for i, (x, y) in enumerate(centers[r]):
                nx, ny = centers[r + 1][i // 2]
                mid = (x + box_w // 2 + nx - box_w // 2) // 2
                pygame.draw.lines(ui, pal.SLATE, False,
                                  [(x + box_w // 2, y), (mid, y), (mid, ny), (nx - box_w // 2, ny)])
        for r, fixtures in enumerate(rounds):
            for fixture, (cx, cy) in zip(fixtures, centers[r]):
                self._draw_fixture(ui, fixture, pygame.Rect(cx - box_w // 2, cy - box_h // 2, box_w, box_h))

    def _draw_fixture(self, ui: pygame.Surface, fixture: dict, box: pygame.Rect) -> None:
        font = self.app.font
        live = fixture.get("live")
        border = pal.YELLOW if live and (self.tick // 15) % 2 == 0 else pal.SLATE
        pygame.draw.rect(ui, pal.BLACK, box)
        pygame.draw.rect(ui, border, box, 1)
        pygame.draw.line(ui, pal.NIGHT, (box.left + 2, box.centery), (box.right - 3, box.centery))
        for slot, key in enumerate(("a", "b")):
            name = fixture.get(key)
            y = box.top + 4 + slot * 19
            if name is None:
                text = "FREILOS" if fixture.get("decided") else "?"
                font.draw(ui, text, (box.left + 6, y + 3), pal.SLATE, shadow=None)
                continue
            if fixture.get("decided"):
                color = pal.GREEN if fixture.get("winner") == key else pal.SLATE
            else:
                color = pal.WHITE
            if name == self.me:
                color = pal.YELLOW if not fixture.get("decided") or fixture.get("winner") == key else pal.ORANGE
            font.draw(ui, name, (box.left + 6, y), color, scale=2, shadow=None)
        note = "LÄUFT" if live else fixture.get("note", "")
        if note and note != "FREILOS":
            font.draw(ui, note, (box.right - 5, box.top + 16), pal.YELLOW if live else pal.GREY,
                      align="right", shadow=None)

    def _draw_status_line(self, ui: pygame.Surface) -> None:
        font = self.app.font
        state = self.state
        if state.get("state") == "finished":
            champion = state.get("champion") or "-"
            text = "DU HAST DAS TURNIER GEWONNEN!" if champion == self.me else f"TURNIERSIEGER: {champion}"
            color = pal.YELLOW if (self.tick // 20) % 2 == 0 else pal.WHITE
            font.draw(ui, text, (UI_WIDTH // 2, 300), color, scale=2, align="center")
            return
        seconds = self.seconds_to_next_round()
        if state.get("next_in") and seconds > 0:
            text, color = f"NÄCHSTE RUNDE IN {seconds}", pal.GREEN
        elif not self.still_in():
            text, color = "DU BIST AUSGESCHIEDEN - DU KANNST WEITER ZUSCHAUEN", pal.ORANGE
        else:
            text, color = "DIE ANDEREN KÄMPFE LAUFEN NOCH ...", pal.GREEN
        font.draw(ui, text, (UI_WIDTH // 2, 302), color, align="center")


# ---------------------------------------------------------------------------
class OnlineFightScene(FightScene):
    """Kampf Mensch gegen Mensch. Die Engine hier ist nur eine KOPIE des Server-Zustands."""

    skins = ONLINE_SKINS
    debug_available = False

    def __init__(self, app, client: MultiplayerClient, role: int, code: str,
                 opponent: str | None = None, tournament: dict | None = None, round_name: str = ""):
        Scene.__init__(self, app)            # bewusst NICHT FightScene.__init__ (keine KI nötig)
        self.client = client
        self.role = role                     # 0 = ich bin links, 1 = ich bin rechts
        self.code = code
        self.opponent = opponent             # Name des Gegners (ältere Server schicken keinen)
        self.tournament = tournament         # letzter Turnier-Stand (None = normales Duell)
        self.round_name = round_name
        self.key_map = build_key_map()
        self.engine = Engine()               # wird nie selbst gerechnet, nur vom Server befüllt
        self.effects = Effects()
        self.hud = Hud(app.font)
        self.show_states = False
        self.paused = False                  # hier: "Menü offen" – der Kampf läuft weiter!
        leave = "TURNIER VERLASSEN" if tournament else "PARTY VERLASSEN"
        self.pause_menu = Menu([("WEITER", "resume"), (leave, "leave")])
        self.fight_banner = 0
        self.end_timer = 0
        self.notice = ""                     # z. B. "GEGNER HAT DIE PARTY VERLASSEN"
        self.notice_ticks = 0
        self.notice_to_bracket = False       # nach der Meldung zurück zum Turnierbaum?
        self.opponent_wants_rematch = False  # kam schon während des K.O.-Bildschirms an
        self.left_bot = None

    @property
    def names(self) -> tuple[str, str]:
        if self.opponent is None:
            mine, other = "DU", "GEGNER"
        else:
            mine = (self.tournament or {}).get("you") or self.app.settings.player_name
            other = self.opponent
        return (mine, other) if self.role == 0 else (other, mine)

    @property
    def status_text(self) -> str:
        if self.tournament:
            return f"ONLINE - TURNIER {self.code} - {self.round_name}".rstrip(" -")
        return f"ONLINE - PARTY {self.code}"

    # ----------------------------------------------------------- Eingaben
    def _action_for(self, key: int) -> Action | None:
        control = self.key_map.get(key)
        if control not in Action.__members__:
            return None
        action = Action[control]
        # Der rechte Boxer schaut nach links: "vor" und "zurück" tauschen, damit die Tasten
        # für beide Spieler dieselbe Richtung auf dem Bildschirm bedeuten.
        return SIDE_SWAP.get(action, action) if self.role == 1 else action

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type not in (pygame.KEYDOWN, pygame.KEYUP) or self.notice:
            return
        action = self._action_for(event.key)
        if event.type == pygame.KEYUP:
            if action is not None:
                self.client.send({"type": "release", "action": action.value})
        elif self.paused:
            choice = self.pause_menu.handle_key(event.key)
            if choice == "resume" or event.key in MENU_BACK:
                self.paused = False
            elif choice == "leave":
                _to_menu(self, self.client)
        elif self.key_map.get(event.key) == "PAUSE":
            self.paused = True
            self.pause_menu.selected = 0
            self.client.send({"type": "release_all"})
        elif action is not None:
            self.client.send({"type": "press", "action": action.value})

    # -------------------------------------------------------------- Logik
    def update(self) -> None:
        Scene.update(self)
        self.effects.update()
        self.effects.hitstop = 0          # online hält nichts an (der Server gibt den Takt vor)
        self.hud.update(self.engine)
        self.fight_banner = max(0, self.fight_banner - 1)
        if self.notice:
            self.notice_ticks -= 1
            if self.notice_ticks <= 0:
                self._leave_after_notice()
            return
        while (message := _next_message(self.client)) is not None:
            self._handle_message(message)
            if self.next_scene is not None:
                return
        if self.client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED) and not self.notice:
            self._show_notice("VERBINDUNG ZUM SERVER VERLOREN")
        if self.engine.is_over and not self.notice:
            self.end_timer += 1
            if self.end_timer >= (config.KO_SCENE_DELAY_TICKS if self.engine.result_reason != "PUNKTE"
                                  else 120):
                self.next_scene = OnlineResultScene(self.app, self.engine, self.names, self.client,
                                                    self.role, self.code, tournament=self.tournament,
                                                    opponent_wants=self.opponent_wants_rematch)

    def _handle_message(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "state":
            events = netplay.apply_snapshot(self.engine, message)
            self.effects.on_events(events, self.engine)
            play_sounds(events)
            if any(e.kind is EventKind.ROUND_START for e in events):
                self.fight_banner = FIGHT_BANNER_TICKS
        elif kind == "tournament":
            self.tournament = message                    # Stand für später merken
        elif kind == "forfeit_win":
            self._show_notice("DER GEGNER HAT AUFGEGEBEN - DU BIST WEITER!", to_bracket=True)
        elif kind == "rematch_request":
            # Der Gegner ist schon im Ergebnis und will eine Revanche – ich sehe noch den K.O.
            self.opponent_wants_rematch = True
        elif kind == "opponent_left":
            # Nach dem Kampf heißt "gegangen": keine Revanche.
            self._show_notice(REMATCH_DECLINED if self.engine.is_over
                              else "DER GEGNER HAT DIE PARTY VERLASSEN")
        elif kind == "error":
            self._show_notice(message.get("message", "FEHLER").upper())

    def _show_notice(self, text: str, to_bracket: bool = False) -> None:
        self.notice, self.notice_ticks, self.notice_to_bracket = text, NOTICE_TICKS, to_bracket

    def _leave_after_notice(self) -> None:
        if self.notice_to_bracket and self.tournament:
            self.next_scene = TournamentScene(self.app, self.client, self.tournament)
        else:
            _to_menu(self, self.client)

    # ---------------------------------------------------------- Zeichnen
    def draw_screen(self, screen: pygame.Surface) -> None:
        """Keine DEBUG-Ansicht im Mehrspieler (es gibt hier keine KI)."""

    def draw_ui(self, ui: pygame.Surface) -> None:
        FightScene.draw_ui(self, ui)        # HUD, Effekte, Banner; "paused" zeichnet das Menü
        if self.notice:
            dim(ui)
            self.app.font.draw(ui, self.notice, (UI_WIDTH // 2, 150), pal.YELLOW, scale=2,
                               align="center")
            target = "ZURÜCK ZUM TURNIERBAUM ..." if self.notice_to_bracket and self.tournament \
                else "ZURÜCK ZUM MEHRSPIELER-MENÜ ..."
            self.app.font.draw(ui, target, (UI_WIDTH // 2, 184), pal.GREY, align="center")

    def _draw_pause_menu(self, ui: pygame.Surface, title: str = "MENÜ") -> None:
        FightScene._draw_pause_menu(self, ui, "MENÜ")


# ---------------------------------------------------------------------------
class OnlineResultScene(ResultScene):
    """Ergebnis eines Online-Kampfs.
    Duell:   Revanche (wenn beide wollen) oder Party verlassen.
    Turnier: weiter zum Turnierbaum (geht nach ein paar Sekunden auch von selbst)."""

    skins = ONLINE_SKINS
    AUTO_CONTINUE_TICKS = 6 * config.TICKS_PER_SECOND

    def __init__(self, app, engine: Engine, names, client: MultiplayerClient, role: int, code: str,
                 tournament: dict | None = None, opponent_wants: bool = False):
        super().__init__(app, engine, names)
        self.client, self.role, self.code = client, role, code
        self.tournament = tournament
        self.my_index = role
        if tournament:
            self.menu = Menu([("ZUM TURNIERBAUM", "bracket"), ("TURNIER VERLASSEN", "leave")])
        else:
            self.menu = Menu([("REVANCHE", "rematch"), ("PARTY VERLASSEN", "leave")])
        self.waiting = False          # ich habe Revanche gewählt und warte auf den Gegner
        self.opponent_wants = opponent_wants   # der Gegner möchte eine Revanche
        self.notice = ""
        self.notice_ticks = 0

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if self.notice:
            # Meldung (z. B. "Revanche abgelehnt") mit Enter/Esc sofort wegdrücken
            if event.key in MENU_CONFIRM or event.key in MENU_BACK:
                _to_menu(self, self.client)
            return
        if event.key == pygame.K_ESCAPE:
            _to_menu(self, self.client)
            return
        if self.waiting:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "rematch":
            self.waiting = True
            self.client.send({"type": "rematch"})
        elif choice == "bracket":
            self._to_bracket()
        elif choice == "leave":
            _to_menu(self, self.client)

    def _to_bracket(self) -> None:
        self.next_scene = TournamentScene(self.app, self.client, self.tournament)

    def update(self) -> None:
        super().update()
        if self.notice:
            self.notice_ticks -= 1
            if self.notice_ticks <= 0:
                _to_menu(self, self.client)
            return
        while (message := _next_message(self.client)) is not None:
            kind = message.get("type")
            if kind == "start":
                self.next_scene = OnlineFightScene(
                    self.app, self.client, message["role"], self.code,
                    opponent=message.get("opponent"), tournament=self.tournament,
                    round_name=message.get("round", ""))
                return
            if kind == "tournament":
                self.tournament = message
            elif kind == "rematch_request":
                self.opponent_wants = True
                audio.play("menu_select")
            elif kind == "opponent_left":
                # Im Duell heißt "gegangen" hier: keine Revanche (der Server löst die Party auf).
                text = "DER GEGNER HAT DIE PARTY VERLASSEN" if self.tournament else REMATCH_DECLINED
                self.notice, self.notice_ticks = text, NOTICE_TICKS
                self.waiting = self.opponent_wants = False
                self.menu = Menu([("ZURÜCK ZUM MENÜ", "leave")])   # Revanche gibt es nicht mehr
                audio.play("menu_move")
        if not self.notice and self.client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED):
            self.notice, self.notice_ticks = "VERBINDUNG ZUM SERVER VERLOREN", NOTICE_TICKS
        elif self.tournament and self.tick >= self.AUTO_CONTINUE_TICKS:
            self._to_bracket()

    def draw_ui(self, ui: pygame.Surface) -> None:
        super().draw_ui(ui)
        font = self.app.font
        if self.notice:
            text, color = self.notice, pal.YELLOW
        elif self.waiting:
            text, color = "REVANCHE ANGEFRAGT - WARTE AUF DEN GEGNER ...", pal.GREEN
        elif self.opponent_wants:
            text, color = "DER GEGNER WILL EINE REVANCHE! (ENTER = ANNEHMEN)", pal.ORANGE
        elif self.tournament:
            left = max(0, (self.AUTO_CONTINUE_TICKS - self.tick) // config.TICKS_PER_SECOND)
            text, color = f"WEITER ZUM TURNIERBAUM IN {left} ...", pal.GREY
        else:
            return
        box = pygame.Rect(UI_WIDTH // 2 - 160, 318, 320, 20)
        if self.notice:                      # zweite Zeile: wie es weitergeht
            box.height = 32
        pygame.draw.rect(ui, pal.BLACK, box)
        font.draw(ui, text, (UI_WIDTH // 2, 324), color, align="center")
        if self.notice:
            font.draw(ui, "ENTER: ZURÜCK ZUM MEHRSPIELER-MENÜ", (UI_WIDTH // 2, 337), pal.GREY,
                      align="center")
