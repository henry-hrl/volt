"""Eigene Einstellungen: Lautstärke, Tastenbelegung und DEBUG-Ansicht.

Die Werte werden in "einstellungen.json" im Projektordner gespeichert und beim Start
geladen. apply() schreibt sie in shared/config.py zurück – so benutzt das ganze Spiel
automatisch die eigenen Einstellungen, ohne dass jede Stelle davon wissen muss.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from shared import config

# Die Werte aus config.py beim Programmstart = "Standard" (für "Standard wiederherstellen")
DEFAULT_CONTROLS = dict(config.CONTROLS)
DEFAULTS = {
    "sound_volume": config.SOUND_VOLUME,
    "music_volume": config.MUSIC_VOLUME,
    "debug_at_start": config.DEBUG_AT_START,
    "debug_size": config.DEBUG_SIZE,
    "player_name": "SPIELER",
}
RESERVED_KEYS = {"f11"}   # F11 bleibt immer Vollbild
# Ein Konto gilt nur auf EINEM Server (fps.ms, Raspberry Pi, ...). Diese Werte gehören zum Konto
# und werden beim Wechsel der Server-Adresse getauscht (siehe Settings.use_server).
ACCOUNT_FIELDS = ("player_name", "name_chosen", "account_token", "crowns", "crown", "owned", "outfit")


@dataclass
class Settings:
    sound_volume: float = DEFAULTS["sound_volume"]
    music_volume: float = DEFAULTS["music_volume"]
    debug_at_start: bool = DEFAULTS["debug_at_start"]
    debug_size: str = DEFAULTS["debug_size"]
    # Adresse des Mehrspieler-Servers. Erst beim Anlegen gelesen, weil die EXE beim Start
    # ihre eigene Voreinstellung setzt (siehe client/userdata.py).
    multiplayer_server: str = field(default_factory=lambda: config.MULTIPLAYER_SERVER_DEFAULT)
    player_name: str = DEFAULTS["player_name"]                 # Name im Mehrspieler-Modus
    name_chosen: bool = False     # hat der Spieler seinen Namen schon selbst eingegeben?
    tutorial_done: bool = False   # Tutorial gesehen (oder übersprungen)? Sonst startet es von selbst
    share_fights: bool = True     # Kämpfe gegen die KI an den Server schicken (Champion lernt daraus)
    # Spielerkonto auf dem Mehrspieler-Server: der Name gehört dann nur diesem Spiel.
    # Der Schlüssel ist wie ein Passwort – wer ihn hat, spielt unter diesem Namen.
    account_token: str = ""
    # Zuletzt vom Server gemeldeter Stand (damit Krone und Accessoires auch offline gegen die KI
    # zu sehen sind). outfit = im Spind ausgewählt (ohne Krone), siehe worn_outfit()
    crowns: int = 0
    crown: bool = False
    owned: list = field(default_factory=list)
    outfit: list = field(default_factory=list)
    account_server: str = ""      # zu welchem Server das Konto oben gehört
    saved_accounts: dict = field(default_factory=dict)   # Konten der anderen Server (Adresse -> Werte)

    @property
    def registered(self) -> bool:
        """Hat dieses Spiel ein Konto (einmaligen Namen) auf dem Mehrspieler-Server?"""
        return bool(self.account_token)

    def worn_outfit(self) -> list[str]:
        """Was der eigene Boxer trägt: Spind-Auswahl, als Turniersieger mit Krone."""
        from shared.accessories import clean_outfit
        return clean_outfit(self.outfit, self.owned, self.crown)
    controls: dict = field(default_factory=lambda: dict(DEFAULT_CONTROLS))

    # ------------------------------------------------------------ Laden/Speichern
    @classmethod
    def load(cls) -> "Settings":
        """Liest die Datei; fehlende oder kaputte Werte werden durch den Standard ersetzt."""
        settings = cls()
        try:
            data = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return settings
        settings.sound_volume = _volume(data.get("sound_volume"), settings.sound_volume)
        settings.music_volume = _volume(data.get("music_volume"), settings.music_volume)
        settings.debug_at_start = bool(data.get("debug_at_start", settings.debug_at_start))
        settings.share_fights = bool(data.get("share_fights", settings.share_fights))
        if data.get("debug_size") in config.DEBUG_SIZES:
            settings.debug_size = data["debug_size"]
        from shared.netplay import clean_name
        settings.player_name = clean_name(data.get("player_name"), settings.player_name)
        # ältere Dateien kennen den Merker nicht: ein eigener Name gilt als gewählt
        # Wer schon eine Einstellungsdatei hat, spielt nicht zum ersten Mal: kein Tutorial mehr
        settings.tutorial_done = bool(data.get("tutorial_done", True))
        settings.name_chosen = bool(data.get("name_chosen",
                                             settings.player_name != DEFAULTS["player_name"]))
        settings._restore_account(data)
        address = data.get("multiplayer_server")
        if isinstance(address, str) and valid_address(address):
            settings.multiplayer_server = address
        server = data.get("account_server")
        # ältere Dateien kennen das Feld nicht: das Konto gehört zum eingestellten Server
        settings.account_server = server if isinstance(server, str) and server \
            else settings.multiplayer_server.lower()
        saved = data.get("saved_accounts")
        if isinstance(saved, dict):
            settings.saved_accounts = {str(k): v for k, v in saved.items() if isinstance(v, dict)}
        for control, key in dict(data.get("controls", {})).items():
            if control in settings.controls and isinstance(key, str) and _valid_key(key):
                settings.controls[control] = key
        return settings

    def remember_account(self, account: dict) -> None:
        """Übernimmt Kronen, Krone, gekaufte und getragene Accessoires (vom Server oder aus der Datei)."""
        from shared.accessories import ITEMS, clean_outfit
        try:
            self.crowns = max(0, int(account.get("crowns", self.crowns)))
        except (TypeError, ValueError):
            pass
        self.crown = bool(account.get("crown", self.crown))
        owned = account.get("owned", self.owned)
        if isinstance(owned, list):
            self.owned = [item for item in dict.fromkeys(owned) if item in ITEMS]
        outfit = account.get("chosen", account.get("outfit", self.outfit))
        if isinstance(outfit, list):
            self.outfit = clean_outfit(outfit, self.owned)

    def _restore_account(self, data: dict) -> None:
        """Liest Name, Schlüssel, Kronen ... eines Kontos (aus der Datei oder saved_accounts)."""
        from shared.netplay import clean_name
        token = data.get("account_token")
        self.account_token = token if isinstance(token, str) and token.isalnum() and len(token) <= 128 else ""
        if "player_name" in data:
            self.player_name = clean_name(data.get("player_name"), self.player_name)
        if "name_chosen" in data:
            self.name_chosen = bool(data.get("name_chosen"))
        self.remember_account(data)

    def use_server(self, address: str) -> None:
        """Server-Adresse gewechselt: Das Konto des alten Servers wird weggelegt, das des neuen
        geholt. Gibt es dort noch keins, muss man sich dort einmal einen Namen holen (der bisherige
        Name wird vorgeschlagen). So verliert man beim Wechsel fps.ms <-> Pi nichts."""
        key = address.strip().lower()
        current = self.account_server.strip().lower()
        if key == current:
            return
        if current and self.account_token:
            self.saved_accounts[current] = {name: getattr(self, name) for name in ACCOUNT_FIELDS}
        stored = self.saved_accounts.pop(key, None)
        self.account_token, self.crowns, self.crown, self.owned, self.outfit = "", 0, False, [], []
        if stored:
            self._restore_account(stored)
        self.account_server = key

    def forget_account(self) -> None:
        """Konto ungültig (z. B. Server-Daten gelöscht): Name muss neu registriert werden."""
        self.account_token = ""
        self.name_chosen = False
        self.crowns, self.crown, self.owned, self.outfit = 0, False, [], []

    def save(self) -> None:
        config.SETTINGS_FILE.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False),
                                        encoding="utf-8")

    def apply(self) -> None:
        """Überträgt die Einstellungen in config (dort liest das Spiel sie ab)."""
        config.SOUND_VOLUME = self.sound_volume
        config.MUSIC_VOLUME = self.music_volume
        config.DEBUG_AT_START = self.debug_at_start
        config.DEBUG_SIZE = self.debug_size
        config.MULTIPLAYER_SERVER = self.multiplayer_server
        self.use_server(self.multiplayer_server)       # passendes Konto für diesen Server
        config.CONTROLS.clear()
        config.CONTROLS.update(self.controls)

    def reset(self) -> None:
        """Ton, DEBUG-Ansicht und Tasten auf Standard zurück. Name und Server bleiben."""
        keep = {key: getattr(self, key) for key in ("player_name", "name_chosen", "tutorial_done", "multiplayer_server",
                                                    "account_token", "crowns", "crown", "owned", "outfit",
                                                    "account_server", "saved_accounts")}
        defaults = Settings()
        self.__dict__.update(defaults.__dict__)
        self.__dict__.update(keep)

    # ------------------------------------------------------------- Tasten
    def bind(self, control: str, key_name: str) -> str | None:
        """Belegt eine Steuerung mit einer Taste. War die Taste schon vergeben, tauschen die
        beiden Steuerungen ihre Tasten (so ist nie eine Taste doppelt belegt).
        Gibt die Steuerung zurück, mit der getauscht wurde (oder None)."""
        if key_name in RESERVED_KEYS or not _valid_key(key_name):
            raise ValueError(f"Taste '{key_name}' kann nicht belegt werden")
        swapped = None
        for other, key in self.controls.items():
            if key == key_name and other != control:
                self.controls[other] = self.controls[control]
                swapped = other
        self.controls[control] = key_name
        return swapped


def valid_address(text: str) -> bool:
    """Ist das eine brauchbare Server-Adresse (Rechner oder Rechner:Port)?"""
    from shared.netplay import parse_address
    try:
        parse_address(text, config.MULTIPLAYER_PORT)
        return True
    except ValueError:
        return False


def _volume(value, fallback: float) -> float:
    try:
        return min(1.0, max(0.0, round(float(value), 2)))
    except (TypeError, ValueError):
        return fallback


def _valid_key(name: str) -> bool:
    """Gibt es diese Taste in pygame? (pygame.key.key_code wirft sonst einen Fehler)"""
    import pygame
    try:
        pygame.key.key_code(name)
        return True
    except (ValueError, pygame.error):
        return False


def key_label(name: str) -> str:
    """Anzeigename einer Taste, z. B. "space" -> "LEERTASTE"."""
    labels = {"space": "LEERTASTE", "escape": "ESC", "return": "ENTER", "left shift": "SHIFT LINKS",
              "right shift": "SHIFT RECHTS", "left ctrl": "STRG LINKS", "right ctrl": "STRG RECHTS",
              "up": "PFEIL HOCH", "down": "PFEIL RUNTER", "left": "PFEIL LINKS",
              "right": "PFEIL RECHTS", "backspace": "RÜCKTASTE", "tab": "TAB"}
    return labels.get(name, name.upper())
