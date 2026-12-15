"""Zentrale Einstellungen und Balancing-Werte.

Warum eine einzige Datei? Damit man das Spielgefühl (Schaden, Tempo, Ausdauer ...)
an EINER Stelle ändern kann, ohne den Code der Engine anfassen zu müssen.
Alle Zeitangaben sind in "Ticks": Die Engine rechnet mit festen 60 Ticks pro Sekunde.
"""

import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Zeit
# ---------------------------------------------------------------------------
TICKS_PER_SECOND = 60  # Feste Logik-Rate, unabhängig von der Bildrate des Fensters

# ---------------------------------------------------------------------------
# Ring / Positionen (Einheit: Pixel der internen 320x180-Auflösung)
# ---------------------------------------------------------------------------
RING_LEFT = 40           # Linkes Seil: weiter links kann kein Kämpfer stehen
RING_RIGHT = 280         # Rechtes Seil
START_X_LEFT = 120       # Startposition Kämpfer 0 (Spieler, links)
START_X_RIGHT = 200      # Startposition Kämpfer 1 (KI, rechts)
MIN_DISTANCE = 26        # Kleinster Abstand der Körpermitten (Kämpfer laufen nicht ineinander)
WALK_SPEED = 1.0         # Pixel pro Tick vorwärts
WALK_BACK_SPEED = 0.8    # Rückwärts etwas langsamer als vorwärts
HIT_PUSHBACK = 6         # So weit wird ein getroffener Kämpfer zurückgestoßen
BLOCK_PUSHBACK = 3       # Rückstoß bei geblocktem Schlag

# ---------------------------------------------------------------------------
# Kämpferwerte
# ---------------------------------------------------------------------------
MAX_HP = 100.0
MAX_STAMINA = 100.0

# Ausdauer-Regeneration pro Tick, abhängig davon, was man gerade tut.
STAMINA_REGEN_IDLE = 0.30    # Stillstehen erholt am schnellsten
STAMINA_REGEN_MOVING = 0.15  # Laufen erholt etwas
STAMINA_REGEN_GUARD = 0.05   # Blocken/Ducken erholt kaum
# Während Schlägen und Hitstun gibt es keine Regeneration.

BLOCK_STAMINA_SHARE = 0.5    # Blocken kostet halb so viel Ausdauer wie der Schlag des Gegners.
# Reicht die Ausdauer dafür nicht mehr, bricht die Deckung: Der Schlag trifft voll ("Deckungsbruch").

# Erschöpfung: Reicht die Ausdauer nicht für einen Schlag, wird er schwächer und langsamer.
EXHAUSTED_DAMAGE_FACTOR = 0.5
EXHAUSTED_TIME_FACTOR = 1.5

COUNTER_DAMAGE_FACTOR = 1.5  # Extra-Schaden, wenn man in der eigenen Recovery-Phase getroffen wird
DUCK_UPPERCUT_FACTOR = 2.0   # Uppercut gegen geduckten Gegner: doppelter Schaden

# ---------------------------------------------------------------------------
# Schläge: Phasenlängen (Ticks), Schaden, Reichweite, Ausdauerkosten
# ---------------------------------------------------------------------------
# startup  = Ausholen (noch kein Treffer möglich)
# active   = Faust ist "scharf", Treffer möglich
# recovery = Zurückziehen (verwundbar für Konter!)
# reach    = maximaler Abstand der Körpermitten, bei dem der Schlag trifft
# block_factor = Anteil des Schadens, der trotz Block durchkommt
# hitstun  = so lange ist der Getroffene handlungsunfähig
ATTACKS = {
    "JAB": dict(startup=5, active=3, recovery=10, damage=4.0, reach=46,
                stamina_cost=5.0, block_factor=0.10, hitstun=12),
    "HOOK": dict(startup=10, active=4, recovery=18, damage=9.0, reach=40,
                 stamina_cost=10.0, block_factor=0.25, hitstun=18),
    "UPPERCUT": dict(startup=16, active=4, recovery=28, damage=15.0, reach=34,
                     stamina_cost=18.0, block_factor=0.35, hitstun=26),
}

# ---------------------------------------------------------------------------
# Runden
# ---------------------------------------------------------------------------
ROUNDS = 3
ROUND_SECONDS = 45
INTRO_TICKS = 90           # "RUNDE 1 ... FIGHT!" bevor es losgeht
ROUND_BREAK_TICKS = 180    # Pause zwischen den Runden (3 Sekunden)
BREAK_HP_RECOVERY = 0.20       # Anteil der FEHLENDEN HP, der in der Pause zurückkommt
BREAK_STAMINA_RECOVERY = 0.60  # Anteil der FEHLENDEN Ausdauer, der zurückkommt

# ---------------------------------------------------------------------------
# Scripted Bots (einfache Trainings-/Testgegner)
# ---------------------------------------------------------------------------
BOT_DECISION_TICKS = 10    # Ein Bot entscheidet nur alle paar Ticks neu (wirkt menschlicher)
BOT_REACTION_TICKS = 12    # Reagierende Bots sehen den Gegner 0,2 s verspätet (wie ein Mensch)

# ---------------------------------------------------------------------------
# Client / Fenster
# ---------------------------------------------------------------------------
INTERNAL_WIDTH = 320       # Interne Retro-Auflösung für Ring und Kämpfer
INTERNAL_HEIGHT = 180
WINDOW_SCALE = 4           # 320x180 * 4 = 1280x720
UI_SCALE = 2               # Texte/HUD liegen auf einer 640x360-Ebene (doppelt so fein)
GAME_TITLE = "KI im Ring"
INPUT_BUFFER_TICKS = 8     # So lange "merkt" sich das Spiel einen zu früh gedrückten Schlag
DEBUG_AT_START = False     # DEBUG-Ansicht (F1) zu Beginn jedes Kampfes eingeblendet?
# Größe der DEBUG-Ansicht: Bildschirmpixel pro Pixel der UI-Ebene ("gross" = wie das HUD)
DEBUG_SIZES = {"klein": 1.0, "mittel": 1.5, "gross": 2.0}
DEBUG_SIZE = "mittel"
# (SETTINGS_FILE steht weiter unten bei den Speicherorten)

PLAYER_NAME = "Du"
AI_NAME = "Volt"           # Name des KI-Boxers (ein eigener Roboter-Entwurf)

# Schwierigkeitsstufen: Jede Stufe hat ein eigenes Q-Learning-Modell (server/models/<stufe>.json)
# und eigene Einstellungen für die KI:
#   epsilon        = Anteil zufälliger Entscheidungen (mehr Zufall = mehr Fehler)
#   reaction_ticks = Reaktionszeit: die KI "sieht" den Kampf so viele Ticks verspätet
#   learn_live     = lernt die KI während des Kampfes gegen dich weiter?
DIFFICULTIES = {
    "anfaenger": {"label": "Anfänger", "epsilon": 0.30, "reaction_ticks": 24, "learn_live": False,
                  "description": "Wenig trainiert, macht viele Fehler."},
    "profi": {"label": "Profi", "epsilon": 0.10, "reaction_ticks": 18, "learn_live": False,
              "description": "Mittel trainiert, reagiert schneller."},
    "champion": {"label": "Champion", "epsilon": 0.03, "reaction_ticks": 14, "learn_live": True,
                 "description": "Lange trainiert, lernt während des Kampfes weiter."},
}

# Trainingspläne: Jede Stufe wird EINZELN trainiert (train.bat oder server/trainer.py).
#   episodes          = Kämpfe beim Neu-Trainieren
#   continue_episodes = Kämpfe beim Weitertrainieren
#   curriculum        = (Gegner, Anteil der Kämpfe) in dieser Reihenfolge; "selbst" = Self-Play,
#                       "adaptiv" = alle Bots gemischt, wer der KI schwerfällt, kommt öfter dran
#   keep_best         = regelmäßig prüfen und am Ende den BESTEN Zwischenstand behalten
TRAINING_PLANS = {
    "anfaenger": {"episodes": 500, "continue_episodes": 300,
                  "curriculum": (("zufall", 0.5), ("aggressiv", 0.5))},
    "profi": {"episodes": 2000, "continue_episodes": 800,
              "curriculum": (("zufall", 0.10), ("aggressiv", 0.20), ("defensiv", 0.20),
                             ("dauerfeuer", 0.25), ("ducker", 0.25))},
    # Champion: KEIN Nacheinander (dabei verlernt die KI frühere Gegner) und kein Self-Play
    # (hat ihn früher schwächer gemacht), sondern lange gemischt gegen alle Bots.
    "champion": {"episodes": 20000, "continue_episodes": 5000,
                 "curriculum": (("zufall", 0.02), ("aggressiv", 0.03), ("adaptiv", 0.95)),
                 "keep_best": True},
}

# ---------------------------------------------------------------------------
# Effekte (nur Darstellung, ändern nichts an den Regeln)
# ---------------------------------------------------------------------------
SHAKE_TICKS = {"JAB": 0, "HOOK": 6, "UPPERCUT": 10, "COUNTER": 10, "KO": 24}
HITSTOP_TICKS = {"JAB": 0, "HOOK": 3, "UPPERCUT": 5, "COUNTER": 5, "KO": 12}
HIT_FLASH_TICKS = 4        # So lange blinkt ein getroffener Kämpfer weiß
KO_SCENE_DELAY_TICKS = 180  # Nach dem K.O. so lange warten, bevor das Ergebnis kommt

# Steuerung zentral: Aktion -> Tastenname (pygame-Namen, siehe pygame.key.key_code).
CONTROLS = {
    "STEP_BACK": "a",
    "STEP_FORWARD": "d",
    "JAB": "j",
    "HOOK": "k",
    "UPPERCUT": "l",
    "DUCK": "s",
    "BLOCK": "space",
    "DEBUG": "f1",
    "PAUSE": "escape",
    "MUTE": "m",
}

# Ton (0.0 = still, 1.0 = volle Lautstärke)
SOUND_VOLUME = 0.6
MUSIC_VOLUME = 0.35


# ---------------------------------------------------------------------------
# Mehrspieler: zwei Menschen boxen über einen eigenen Server gegeneinander
# ---------------------------------------------------------------------------
MULTIPLAYER_BIND = "0.0.0.0"              # der Server lauscht auf allen Netzwerk-Adressen
MULTIPLAYER_PORT = 8766
# Raspberry Pi mit eigenem WLAN (pi/einrichten.sh): Der Pi hat in seinem WLAN immer diese Adresse
PI_SERVER_ADDRESS = "10.42.0.1:8766"
INTERNET_SERVER_ADDRESS = "volt.hostedbyfps.com"      # der Server bei fps.ms
# Auswahl in der Server-Liste (Einstellungen / Mehrspieler-Menü): (Anzeigename, Adresse)
SERVER_PRESETS = (("INTERNET", INTERNET_SERVER_ADDRESS), ("PI-WLAN", PI_SERVER_ADDRESS),
                  ("DIESER PC", "127.0.0.1:8766"))
MULTIPLAYER_SERVER = "127.0.0.1:8766"     # Adresse, mit der sich das Spiel verbindet (einstellbar)
# Voreinstellung (die EXE bringt ihre eigene mit, siehe client/userdata.py)
MULTIPLAYER_SERVER_DEFAULT = MULTIPLAYER_SERVER
# Sekunden Geduld beim Verbinden. Großzügig, weil kostenlose Hoster den Server nach einer
# Pause "schlafen legen" und er beim ersten Verbinden bis zu einer Minute zum Aufwachen braucht.
MULTIPLAYER_CONNECT_TIMEOUT = 75.0
MULTIPLAYER_MAX_PARTIES = 200             # mehr Partys gleichzeitig nimmt der Server nicht an
MULTIPLAYER_WAIT_SECONDS = 600            # so lange darf eine Party auf den zweiten Spieler warten
# Der Server rechnet jeden Kampf mit 60 Ticks/s, schickt den Zustand aber nur alle N Ticks
# (2 = 30-mal pro Sekunde). Das halbiert Rechenzeit und Datenmenge; Treffer und andere Ereignisse
# gehen nicht verloren (werden gesammelt mitgeschickt), K.O. und Rundenwechsel sofort.
SNAPSHOT_EVERY = 2
PLAYER_NAME_LENGTH = 10                   # längster erlaubter Spielername
TOURNAMENT_SIZES = (4, 8, 16)             # mögliche Turniergrößen (K.-o.-System)
TOURNAMENT_BREAK_SECONDS = 8              # Pause zwischen zwei Turnierrunden
TOURNAMENT_KEEP_SECONDS = 300             # so lange bleibt ein beendetes Turnier noch sichtbar
# Power-ups (Party-Option, siehe shared/powerups.py und server/powerups.py)
POWERUP_FIRST_SECONDS = 15                # Kampfzeit bis zum ersten Minispiel
POWERUP_EVERY_SECONDS = 30                # danach alle N Sekunden Kampfzeit
POWERUP_RESULT_SECONDS = 2.5              # so lange steht das Ergebnis, dann geht der Kampf weiter
POWERUP_POWER_SECONDS = 8                 # KRAFT: so lange mehr Schaden ...
POWERUP_POWER_FACTOR = 1.5                # ... um diesen Faktor
POWERUP_SHIELD_HP = 20.0                  # SCHILD: so viel Schaden fängt es ab ...
POWERUP_SHIELD_SECONDS = 12               # ... höchstens so lange
POWERUP_HEAL_HP = 20.0                    # HEILUNG: so viele Lebenspunkte zurück

# ---------------------------------------------------------------------------
# KI: Beobachtung, Entscheidungen, Lernen
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Läuft das Spiel als EXE (mit PyInstaller gebaut)? Dann liegen die mitgelieferten Dateien in
# einem schreibgeschützten Entpack-Ordner (BUNDLE_DIR), und alles, was das Spiel speichert
# (Einstellungen, Lernstand, Spielerprofil), kommt in den Benutzerordner (USER_DATA_DIR).
FROZEN = bool(getattr(sys, "frozen", False))
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))
USER_DATA_DIR = (Path(os.environ.get("APPDATA") or Path.home()) / "KI im Ring") if FROZEN else PROJECT_ROOT

if FROZEN:
    MODEL_DIR = USER_DATA_DIR / "models"                   # Q-Tabellen als JSON
    LOG_DIR = USER_DATA_DIR / "logs"                       # Trainings-CSV, Kampf-Protokoll
else:
    MODEL_DIR = PROJECT_ROOT / "server" / "models"
    LOG_DIR = PROJECT_ROOT / "server" / "logs"
PROFILE_DIR = MODEL_DIR / "profiles"                       # Vorhersage-Statistik pro Spieler
SETTINGS_FILE = USER_DATA_DIR / "einstellungen.json"       # eigene Einstellungen
DOWNLOAD_DIR = PROJECT_ROOT / "downloads"                  # hier liegt die EXE zum Herunterladen
# Der Mehrspieler-Server trainiert den Champion mit echten Kämpfen weiter und speichert hier
# (nicht im Git, damit ein neues Deploy den gelernten Stand nicht überschreibt):
LIVE_DATA_DIR = PROJECT_ROOT / "live_daten"
DEFAULT_PROFILE = "standard"

# Diskretisierung (aus vielen genauen Zahlen werden wenige Stufen -> kleine Q-Tabelle)
DISTANCE_NEAR = 38         # bis hier: "nah" (Haken trifft)
DISTANCE_MID = 48          # bis hier: "mittel" (nur der Jab trifft), darüber "weit"
LEVEL_HIGH = 0.66          # Anteil von HP/Ausdauer: darüber "hoch"
LEVEL_LOW = 0.33           # darunter "niedrig", dazwischen "mittel"

AI_REACTION_JITTER = 3     # Reaktionszeit schwankt um bis zu +-3 Ticks (wie bei Menschen)
AI_DECISION_TICKS = 4      # Die KI entscheidet regelmäßig alle 4 Ticks neu ...
# ... und zusätzlich sofort ("Reflex"), sobald sie sieht, dass der Gegner die Phase wechselt
# (z. B. ausholt). Wegen der Reaktionszeit sieht sie das aber erst verspätet.

AI_REACH_TOLERANCE = 0.0   # Reichweiten-Filter: Schlag erlaubt bis zur Reichweite + Toleranz

# Q-Learning
Q_ALPHA = 0.10             # Lernrate: wie stark ein neues Erlebnis den alten Wert verändert
Q_GAMMA = 0.90             # Diskontfaktor: wie wichtig zukünftige Belohnungen sind

# Taktischer Automat: Schwellen für die Übergänge
TACTIC_LOW_STAMINA = 20.0      # darunter -> ERHOLEN
TACTIC_STAMINA_OK = 55.0       # darüber darf ERHOLEN wieder verlassen werden
TACTIC_BEHIND_HP = 15.0        # so viele HP hinten -> DEFENSIV
TACTIC_CAUGHT_UP_HP = 5.0      # höchstens so viele HP hinten -> wieder AGGRESSIV

# Markov-Vorhersage
PREDICTOR_MIN_COUNT = 3    # so viele Beobachtungen braucht ein Kontext, bevor man ihm vertraut
PREDICTOR_SMOOTHING = 0.5  # "Laplace-Glättung": jede Aktion bekommt einen kleinen Grundwert

# Belohnung (Reward) für das Q-Learning
REWARD = {
    "damage_dealt": 1.0,    # pro verursachtem Schadenspunkt
    "damage_taken": -1.0,   # pro erlittenem Schadenspunkt
    "block": 1.0,           # pro geblocktem Schlag
    "dodge": 2.0,           # pro ausgewichenem Schlag
    "whiff": -1.5,          # pro Schlag ins Leere (verschwendete Ausdauer)
    "punch_dodged": -1.5,   # pro eigenem Schlag, unter dem der Gegner weggeduckt ist
    "win_ko": 30.0,
    "lose_ko": -30.0,
    "win_points": 10.0,
    "lose_points": -10.0,
}
