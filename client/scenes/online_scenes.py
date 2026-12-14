"""Mehrspieler-Bildschirme: Name (Konto), Menü, Party erstellen, Beitreten (Code oder öffentliche Liste),
Server-Adresse (aus den Einstellungen), Warteraum, Turnier, Online-Kampf und Ergebnis.

    (beim ersten Mal: Namen beim Server registrieren ->) Mehrspieler-Menü
        -> Spind (client/scenes/locker_scene.py): Accessoires mit Kronen kaufen und anziehen
        -> Party erstellen (Duell/Turnier, privat/öffentlich) -> Warteraum
        -> Party beitreten: Code eintippen ODER öffentliche Party anklicken -> Warteraum
    Duell:   Warteraum -> Online-Kampf -> Ergebnis -> Revanche / Gegner entfernen / verlassen
    Turnier: Warteraum (Ersteller kann Spieler entfernen) -> Turnierbaum -> Online-Kampf
             -> Ergebnis -> Turnierbaum -> ... -> Sieger

Im Online-Kampf rechnet NICHT dieses Spiel den Kampf, sondern der Mehrspieler-Server.
Die Szene schickt nur Tastendrücke und zeichnet den Zustand, den der Server schickt.
"""

from __future__ import annotations

import time

import pygame

from client import audio, clipboard, mouse
from client.multiplayer import MultiplayerClient, ServerCheck
from client.render import palette as pal
from client.render.effects import Effects
from client.render.hud import UI_HEIGHT, UI_WIDTH, Hud, dim, panel
from client.scenes.base import (MENU_BACK, MENU_CONFIRM, MENU_DOWN, MENU_UP, Menu, Scene,
                                draw_back_button, draw_button, option_row_spots)
from client.scenes.fight_scene import FIGHT_BANNER_TICKS, FightScene, build_key_map, play_sounds
from client.scenes.minigame import MinigameOverlay, draw_buffs
from client.scenes.result_scene import ResultScene
from client.settings import valid_address
from shared import config, netplay, player_colors
from shared.actions import Action
from shared.engine import Engine, EventKind

ONLINE_SKINS = ("player", "player2")     # zwei Menschen: blauer und roter Boxer
NOTICE_TICKS = 240                       # so lange steht eine Meldung, bevor es zurück geht
REMATCH_DECLINED = "DER GEGNER HAT DIE REVANCHE ABGELEHNT"
SIDE_SWAP = {Action.STEP_FORWARD: Action.STEP_BACK, Action.STEP_BACK: Action.STEP_FORWARD}
MENU_LEFT = (pygame.K_LEFT, pygame.K_a)
MENU_RIGHT = (pygame.K_RIGHT, pygame.K_d)
MODE_LABELS = {"duel": "DUELL", "tournament": "TURNIER"}
CHALLENGE_MESSAGES = ("challenge_wrong", "challenge_over")
OLD_SERVER = "DIESER SERVER IST ZU ALT DAFÜR (BITTE AKTUALISIEREN)"
KICKED = "DU WURDEST AUS DER PARTY ENTFERNT"
CTRL = pygame.KMOD_CTRL
BAD_LOGIN = "Anmeldung fehlgeschlagen"        # wie server/accounts.py
ACCOUNT_LOST = "DEIN KONTO GIBT ES NICHT MEHR - BITTE NAMEN NEU WÄHLEN"
ACCOUNT_REFRESH_TICKS = 10 * config.TICKS_PER_SECOND


def open_multiplayer(app) -> Scene:
    """Einstieg vom Titelbildschirm: Beim allerersten Mal wird zuerst der Name registriert."""
    if not app.settings.registered:
        return NameScene(app, first=True)
    return MultiplayerMenuScene(app)


def new_client(address: str) -> MultiplayerClient:
    """Baut die Verbindung (Tests ersetzen diese Funktion durch einen Server ohne Netz)."""
    return MultiplayerClient(address)


def connect(app, factory=None, login: bool = True):
    """Neue Verbindung zum Mehrspieler-Server. Mit Konto meldet sich das Spiel als Erstes an
    (der Server antwortet mit "account" – Kronen, Krone, Accessoires)."""
    client = (factory or new_client)(config.MULTIPLAYER_SERVER)
    settings = app.settings
    if login and settings.registered:
        client.send({"type": "login", "name": settings.player_name, "token": settings.account_token})
    return client


def account_reply(app, message: dict) -> str:
    """Verarbeitet "account" / "account_error" vom Server und merkt sich den Stand.
    Gibt eine Fehlermeldung zurück, wenn das Konto ungültig ist (dann muss man neu registrieren)."""
    settings = app.settings
    if message.get("type") == "account":
        settings.remember_account(message)
        settings.save()
        return ""
    if message.get("message") == BAD_LOGIN:
        settings.forget_account()
        settings.save()
        return ACCOUNT_LOST
    return ""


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
        app.party_options = {"mode": "duel", "public": False, "size": config.TOURNAMENT_SIZES[0],
                             "powerups": False}
    return app.party_options


# ---------------------------------------------------------------------------
class MultiplayerMenuScene(Scene):
    music = "menu"

    def __init__(self, app, notice: str = "", client_factory=None):
        super().__init__(app)
        self.menu = Menu([("PARTY ERSTELLEN", "create"), ("PARTY BEITRETEN", "join"),
                          ("SPIND", "locker")])
        self.notice = notice      # kurze Meldung, z. B. nach erfolgreicher Server-Prüfung
        # Kurz anmelden, um den aktuellen Kronen-Stand zu holen (danach wieder trennen)
        self.client_factory = client_factory
        self.account_client = connect(app, client_factory) if app.settings.registered else None

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "create":
            self.next_scene = CreatePartyScene(self.app)
        elif choice == "join":
            self.next_scene = JoinScene(self.app)
        elif choice == "locker":
            from client.scenes.locker_scene import LockerScene
            self.next_scene = LockerScene(self.app, client_factory=self.client_factory)
        elif event.key in MENU_BACK:
            from client.scenes.menus import TitleScene
            self.next_scene = TitleScene(self.app)
        if self.next_scene is not None:
            self._close_account_client()

    def _close_account_client(self) -> None:
        if self.account_client is not None:
            self.account_client.close()
            self.account_client = None

    def update(self) -> None:
        super().update()
        if not self.app.settings.registered:              # Konto ungültig geworden
            self._close_account_client()
            scene = NameScene(self.app, first=True)
            scene.error = ACCOUNT_LOST
            self.next_scene = scene
            return
        client = self.account_client
        if client is None:
            return
        for message in client.poll():
            if message.get("type") in ("account", "account_error"):
                account_reply(self.app, message)
                self._close_account_client()
                return
        if client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED)                 or self.tick > ACCOUNT_REFRESH_TICKS:
            self._close_account_client()

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        font.draw(ui, "MEHRSPIELER", (UI_WIDTH // 2, 14), pal.YELLOW, scale=5, align="center")
        font.draw(ui, "DUELLE UND TURNIERE ÜBER DAS NETZWERK", (UI_WIDTH // 2, 62), pal.WHITE,
                  align="center")
        draw_back_button(ui, font)
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 140, 80, 280, 100))
        self.menu.draw(ui, font, UI_WIDTH // 2, 94, self.tick, gap=28)
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 160, 196, 320, 62), border=pal.SLATE)
        settings = self.app.settings
        crown = "   KRONE: JA!" if settings.crown else ""
        font.draw(ui, f"DEIN NAME: {settings.player_name}   KRONEN: {settings.crowns}{crown}",
                  (UI_WIDTH // 2, 204), pal.YELLOW if settings.crown else pal.WHITE, align="center")
        font.draw(ui, f"SERVER: {config.MULTIPLAYER_SERVER}", (UI_WIDTH // 2, 218), pal.GREY,
                  align="center")
        font.draw(ui, "(SERVER ÄNDERN: TITELMENÜ - EINSTELLUNGEN)", (UI_WIDTH // 2, 232), pal.SLATE,
                  align="center")
        if self.notice and self.tick < 6 * config.TICKS_PER_SECOND:
            font.draw(ui, self.notice, (UI_WIDTH // 2, 266), pal.GREEN, align="center")


# ---------------------------------------------------------------------------
class CreatePartyScene(Scene):
    """Party erstellen: Duell oder Turnier, privat oder öffentlich."""

    music = "menu"
    ROWS = ("mode", "public", "size", "powerups", "create")
    LABELS = {"mode": "ART", "public": "SICHTBARKEIT", "size": "PLÄTZE", "powerups": "POWER-UPS",
              "create": "ERSTELLEN"}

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
            else:
                self._change(row, 1)
        elif key in MENU_BACK:
            self.next_scene = MultiplayerMenuScene(self.app)

    def _select(self, index: int) -> None:
        if index != self.selected and not (self.ROWS[index] == "size" and self.options["mode"] == "duel"):
            self.selected = index
            audio.play("menu_move")

    def _change(self, row: str, step: int) -> None:
        options = self.options
        if row == "mode":
            options["mode"] = "tournament" if options["mode"] == "duel" else "duel"
        elif row == "public":
            options["public"] = not options["public"]
        elif row == "powerups":
            options["powerups"] = not options.get("powerups")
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
        if row == "powerups":
            return "< AN >" if options.get("powerups") else "< AUS >"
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
        if options.get("powerups"):
            lines.append("POWER-UPS: AB UND ZU EIN MINISPIEL-DUELL - DER SIEGER WIRD STÄRKER.")
        return lines

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "PARTY ERSTELLEN", (UI_WIDTH // 2, 16), pal.YELLOW, scale=4, align="center")
        draw_back_button(ui, font)
        box = pygame.Rect(100, 60, 440, 160)
        panel(ui, box)
        for i, row in enumerate(self.ROWS):
            y = box.top + 14 + i * 29
            disabled = row == "size" and self.options["mode"] == "duel"
            color = pal.SLATE if disabled else pal.YELLOW if i == self.selected else pal.WHITE
            if i == self.selected and (self.tick // 15) % 2 == 0:
                font.draw(ui, ">", (box.left + 12, y), pal.YELLOW, scale=2)
            font.draw(ui, self.LABELS[row], (box.left + 30, y), color, scale=2)
            value = font.draw(ui, self.value_text(row), (box.right - 16, y), color, scale=2, align="right")
            if not disabled:
                option_row_spots(pygame.Rect(box.left + 6, y - 7, box.width - 12, 29),
                                 value if self.value_text(row).startswith("<") else None,
                                 lambda i=i: self._select(i))
        info = pygame.Rect(60, 230, UI_WIDTH - 120, 70)
        panel(ui, info, border=pal.SLATE)
        for i, line in enumerate(self.explanation()):
            font.draw(ui, line, (UI_WIDTH // 2, info.top + 8 + i * 14), pal.GREY, align="center")
        font.draw(ui, "W/S: WÄHLEN   A/D: ÄNDERN   ENTER: OK   ESC: ZURÜCK",
                  (UI_WIDTH // 2, UI_HEIGHT - 22), pal.WHITE, align="center")


# ---------------------------------------------------------------------------
class NameScene(Scene):
    """Den eigenen Spielernamen wählen – EINMALIG: Der Server legt ein Konto an, der Name gehört
    dann nur diesem Spiel (Kronen und Spind hängen daran) und lässt sich nicht mehr ändern."""

    music = "menu"
    captures_keys = True
    TIMEOUT_TICKS = 10 * config.TICKS_PER_SECOND

    def __init__(self, app, first: bool = True, client_factory=None):
        super().__init__(app)
        self.first = first
        # Wer schon einen Namen hatte (ältere Version), bekommt ihn vorgeschlagen
        self.text = app.settings.player_name if app.settings.name_chosen else ""
        self.error = ""
        self.client_factory = client_factory
        self.client = None           # Verbindung, solange der Server den Namen prüft
        self.sent_tick = 0

    @property
    def waiting(self) -> bool:
        return self.client is not None

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key == pygame.K_ESCAPE:
            self._stop_waiting()
            from client.scenes.menus import TitleScene
            self.next_scene = TitleScene(self.app)
            return
        if self.waiting:
            return
        self.error = ""
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._register()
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

    def _register(self) -> None:
        name = netplay.clean_name(self.text, "")
        if not name:
            self.error = "DER NAME DARF NICHT LEER SEIN"
            return
        if len(name) < 2:
            self.error = "DER NAME BRAUCHT MINDESTENS 2 ZEICHEN"
            return
        audio.play("menu_select")
        self.client = connect(self.app, self.client_factory, login=False)
        self.client.send({"type": "register", "name": name})
        self.sent_tick = self.tick

    def _stop_waiting(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None

    def update(self) -> None:
        super().update()
        client = self.client
        if client is None:
            return
        for message in client.poll():
            kind = message.get("type")
            if kind == "account" and message.get("token"):
                self._registered(message)
                return
            if kind == "account_error":
                self.error = str(message.get("message", "FEHLER")).upper()
                self._stop_waiting()
                return
            if kind == "error":
                text = message.get("message", "FEHLER")
                self.error = OLD_SERVER if text == "Unbekannte Nachricht" else str(text).upper()
                self._stop_waiting()
                return
        if client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED):
            self.error = "SERVER NICHT ERREICHBAR - BITTE SPÄTER NOCHMAL"
            self._stop_waiting()
        elif self.tick - self.sent_tick > self.TIMEOUT_TICKS:
            self.error = "DER SERVER ANTWORTET NICHT - BITTE SPÄTER NOCHMAL"
            self._stop_waiting()

    def _registered(self, message: dict) -> None:
        settings = self.app.settings
        settings.player_name = netplay.clean_name(message.get("name"), settings.player_name)
        settings.account_token = str(message["token"])
        settings.account_server = settings.multiplayer_server.lower()   # Konto gilt nur hier
        settings.name_chosen = True
        settings.remember_account(message)
        settings.save()
        self._stop_waiting()
        audio.play("menu_select")
        self.next_scene = MultiplayerMenuScene(self.app, notice=f"HALLO {settings.player_name}!",
                                               client_factory=self.client_factory)

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "WIE HEISST DU?", (UI_WIDTH // 2, 30), pal.YELLOW, scale=4, align="center")
        font.draw(ui, "FÜR DEN MEHRSPIELER BRAUCHST DU EINEN EIGENEN NAMEN.",
                  (UI_WIDTH // 2, 74), pal.WHITE, align="center")
        font.draw(ui, "JEDEN NAMEN GIBT ES NUR EINMAL - ÄNDERN GEHT DANACH NICHT MEHR.", (UI_WIDTH // 2, 88),
                  pal.ORANGE, align="center")
        draw_back_button(ui, font)
        draw_button(ui, font, (UI_WIDTH // 2 - 60, 272, 120, 20), "PRÜFE ..." if self.waiting else "FESTLEGEN",
                    enabled=bool(self.text.strip()) and not self.waiting)
        box = pygame.Rect(UI_WIDTH // 2 - 150, 104, 300, 50)
        panel(ui, box)
        cursor = "_" if (self.tick // 20) % 2 == 0 and not self.waiting else " "
        font.draw(ui, self.text + cursor, (UI_WIDTH // 2, box.top + 14), pal.WHITE, scale=3, align="center")
        info = pygame.Rect(60, 170, UI_WIDTH - 120, 64)
        panel(ui, info, border=pal.SLATE)
        font.draw(ui, f"HÖCHSTENS {config.PLAYER_NAME_LENGTH} ZEICHEN: BUCHSTABEN, ZIFFERN, LEERZEICHEN, - UND _",
                  (UI_WIDTH // 2, info.top + 8), pal.GREY, align="center")
        font.draw(ui, "MIT DEM NAMEN SAMMELST DU KRONEN: +1 FÜR JEDEN SIEG ONLINE.",
                  (UI_WIDTH // 2, info.top + 21), pal.GREY, align="center")
        font.draw(ui, "DEINE FARBE (HANDSCHUHE UND NAME) LOST DER SERVER IN JEDER PARTY ZUFÄLLIG AUS.",
                  (UI_WIDTH // 2, info.top + 34), pal.GREY, align="center")
        if self.error:
            font.draw(ui, self.error, (UI_WIDTH // 2, info.top + 48), pal.RED, align="center")
        elif self.waiting:
            font.draw(ui, "DER SERVER PRÜFT DEN NAMEN ...", (UI_WIDTH // 2, info.top + 48), pal.GREEN,
                      align="center")
        font.draw(ui, "ENTER: FESTLEGEN   ENTF: LEEREN   ESC: ABBRECHEN",
                  (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")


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

    def __init__(self, app, check_factory=ServerCheck, back_to: str = "settings"):
        super().__init__(app)
        self.back_to = back_to              # wohin es danach geht ("settings" oder "multiplayer")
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
            self._back()
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._start_check()
        elif event.key == pygame.K_F2:        # Raspberry Pi mit eigenem WLAN
            self.text = config.PI_SERVER_ADDRESS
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
        self._back(notice=check.message.upper())

    def _back(self, notice: str = "") -> None:
        if self.back_to == "multiplayer":
            self.next_scene = MultiplayerMenuScene(self.app, notice=notice)
        else:
            from client.scenes.settings_scene import SettingsScene
            self.next_scene = SettingsScene(self.app, selected=SettingsScene.ROWS.index("server"),
                                            notice=notice)

    # ----------------------------------------------------------- Zeichnen
    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "SERVER-ADRESSE", (UI_WIDTH // 2, 30), pal.YELLOW, scale=4, align="center")
        draw_back_button(ui, font, "< ABBRECHEN" if self.check else "< ZURÜCK")
        if self.check is None:
            draw_button(ui, font, (40, 80, 110, 18), "EINFÜGEN", keys=((pygame.K_v, CTRL),))
            draw_button(ui, font, (UI_WIDTH // 2 - 85, 80, 150, 18), "PI-WLAN (F2)", keys=(pygame.K_F2,))
            draw_button(ui, font, (UI_WIDTH - 220, 80, 180, 18), "PRÜFEN UND SPEICHERN")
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
            font.draw(ui, "ESC: ABBRECHEN", (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")
            return
        font.draw(ui, "GLEICHER PC: 127.0.0.1:8766   IM NETZWERK: IP DES SERVER-PCS",
                  (UI_WIDTH // 2, 170), pal.GREY, align="center")
        font.draw(ui, f"IM INTERNET (FPS.MS): MEIN-SERVER.HOSTEDBYFPS.COM   PI-WLAN: {config.PI_SERVER_ADDRESS}",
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
class JoinScene(Scene):
    """Party beitreten – beides in einem Bildschirm:
    oben den 4-stelligen Code eintippen, unten eine öffentliche Party aus der Liste wählen."""

    music = "menu"
    REFRESH_TICKS = 2 * config.TICKS_PER_SECOND     # Liste alle 2 Sekunden neu abfragen
    VISIBLE_ROWS = 5
    CODE_BOX = (40, 46, 4)                          # Kästchen: Breite, Höhe, Schriftgröße

    def __init__(self, app, client: MultiplayerClient | None = None):
        super().__init__(app)
        self.client = client or connect(app)
        self.client.send({"type": "list"})
        self.code = ""
        self.rooms: list[dict] | None = None        # None = noch keine Antwort
        self.selected = 0
        self.error = ""
        self.info = ""

    @property
    def code_ready(self) -> bool:
        return len(self.code) == netplay.CODE_LENGTH

    # ----------------------------------------------------------- Eingaben
    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        key, char = event.key, getattr(event, "unicode", "") or ""
        self.info = ""
        if key == pygame.K_ESCAPE:
            _to_menu(self, self.client)
        elif key == pygame.K_BACKSPACE:
            self.code = self.code[:-1]
        elif key == pygame.K_DELETE:
            self.code = ""
        elif clipboard.is_shortcut(event, pygame.K_v):
            digits = "".join(c for c in clipboard.get_text() if c.isdigit())
            if digits:   # eingefügter Code ersetzt die bisherige Eingabe
                self.code = digits[:netplay.CODE_LENGTH]
                audio.play("menu_move")
            else:
                self.info = "IN DER ZWISCHENABLAGE IST KEIN CODE"
        elif char.isdigit():
            if len(self.code) < netplay.CODE_LENGTH:
                self.code += char
                audio.play("menu_move")
        elif key in MENU_UP or key in MENU_DOWN:
            if self.rooms:
                step = -1 if key in MENU_UP else 1
                self.selected = (self.selected + step) % len(self.rooms)
                audio.play("menu_move")
        elif key in MENU_CONFIRM:
            if self.code_ready:
                self._join(self.code)
            elif self.error:
                _to_menu(self, self.client)
            elif self.rooms:
                self._join(self.rooms[self.selected]["code"])
            else:
                self.info = "CODE EINTIPPEN ODER EINE ÖFFENTLICHE PARTY WÄHLEN"

    def _join(self, code: str) -> None:
        audio.play("menu_select")
        self.next_scene = LobbyScene(self.app, code=code, client=self.client)

    def _hover_room(self, index: int) -> None:
        if index != self.selected:
            self.selected = index
            audio.play("menu_move")

    # -------------------------------------------------------------- Logik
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
            elif kind in ("account", "account_error"):
                self.error = account_reply(self.app, message) or self.error
        if not self.error and self.client.state == MultiplayerClient.FAILED:
            self.error = (self.client.error or "Server nicht erreichbar").upper()
        elif not self.error and self.client.state == MultiplayerClient.CLOSED:
            self.error = "VERBINDUNG GETRENNT"

    # ----------------------------------------------------------- Zeichnen
    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world, boxers=False)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        dim(ui, 150)
        font.draw(ui, "PARTY BEITRETEN", (UI_WIDTH // 2, 10), pal.YELLOW, scale=4, align="center")
        draw_back_button(ui, font)
        self._draw_code_part(ui)
        self._draw_list_part(ui)
        if self.info:
            font.draw(ui, self.info, (UI_WIDTH // 2, UI_HEIGHT - 40), pal.ORANGE, align="center")
        hint = ("ENTER/ESC: ZURÜCK" if self.error else
                "ZIFFERN: CODE   W/S: PARTY WÄHLEN   ENTER: BEITRETEN   ESC: ZURÜCK")
        font.draw(ui, hint, (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")
        font.draw(ui, "ODER EINFACH MIT DER MAUS ANKLICKEN", (UI_WIDTH // 2, UI_HEIGHT - 13), pal.GREY,
                  align="center")

    def _draw_code_part(self, ui: pygame.Surface) -> None:
        font = self.app.font
        box = pygame.Rect(60, 50, UI_WIDTH - 120, 86)
        panel(ui, box)
        font.draw(ui, "MIT CODE", (box.left + 16, box.top + 12), pal.YELLOW, scale=2)
        font.draw(ui, "(PRIVATE UND", (box.left + 16, box.top + 36), pal.GREY)
        font.draw(ui, "ÖFFENTLICHE PARTYS)", (box.left + 16, box.top + 48), pal.GREY)
        width, height, scale = self.CODE_BOX
        _draw_code_boxes(ui, font, self.code, box.top + 20, cursor=(self.tick // 20) % 2 == 0,
                         size=width, height=height, scale=scale, center_x=box.centerx + 20)
        right = box.right - 118
        draw_button(ui, font, (right, box.top + 18, 104, 24), "BEITRETEN", enabled=self.code_ready)
        draw_button(ui, font, (right, box.top + 48, 104, 18), "EINFÜGEN", keys=((pygame.K_v, CTRL),))

    def _draw_list_part(self, ui: pygame.Surface) -> None:
        font = self.app.font
        box = pygame.Rect(60, 144, UI_WIDTH - 120, 168)
        panel(ui, box, border=pal.SLATE)
        font.draw(ui, "ÖFFENTLICHE PARTYS", (box.left + 16, box.top + 10), pal.YELLOW, scale=2)
        if not self.error:
            font.draw(ui, "AKTUALISIERT SICH VON SELBST", (box.right - 14, box.top + 14), pal.GREY,
                      align="right")
        columns = (box.left + 34, box.left + 140, box.left + 320, box.right - 20)
        top = box.top + 32
        for x, title, align in zip(columns, ("ART", "ERSTELLT VON", "SPIELER", "CODE"),
                                   ("left", "left", "left", "right")):
            font.draw(ui, title, (x, top), pal.GREY, align=align)
        pygame.draw.line(ui, pal.SLATE, (box.left + 12, top + 11), (box.right - 12, top + 11))
        middle = top + 50
        if self.error:
            font.draw(ui, self.error, (UI_WIDTH // 2, middle), pal.RED, align="center")
            font.draw(ui, f"SERVER: {config.MULTIPLAYER_SERVER}", (UI_WIDTH // 2, middle + 16), pal.GREY,
                      align="center")
            font.draw(ui, "(ÄNDERN: TITELMENÜ - EINSTELLUNGEN - SERVER)", (UI_WIDTH // 2, middle + 30),
                      pal.SLATE, align="center")
            return
        if self.rooms is None:
            dots = "." * (1 + (self.tick // 20) % 3)
            font.draw(ui, f"LADE LISTE {dots}", (UI_WIDTH // 2, middle), pal.GREEN, scale=2, align="center")
            return
        if not self.rooms:
            font.draw(ui, "GERADE WARTET KEINE ÖFFENTLICHE PARTY.", (UI_WIDTH // 2, middle), pal.WHITE,
                      align="center")
            font.draw(ui, "ERSTELLE SELBST EINE: PARTY ERSTELLEN - SICHTBARKEIT: ÖFFENTLICH",
                      (UI_WIDTH // 2, middle + 16), pal.GREY, align="center")
            return
        first = max(0, min(self.selected - self.VISIBLE_ROWS + 1, len(self.rooms) - self.VISIBLE_ROWS))
        for line, room in enumerate(self.rooms[first:first + self.VISIBLE_ROWS]):
            index, y = first + line, top + 20 + line * 22
            row = pygame.Rect(box.left + 8, y - 4, box.width - 16, 22)
            selected = index == self.selected and not self.code
            if mouse.hovered(row):
                pygame.draw.rect(ui, pal.NIGHT, row)
            color = pal.YELLOW if selected else pal.WHITE
            if selected and (self.tick // 15) % 2 == 0:
                font.draw(ui, ">", (box.left + 14, y), pal.YELLOW, scale=2)
            mode = font.draw(ui, MODE_LABELS.get(room.get("mode"), "?"), (columns[0], y), color, scale=2)
            if room.get("powerups"):
                font.draw(ui, "+PU", (mode.right + 4, y + 4), pal.GREEN)       # mit Power-ups
            font.draw(ui, str(room.get("host", "?")), (columns[1], y), color, scale=2)
            font.draw(ui, f"{room.get('players', '?')}/{room.get('size', '?')}", (columns[2], y), color,
                      scale=2)
            font.draw(ui, str(room.get("code", "")), (columns[3], y), color, scale=2, align="right")
            mouse.add(row, hover=lambda i=index: self._hover_room(i),
                      action=lambda code=room.get("code", ""): self._join(code))
        if len(self.rooms) > self.VISIBLE_ROWS:
            font.draw(ui, f"{self.selected + 1} VON {len(self.rooms)}  (MAUSRAD)",
                      (box.right - 14, box.bottom - 13), pal.GREY, align="right")


def _draw_code_boxes(ui, font, code: str, top: int, cursor: bool = False, size: int = 56,
                     height: int = 66, scale: int = 6, center_x: int = UI_WIDTH // 2) -> None:
    """Vier Kästchen mit den Ziffern des Party-Codes."""
    gap = size // 5
    left = center_x - (netplay.CODE_LENGTH * size + (netplay.CODE_LENGTH - 1) * gap) // 2
    text_top = (height - 7 * scale) // 2
    for i in range(netplay.CODE_LENGTH):
        box = pygame.Rect(left + i * (size + gap), top, size, height)
        pygame.draw.rect(ui, pal.BLACK, box)
        pygame.draw.rect(ui, pal.YELLOW if i < len(code) else pal.SLATE, box, 2)
        if i < len(code):
            font.draw(ui, code[i], (box.centerx, box.top + text_top), pal.WHITE, scale=scale, align="center")
        elif i == len(code) and cursor:
            font.draw(ui, "_", (box.centerx, box.top + text_top), pal.GREY, scale=scale, align="center")


# ---------------------------------------------------------------------------
class LobbyScene(Scene):
    """Warteraum: verbindet sich, erstellt eine Party (oder tritt bei) und wartet auf den Start.
    Bei einem Turnier geht es von hier direkt zum Turnier-Bildschirm (TournamentScene)."""

    music = "menu"

    def __init__(self, app, code: str | None = None, client: MultiplayerClient | None = None,
                 create: dict | None = None, resume: dict | None = None):
        super().__init__(app)
        self.joining = code is not None
        self.code = code or ""
        self.role = 1 if self.joining else 0
        self.public = bool(create and create.get("public"))
        self.powerups = bool(create and create.get("powerups"))
        self.client = client or connect(app)
        self.status = "VERBINDE MIT DEM SERVER ..."
        self.error = ""
        self.in_party = False
        self.copied_ticks = 0     # zeigt kurz "CODE KOPIERT!"
        name = app.settings.player_name
        self.color = (resume or {}).get("color")     # Farbe, die der Server ausgelost hat
        if resume is not None:
            # Schon in der Party (z. B. nach "Gegner entfernen"): nur wieder warten
            self.code, self.role, self.in_party = resume["code"], resume.get("role", 0), True
            self.public = bool(resume.get("public"))
            self.status = "WARTE AUF DEN MITSPIELER ..."
        elif self.joining:
            self.client.send({"type": "join", "code": code, "name": name})
        else:
            self.client.send({"type": "create", "name": name, **(create or {})})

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
                self.color = message.get("color", self.color)
                self.public = bool(message.get("public", self.public))
                self.powerups = bool(message.get("powerups", self.powerups))
                self.status = "WARTE AUF DEN MITSPIELER ..."
            elif kind == "tournament":
                audio.play("menu_select")
                self.next_scene = TournamentScene(self.app, self.client, message)
                return
            elif kind == "start":
                audio.play("menu_select")
                self.next_scene = OnlineFightScene(self.app, self.client, message["role"], self.code,
                                                   opponent=message.get("opponent"),
                                                   colors=message.get("colors"), outfits=message.get("outfits"))
                return
            elif kind == "error":
                self.error = message.get("message", "FEHLER").upper()
            elif kind == "opponent_left":
                self.error = "DER MITSPIELER IST GEGANGEN"
            elif kind == "kicked":
                self.error = KICKED
            elif kind in ("account", "account_error"):
                self.error = account_reply(self.app, message) or self.error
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
        draw_back_button(ui, font, "< ZURÜCK" if self.error else "< ABBRECHEN")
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
            draw_button(ui, font, (box.right - 96, box.top + 8, 86, 16), "KOPIEREN", keys=((pygame.K_c, CTRL),))
            visibility = ("ÖFFENTLICH: DIE PARTY STEHT AUCH IN DER LISTE." if self.public
                          else "PRIVAT: BEITRETEN GEHT NUR MIT DIESEM CODE.")
            if self.powerups:
                visibility += "   POWER-UPS: AN"
            font.draw(ui, visibility, (UI_WIDTH // 2, 198), pal.GREY, align="center")
        dots = "." * (1 + (self.tick // 20) % 3)
        font.draw(ui, self.status.rstrip(". ") + " " + dots, (UI_WIDTH // 2, 222), pal.GREEN,
                  scale=2, align="center")
        if self.color:
            font.draw(ui, f"DEINE FARBE: {player_colors.label(self.color)}", (UI_WIDTH // 2, 244),
                      player_colors.rgb(self.color), align="center")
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
        self.watch_choice = 0        # welcher laufende Kampf zum Zuschauen ausgewählt ist

    # ---------------------------------------------------------------- Abfragen
    def watchable(self) -> list[int]:
        """Laufende Kämpfe der aktuellen Runde, bei denen ich zuschauen kann (nicht mein eigener)."""
        state = self.state
        if state.get("state") != "running" or not state.get("rounds"):
            return []
        fixtures = state["rounds"][state.get("round", 0)]
        return [i for i, f in enumerate(fixtures)
                if f.get("live") and self.me not in (f.get("a"), f.get("b"))]

    def watch(self, index: int) -> None:
        """Zuschauen: Der Server schickt ab jetzt die Zustände dieses Kampfs."""
        audio.play("menu_select")
        self.client.send({"type": "watch", "fixture": index})
        self.next_scene = SpectateScene(self.app, self.client, self.state, index)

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
        elif self.state.get("state") == "running" and self.watchable() and \
                (event.key in MENU_UP or event.key in MENU_DOWN or event.key in MENU_CONFIRM):
            live = self.watchable()
            current = live.index(self.watch_choice) if self.watch_choice in live else 0
            if event.key in MENU_CONFIRM:
                self.watch(live[current])
            else:
                self.watch_choice = live[(current + (-1 if event.key in MENU_UP else 1)) % len(live)]
                audio.play("menu_move")
        elif event.key in MENU_CONFIRM and self.state.get("state") == "waiting" and self.is_host:
            if len(self.state.get("players", [])) >= 2:
                self.client.send({"type": "start_tournament"})
                audio.play("menu_select")
            else:
                self.notice = "ZUM STARTEN BRAUCHT ES MINDESTENS 2 SPIELER"

    def kick(self, name: str) -> None:
        """Nur der Ersteller, nur vor dem Start: einen Teilnehmer entfernen."""
        if self.is_host and self.state.get("state") == "waiting" and name != self.me:
            self.client.send({"type": "kick", "name": name})
            audio.play("menu_select")
            self.notice = f"{name} WURDE ENTFERNT"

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
                                                   round_name=message.get("round", ""),
                                                   colors=message.get("colors"), outfits=message.get("outfits"))
                return
            elif kind == "kicked":
                self.error = "DU WURDEST AUS DEM TURNIER ENTFERNT"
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
        draw_back_button(ui, font, "< ZURÜCK" if self.error else "< VERLASSEN")
        if not self.error:
            draw_button(ui, font, (UI_WIDTH - 94, 8, 86, 15), "CODE KOPIEREN", keys=((pygame.K_c, CTRL),))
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
                swatch = self.state.get("colors", {}).get(name)
                if swatch:
                    pygame.draw.rect(ui, player_colors.rgb(swatch), (x - 9, y, 4, 14))
                text = font.draw(ui, f"{slot + 1}. {name}{suffix}", (x, y), color, scale=2)
                if self.is_host and name != self.me:     # Ersteller: Teilnehmer entfernen
                    draw_button(ui, font, (text.right + 8, y - 1, 16, 16), "X",
                                action=lambda name=name: self.kick(name))
            else:
                font.draw(ui, f"{slot + 1}. ...", (x, y), pal.SLATE, scale=2)
        font.draw(ui, "* = ERSTELLER", (box.right - 14, box.bottom - 30), pal.GREY, align="right")
        if self.is_host and len(players) > 1:
            font.draw(ui, "X = SPIELER ENTFERNEN", (box.left + 14, box.bottom - 30), pal.GREY)
        dots = "." * (1 + (self.tick // 20) % 3)
        if self.is_host:
            draw_button(ui, font, (UI_WIDTH // 2 - 100, box.bottom - 20, 200, 16), "JETZT STARTEN (ENTER)",
                        enabled=len(players) >= 2)
            font.draw(ui, "FREIE PLÄTZE WERDEN FREILOSE", (UI_WIDTH // 2, box.bottom + 4), pal.GREY,
                      align="center")
        else:
            font.draw(ui, f"WARTE AUF DEN START {dots}", (UI_WIDTH // 2, box.bottom - 16), pal.GREEN,
                      align="center")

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
        watchable = self.watchable()
        choice = self.watch_choice if self.watch_choice in watchable else (watchable or [None])[0]
        for r, fixtures in enumerate(rounds):
            for i, (fixture, (cx, cy)) in enumerate(zip(fixtures, centers[r])):
                box = pygame.Rect(cx - box_w // 2, cy - box_h // 2, box_w, box_h)
                can_watch = r == self.state.get("round") and i in watchable
                self._draw_fixture(ui, fixture, box, selected=can_watch and i == choice)
                if can_watch:      # anklicken = zuschauen
                    mouse.add(box, hover=lambda i=i: setattr(self, "watch_choice", i),
                              action=lambda i=i: self.watch(i))

    def _draw_fixture(self, ui: pygame.Surface, fixture: dict, box: pygame.Rect, selected: bool = False) -> None:
        font = self.app.font
        live = fixture.get("live")
        border = pal.YELLOW if live and (selected or (self.tick // 15) % 2 == 0) else pal.SLATE
        pygame.draw.rect(ui, pal.NIGHT if selected else pal.BLACK, box)
        pygame.draw.rect(ui, border, box, 2 if selected else 1)
        pygame.draw.line(ui, pal.NIGHT, (box.left + 2, box.centery), (box.right - 3, box.centery))
        for slot, key in enumerate(("a", "b")):
            name = fixture.get(key)
            y = box.top + 4 + slot * 19
            if name is None:
                text = "FREILOS" if fixture.get("decided") else "?"
                font.draw(ui, text, (box.left + 6, y + 3), pal.SLATE, shadow=None)
                continue
            # Name in der Spielerfarbe (wie Handschuhe und Name im Kampf); wer verloren hat, wird grau
            swatch = self.state.get("colors", {}).get(name)
            lost = fixture.get("decided") and fixture.get("winner") not in (None, key)
            color = pal.SLATE if lost else player_colors.rgb(swatch) if swatch else pal.WHITE
            if swatch:
                pygame.draw.rect(ui, player_colors.rgb(swatch), (box.left + 4, y + 1, 3, 12))
            text = font.draw(ui, name, (box.left + 10, y), color, scale=2, shadow=None)
            if name == self.me:
                font.draw(ui, "(DU)", (text.right + 5, y + 4), pal.YELLOW, shadow=None)
        note = ("ZUSCHAUEN" if selected else "LÄUFT") if live else fixture.get("note", "")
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
        elif self.watchable():
            out = "DU BIST AUSGESCHIEDEN - " if not self.still_in() else ""
            text = f"{out}LAUFENDEN KAMPF ANKLICKEN (ODER ENTER) ZUM LIVE-ZUSCHAUEN"
            color = pal.ORANGE if out else pal.GREEN
        elif not self.still_in():
            text, color = "DU BIST AUSGESCHIEDEN - WARTE AUF DEN NÄCHSTEN KAMPF ZUM ZUSCHAUEN", pal.ORANGE
        else:
            text, color = "DIE ANDEREN KÄMPFE LAUFEN NOCH ...", pal.GREEN
        font.draw(ui, text, (UI_WIDTH // 2, 302), color, align="center")


# ---------------------------------------------------------------------------
class OnlineFightScene(FightScene):
    """Kampf Mensch gegen Mensch. Die Engine hier ist nur eine KOPIE des Server-Zustands."""

    skins = ONLINE_SKINS
    debug_available = False

    def __init__(self, app, client: MultiplayerClient, role: int, code: str,
                 opponent: str | None = None, tournament: dict | None = None, round_name: str = "",
                 colors: list | None = None, outfits: list | None = None):
        Scene.__init__(self, app)            # bewusst NICHT FightScene.__init__ (keine KI nötig)
        self.client = client
        # Spielerfarben (schickt der Server, links/rechts); färben Handschuhe, Hose und Namen
        self.set_looks(colors or ("blau", "rot"), outfits)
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
        self.minigame: MinigameOverlay | None = None   # Minispiel-Duell um ein Power-up
        self.buffs: list = [{}, {}]                     # was gerade wirkt (KRAFT, SCHILD)
        self.ping_ms: float | None = None    # Weg zum Server und zurück (gemessen, geglättet)
        self.left_bot = None

    def set_looks(self, colors, outfits=None) -> None:
        """Farben und Accessoires (Krone, Spind) beider Boxer, wie der Server sie schickt."""
        left, right = player_colors.resolve(*list(colors)[:2])
        outfits = list(outfits or ())[:2] + [[], []]
        self.color_keys = (left, right)
        self.outfits = (outfits[0] or [], outfits[1] or [])
        self.skins = (player_colors.skin_name("player", left, self.outfits[0]),
                      player_colors.skin_name("player2", right, self.outfits[1]))
        self.colors = (player_colors.rgb(left), player_colors.rgb(right))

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
        ping = f" - PING {self.ping_ms:.0f} MS" if self.ping_ms is not None else ""
        if self.tournament:
            return f"ONLINE - TURNIER {self.code} - {self.round_name}".rstrip(" -") + ping
        return f"ONLINE - PARTY {self.code}{ping}"

    # ----------------------------------------------------------- Eingaben
    def _action_for(self, key: int) -> Action | None:
        control = self.key_map.get(key)
        if control not in Action.__members__:
            return None
        action = Action[control]
        # Der rechte Boxer schaut nach links: "vor" und "zurück" tauschen, damit die Tasten
        # für beide Spieler dieselbe Richtung auf dem Bildschirm bedeuten.
        return SIDE_SWAP.get(action, action) if self.role == 1 else action

    @property
    def player_role(self) -> int | None:
        """Mit welchem Boxer spiele ich (None = ich schaue nur zu)."""
        return self.role

    @property
    def playing_minigame(self) -> bool:
        return self.minigame is not None and self.minigame.active

    @property
    def captures_keys(self) -> bool:
        """Beim Tippen im Minispiel gehört jede Taste dem Spiel (z. B. "M" ist nicht "Ton aus")."""
        return self.playing_minigame and not self.paused

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type not in (pygame.KEYDOWN, pygame.KEYUP) or self.notice:
            return
        if self.playing_minigame and not self.paused and event.type == pygame.KEYDOWN \
                and event.key != pygame.K_ESCAPE:
            self.minigame.handle_key(event)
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
        if self.minigame is not None:
            self.minigame.update()
            if self.minigame.finished:
                self.minigame = None
        if self.notice:
            self.notice_ticks -= 1
            if self.notice_ticks <= 0:
                self._leave_after_notice()
            return
        if self.tick % config.TICKS_PER_SECOND == 1:      # einmal pro Sekunde den Ping messen
            self.client.send({"type": "ping", "t": time.perf_counter()})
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
                self._fight_over()

    def _fight_over(self) -> None:
        """Der Kampf ist vorbei (und der K.O. war kurz zu sehen): weiter zum Ergebnis."""
        self.next_scene = OnlineResultScene(self.app, self.engine, self.names, self.client,
                                                    self.role, self.code, tournament=self.tournament,
                                                    opponent_wants=self.opponent_wants_rematch,
                                                    skins=self.skins, colors=self.colors)

    def _handle_message(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "state":
            self.buffs = message.get("pu") or [{}, {}]
            if self.minigame is not None and not self.minigame.active:
                self.minigame = None                     # der Kampf läuft wieder
            events = netplay.apply_snapshot(self.engine, message)
            self.effects.on_events(events, self.engine)
            play_sounds(events)
            if any(e.kind is EventKind.ROUND_START for e in events):
                self.fight_banner = FIGHT_BANNER_TICKS
        elif kind == "challenge":
            audio.play("bell")
            self.minigame = MinigameOverlay(message, self.player_role, self.client.send)
        elif kind in CHALLENGE_MESSAGES:
            if self.minigame is not None:
                self.minigame.on_message(message)
        elif kind == "pong":
            sent = message.get("t")
            if isinstance(sent, (int, float)):
                measured = (time.perf_counter() - sent) * 1000
                self.ping_ms = measured if self.ping_ms is None else 0.7 * self.ping_ms + 0.3 * measured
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
            if message.get("message") == "Unbekannte Nachricht":
                return                                   # älterer Server kennt "ping" nicht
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

    def my_color_hint(self) -> str:
        """"DU BIST ROT" – damit jeder sofort weiß, welcher Boxer er ist."""
        return f"DU BIST {player_colors.label(self.color_keys[self.role])}"

    def draw_ui(self, ui: pygame.Surface) -> None:
        if self.minigame is not None and not self.paused:
            FightScene.draw_ui(self, ui)
            draw_buffs(ui, self.app.font, self.buffs, self.tick)
            self.minigame.draw(ui, self.app.font, self.names, self.colors)
            return
        FightScene.draw_ui(self, ui)        # HUD, Effekte, Banner; "paused" zeichnet das Menü
        draw_buffs(ui, self.app.font, self.buffs, self.tick)
        intro = self.engine.phase.value == "INTRO" or self.tick < 4 * config.TICKS_PER_SECOND
        if intro and not self.notice and not isinstance(self, SpectateScene):
            box = pygame.Rect(UI_WIDTH // 2 - 110, 84, 220, 28)
            pygame.draw.rect(ui, pal.BLACK, box)
            pygame.draw.rect(ui, self.colors[self.role], box, 2)
            self.app.font.draw(ui, self.my_color_hint(), (box.centerx, box.top + 7), self.colors[self.role],
                               scale=2, align="center")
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
class SpectateScene(OnlineFightScene):
    """Live zuschauen bei einem Turnierkampf – z. B. nachdem man ausgeschieden ist.
    Man sieht den Kampf genau wie die Boxer (der Server schickt dieselben Zustände), drückt aber
    nichts. ESC (oder der Knopf) führt zurück zum Turnierbaum; beginnt der eigene Kampf, geht es
    direkt dorthin."""

    mouse_enabled = True

    def __init__(self, app, client: MultiplayerClient, tournament: dict, fixture_index: int):
        rounds = tournament.get("rounds") or [[{}]]
        fixtures = rounds[min(tournament.get("round", 0), len(rounds) - 1)]
        fixture = fixtures[fixture_index] if fixture_index < len(fixtures) else {}
        self.watch_names = (fixture.get("a") or "?", fixture.get("b") or "?")
        colors = tournament.get("colors", {})
        super().__init__(app, client, role=0, code=tournament.get("code", ""), tournament=tournament,
                         colors=[colors.get(name, default) for name, default
                                 in zip(self.watch_names, ("blau", "rot"))])
        self.fixture_index = fixture_index
        self.notice_to_bracket = True

    @property
    def names(self) -> tuple[str, str]:
        return self.watch_names

    @property
    def status_text(self) -> str:
        return f"LIVE - TURNIER {self.code} - DU SCHAUST ZU"

    @property
    def player_role(self) -> int | None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and (event.key in MENU_BACK or event.key in MENU_CONFIRM):
            self._back()

    def _back(self, notice: str = "") -> None:
        self.client.send({"type": "unwatch"})
        scene = TournamentScene(self.app, self.client, self.tournament)
        scene.notice = notice
        self.next_scene = scene

    def _fight_over(self) -> None:
        winner = self.engine.winner
        notice = f"{self.watch_names[winner]} HAT GEWONNEN" if winner is not None else "UNENTSCHIEDEN"
        self._back(notice)

    def _leave_after_notice(self) -> None:
        self._back()

    def _handle_message(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "watching":
            self.watch_names = tuple(message.get("names", self.watch_names))
            self.set_looks(message.get("colors") or self.color_keys, message.get("outfits"))
        elif kind == "start":                   # mein eigener Kampf beginnt
            audio.play("bell")
            self.next_scene = OnlineFightScene(self.app, self.client, message["role"], self.code,
                                               opponent=message.get("opponent"), tournament=self.tournament,
                                               round_name=message.get("round", ""),
                                               colors=message.get("colors"), outfits=message.get("outfits"))
        elif kind == "tournament":
            self.tournament = message
            fixtures = (message.get("rounds") or [[]])[message.get("round", 0)] if message.get("rounds") else []
            fixture = fixtures[self.fixture_index] if self.fixture_index < len(fixtures) else None
            if fixture and fixture.get("decided") and not self.engine.is_over:
                self._back("DER KAMPF WURDE OHNE K.O. ENTSCHIEDEN (AUFGABE)")
        elif kind == "error":
            self._back(message.get("message", "FEHLER").upper())
        elif kind != "forfeit_win":
            super()._handle_message(message)

    def draw_ui(self, ui: pygame.Surface) -> None:
        super().draw_ui(ui)
        font = self.app.font
        if self.notice:
            return
        draw_back_button(ui, font, "< TURNIERBAUM", pos=(8, UI_HEIGHT - 50))
        live = "LIVE" if (self.tick // 30) % 2 == 0 else ""
        box = pygame.Rect(UI_WIDTH // 2 - 70, 64, 140, 16)
        pygame.draw.rect(ui, pal.BLACK, box)
        font.draw(ui, f"{live:4}  ZUSCHAUER", (box.centerx, box.top + 5), pal.RED, align="center")


# ---------------------------------------------------------------------------
class OnlineResultScene(ResultScene):
    """Ergebnis eines Online-Kampfs.
    Duell:   Revanche (wenn beide wollen) oder Party verlassen.
    Turnier: weiter zum Turnierbaum (geht nach ein paar Sekunden auch von selbst)."""

    skins = ONLINE_SKINS
    AUTO_CONTINUE_TICKS = 6 * config.TICKS_PER_SECOND

    def __init__(self, app, engine: Engine, names, client: MultiplayerClient, role: int, code: str,
                 tournament: dict | None = None, opponent_wants: bool = False, skins=None, colors=None):
        super().__init__(app, engine, names, skins, colors)
        self.client, self.role, self.code = client, role, code
        self.tournament = tournament
        self.my_index = role
        if tournament:
            self.menu = Menu([("ZUM TURNIERBAUM", "bracket"), ("TURNIER VERLASSEN", "leave")])
        elif role == 0:     # Ersteller der Party: darf den Gegner entfernen
            self.menu = Menu([("REVANCHE", "rematch"), ("GEGNER ENTFERNEN", "kick"),
                              ("PARTY VERLASSEN", "leave")])
        else:
            self.menu = Menu([("REVANCHE", "rematch"), ("PARTY VERLASSEN", "leave")])
        self.waiting = False          # ich habe Revanche gewählt und warte auf den Gegner
        self.opponent_wants = opponent_wants   # der Gegner möchte eine Revanche
        self.kicking = False                   # ich habe "Gegner entfernen" gewählt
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
        elif choice == "kick":
            self.waiting = self.kicking = True   # bis der Server "party" schickt (wieder warten)
            self.client.send({"type": "kick"})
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
                    round_name=message.get("round", ""), colors=message.get("colors"), outfits=message.get("outfits"))
                return
            if kind == "tournament":
                self.tournament = message
            elif kind == "party":
                # Gegner entfernt: die Party wartet wieder auf einen neuen Mitspieler
                self.next_scene = LobbyScene(self.app, client=self.client, resume=message)
                return
            elif kind == "kicked":
                self.notice, self.notice_ticks = KICKED, NOTICE_TICKS
                self.menu = Menu([("ZURÜCK ZUM MENÜ", "leave")])
                self.waiting = self.opponent_wants = False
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
        elif self.kicking:
            text, color = "GEGNER WIRD ENTFERNT ...", pal.GREEN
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
