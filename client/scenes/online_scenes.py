"""Mehrspieler-Bildschirme: Menü, Server-Adresse, Code-Eingabe, Warteraum, Online-Kampf, Ergebnis.

    Mehrspieler-Menü -> Party erstellen  -> Warteraum (zeigt den 4-stelligen Code)
                     -> Party beitreten  -> Code eingeben -> Warteraum
    Warteraum -> (beide da) -> Online-Kampf -> Ergebnis -> Revanche oder Party verlassen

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
from client.scenes.base import MENU_BACK, MENU_CONFIRM, Menu, Scene
from client.scenes.fight_scene import FIGHT_BANNER_TICKS, FightScene, build_key_map, play_sounds
from client.scenes.result_scene import ResultScene
from client.settings import valid_address
from shared import config, netplay
from shared.actions import Action
from shared.engine import Engine, EventKind

ONLINE_SKINS = ("player", "player2")     # zwei Menschen: blauer und roter Boxer
NOTICE_TICKS = 240                       # so lange steht eine Meldung, bevor es zurück geht
SIDE_SWAP = {Action.STEP_FORWARD: Action.STEP_BACK, Action.STEP_BACK: Action.STEP_FORWARD}


def _arena(scene: Scene, world: pygame.Surface, boxers: bool = True) -> None:
    from client.scenes.menus import draw_arena
    draw_arena(scene, world, boxers=boxers)


def _to_menu(scene: Scene, client: MultiplayerClient | None = None) -> None:
    if client is not None:
        client.send({"type": "leave"})
        client.close()
    scene.next_scene = MultiplayerMenuScene(scene.app)


# ---------------------------------------------------------------------------
class MultiplayerMenuScene(Scene):
    music = "menu"

    def __init__(self, app, notice: str = ""):
        super().__init__(app)
        self.menu = Menu([("PARTY ERSTELLEN", "create"), ("PARTY BEITRETEN", "join"),
                          ("SERVER ÄNDERN", "server"), ("ZURÜCK", "back")])
        self.notice = notice      # kurze Meldung, z. B. nach erfolgreicher Server-Prüfung

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        choice = self.menu.handle_key(event.key)
        if choice == "create":
            self.next_scene = LobbyScene(self.app)
        elif choice == "join":
            self.next_scene = JoinCodeScene(self.app)
        elif choice == "server":
            self.next_scene = ServerAddressScene(self.app)
        elif choice == "back" or event.key in MENU_BACK:
            from client.scenes.menus import TitleScene
            self.next_scene = TitleScene(self.app)

    def draw_world(self, world: pygame.Surface) -> None:
        _arena(self, world)

    def draw_ui(self, ui: pygame.Surface) -> None:
        font = self.app.font
        font.draw(ui, "MEHRSPIELER", (UI_WIDTH // 2, 24), pal.YELLOW, scale=5, align="center")
        font.draw(ui, "ZWEI SPIELER BOXEN ÜBER DAS NETZWERK", (UI_WIDTH // 2, 74), pal.WHITE,
                  align="center")
        panel(ui, pygame.Rect(UI_WIDTH // 2 - 120, 104, 240, 104))
        self.menu.draw(ui, font, UI_WIDTH // 2, 116, self.tick)
        font.draw(ui, f"SERVER: {config.MULTIPLAYER_SERVER}", (UI_WIDTH // 2, 222), pal.GREY,
                  align="center")
        if self.notice and self.tick < 6 * config.TICKS_PER_SECOND:
            font.draw(ui, self.notice, (UI_WIDTH // 2, 236), pal.GREEN, align="center")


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
    """Warteraum: verbindet sich, erstellt eine Party (oder tritt bei) und wartet auf den Start."""

    music = "menu"

    def __init__(self, app, code: str | None = None, client: MultiplayerClient | None = None):
        super().__init__(app)
        self.joining = code is not None
        self.code = code or ""
        self.role = 1 if self.joining else 0
        self.client = client or MultiplayerClient(config.MULTIPLAYER_SERVER)
        self.client.send({"type": "join", "code": code} if self.joining else {"type": "create"})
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
        for message in self.client.poll():
            kind = message.get("type")
            if kind == "party":
                self.code, self.role, self.in_party = message["code"], message["role"], True
                self.status = "WARTE AUF DEN MITSPIELER ..."
            elif kind == "start":
                audio.play("menu_select")
                self.next_scene = OnlineFightScene(self.app, self.client, message["role"], self.code)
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
            font.draw(ui, self.error, (UI_WIDTH // 2, 130), pal.RED, scale=2, align="center")
            font.draw(ui, f"SERVER: {config.MULTIPLAYER_SERVER}", (UI_WIDTH // 2, 164), pal.GREY,
                      align="center")
            font.draw(ui, "LÄUFT DER MEHRSPIELER-SERVER? STIMMT DIE ADRESSE?", (UI_WIDTH // 2, 178),
                      pal.GREY, align="center")
            font.draw(ui, "ENTER/ESC: ZURÜCK", (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE,
                      align="center")
            return
        if self.in_party and not self.joining:
            font.draw(ui, "DEIN PARTY-CODE:", (UI_WIDTH // 2, 92), pal.WHITE, align="center")
            _draw_code_boxes(ui, font, self.code, 112)
            if self.copied_ticks:
                font.draw(ui, "CODE KOPIERT!", (UI_WIDTH // 2, 192), pal.GREEN, align="center")
            else:
                font.draw(ui, "SAG DEINEM MITSPIELER DIESEN CODE.   STRG+C: KOPIEREN",
                          (UI_WIDTH // 2, 192), pal.GREY, align="center")
        dots = "." * (1 + (self.tick // 20) % 3)
        font.draw(ui, self.status.rstrip(". ") + " " + dots, (UI_WIDTH // 2, 216), pal.GREEN,
                  scale=2, align="center")
        if not self.in_party and self.tick > 5 * config.TICKS_PER_SECOND:
            font.draw(ui, "DER SERVER WACHT VIELLEICHT GERADE AUF - DAS KANN BIS ZU 1 MINUTE DAUERN.",
                      (UI_WIDTH // 2, 246), pal.GREY, align="center")
        font.draw(ui, "ESC: ABBRECHEN", (UI_WIDTH // 2, UI_HEIGHT - 26), pal.WHITE, align="center")


# ---------------------------------------------------------------------------
class OnlineFightScene(FightScene):
    """Kampf Mensch gegen Mensch. Die Engine hier ist nur eine KOPIE des Server-Zustands."""

    skins = ONLINE_SKINS
    debug_available = False

    def __init__(self, app, client: MultiplayerClient, role: int, code: str):
        Scene.__init__(self, app)            # bewusst NICHT FightScene.__init__ (keine KI nötig)
        self.client = client
        self.role = role                     # 0 = ich bin links, 1 = ich bin rechts
        self.code = code
        self.key_map = build_key_map()
        self.engine = Engine()               # wird nie selbst gerechnet, nur vom Server befüllt
        self.effects = Effects()
        self.hud = Hud(app.font)
        self.show_states = False
        self.paused = False                  # hier: "Menü offen" – der Kampf läuft weiter!
        self.pause_menu = Menu([("WEITER", "resume"), ("PARTY VERLASSEN", "leave")])
        self.fight_banner = 0
        self.end_timer = 0
        self.notice = ""                     # z. B. "GEGNER HAT DIE PARTY VERLASSEN"
        self.notice_ticks = 0
        self.left_bot = None

    @property
    def names(self) -> tuple[str, str]:
        return ("DU", "GEGNER") if self.role == 0 else ("GEGNER", "DU")

    @property
    def status_text(self) -> str:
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
                _to_menu(self, self.client)
            return
        for message in self.client.poll():
            self._handle_message(message)
        if self.client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED) and not self.notice:
            self._show_notice("VERBINDUNG ZUM SERVER VERLOREN")
        if self.engine.is_over and not self.notice:
            self.end_timer += 1
            if self.end_timer >= (config.KO_SCENE_DELAY_TICKS if self.engine.result_reason != "PUNKTE"
                                  else 120):
                self.next_scene = OnlineResultScene(self.app, self.engine, self.names, self.client,
                                                    self.role, self.code)

    def _handle_message(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "state":
            events = netplay.apply_snapshot(self.engine, message)
            self.effects.on_events(events, self.engine)
            play_sounds(events)
            if any(e.kind is EventKind.ROUND_START for e in events):
                self.fight_banner = FIGHT_BANNER_TICKS
        elif kind == "opponent_left":
            self._show_notice("DER GEGNER HAT DIE PARTY VERLASSEN")
        elif kind == "error":
            self._show_notice(message.get("message", "FEHLER").upper())

    def _show_notice(self, text: str) -> None:
        self.notice, self.notice_ticks = text, NOTICE_TICKS

    # ---------------------------------------------------------- Zeichnen
    def draw_screen(self, screen: pygame.Surface) -> None:
        """Keine DEBUG-Ansicht im Mehrspieler (es gibt hier keine KI)."""

    def draw_ui(self, ui: pygame.Surface) -> None:
        FightScene.draw_ui(self, ui)        # HUD, Effekte, Banner; "paused" zeichnet das Menü
        if self.notice:
            dim(ui)
            self.app.font.draw(ui, self.notice, (UI_WIDTH // 2, 150), pal.YELLOW, scale=2,
                               align="center")
            self.app.font.draw(ui, "ZURÜCK ZUM MEHRSPIELER-MENÜ ...", (UI_WIDTH // 2, 184),
                               pal.GREY, align="center")

    def _draw_pause_menu(self, ui: pygame.Surface, title: str = "MENÜ") -> None:
        FightScene._draw_pause_menu(self, ui, "MENÜ")


# ---------------------------------------------------------------------------
class OnlineResultScene(ResultScene):
    """Ergebnis eines Online-Kampfs: Revanche (wenn beide wollen) oder Party verlassen."""

    skins = ONLINE_SKINS

    def __init__(self, app, engine: Engine, names, client: MultiplayerClient, role: int, code: str):
        super().__init__(app, engine, names)
        self.client, self.role, self.code = client, role, code
        self.my_index = role
        self.menu = Menu([("REVANCHE", "rematch"), ("PARTY VERLASSEN", "leave")])
        self.waiting = False          # ich habe Revanche gewählt und warte auf den Gegner
        self.opponent_wants = False   # der Gegner möchte eine Revanche
        self.notice = ""
        self.notice_ticks = 0

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN or self.notice:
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
        elif choice == "leave":
            _to_menu(self, self.client)

    def update(self) -> None:
        super().update()
        if self.notice:
            self.notice_ticks -= 1
            if self.notice_ticks <= 0:
                _to_menu(self, self.client)
            return
        for message in self.client.poll():
            kind = message.get("type")
            if kind == "start":
                self.next_scene = OnlineFightScene(self.app, self.client, message["role"], self.code)
                return
            if kind == "rematch_request":
                self.opponent_wants = True
                audio.play("menu_select")
            elif kind == "opponent_left":
                self.notice, self.notice_ticks = "DER GEGNER HAT DIE PARTY VERLASSEN", NOTICE_TICKS
        if not self.notice and self.client.state in (MultiplayerClient.FAILED, MultiplayerClient.CLOSED):
            self.notice, self.notice_ticks = "VERBINDUNG ZUM SERVER VERLOREN", NOTICE_TICKS

    def draw_ui(self, ui: pygame.Surface) -> None:
        super().draw_ui(ui)
        font = self.app.font
        if self.notice:
            text, color = self.notice, pal.YELLOW
        elif self.waiting:
            text, color = "WARTE AUF DEN GEGNER ...", pal.GREEN
        elif self.opponent_wants:
            text, color = "DER GEGNER WILL EINE REVANCHE!", pal.ORANGE
        else:
            return
        box = pygame.Rect(UI_WIDTH // 2 - 150, 318, 300, 20)
        pygame.draw.rect(ui, pal.BLACK, box)
        font.draw(ui, text, (UI_WIDTH // 2, 324), color, align="center")
