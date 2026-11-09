"""Zentrale Einstellungen und Balancing-Werte.

Warum eine einzige Datei? Damit man das Spielgefühl (Schaden, Tempo, Ausdauer ...)
an EINER Stelle ändern kann, ohne den Code der Engine anfassen zu müssen.
Alle Zeitangaben sind in "Ticks": Die Engine rechnet mit festen 60 Ticks pro Sekunde.
"""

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

STAMINA_BLOCK_COST = 6.0     # Kosten für jeden geblockten Treffer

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
    "JAB": dict(startup=5, active=3, recovery=8, damage=4.0, reach=46,
                stamina_cost=5.0, block_factor=0.10, hitstun=12),
    "HOOK": dict(startup=10, active=4, recovery=14, damage=9.0, reach=40,
                 stamina_cost=10.0, block_factor=0.25, hitstun=18),
    "UPPERCUT": dict(startup=16, active=4, recovery=24, damage=15.0, reach=34,
                     stamina_cost=18.0, block_factor=0.35, hitstun=26),
}

# ---------------------------------------------------------------------------
# Runden
# ---------------------------------------------------------------------------
ROUNDS = 3
ROUND_SECONDS = 60
INTRO_TICKS = 90           # "RUNDE 1 ... FIGHT!" bevor es losgeht
ROUND_BREAK_TICKS = 180    # Pause zwischen den Runden (3 Sekunden)
BREAK_HP_RECOVERY = 0.20       # Anteil der FEHLENDEN HP, der in der Pause zurückkommt
BREAK_STAMINA_RECOVERY = 0.60  # Anteil der FEHLENDEN Ausdauer, der zurückkommt

# ---------------------------------------------------------------------------
# Scripted Bots (einfache Trainings-/Testgegner)
# ---------------------------------------------------------------------------
BOT_DECISION_TICKS = 10    # Ein Bot entscheidet nur alle paar Ticks neu (wirkt menschlicher)

# ---------------------------------------------------------------------------
# Client / Fenster
# ---------------------------------------------------------------------------
INTERNAL_WIDTH = 320       # Interne Retro-Auflösung für Ring und Kämpfer
INTERNAL_HEIGHT = 180
WINDOW_SCALE = 4           # 320x180 * 4 = 1280x720
UI_SCALE = 2               # Texte/HUD liegen auf einer 640x360-Ebene (doppelt so fein)
GAME_TITLE = "KI im Ring"
INPUT_BUFFER_TICKS = 8     # So lange "merkt" sich das Spiel einen zu früh gedrückten Schlag

PLAYER_NAME = "Du"
AI_NAME = "Volt"           # Name des KI-Boxers (ein eigener Roboter-Entwurf)

# Schwierigkeitsstufen. Ab Meilenstein 4 gehört zu jeder Stufe ein trainiertes Modell.
# Bis dahin kämpft ein einfacher Scripted Bot ("fallback_bot").
DIFFICULTIES = {
    "anfaenger": {"label": "Anfänger", "fallback_bot": "zufall",
                  "description": "Wenig trainiert, macht viele Fehler."},
    "profi": {"label": "Profi", "fallback_bot": "aggressiv",
              "description": "Mittel trainiert, geht ordentlich nach vorne."},
    "champion": {"label": "Champion", "fallback_bot": "defensiv",
                 "description": "Lange trainiert, lernt während des Kampfes weiter."},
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
    "FSM_VIEW": "f1",
    "PAUSE": "escape",
}

# ---------------------------------------------------------------------------
# Netzwerk (wird ab Meilenstein 4 benutzt)
# ---------------------------------------------------------------------------
SERVER_HOST = "localhost"
SERVER_PORT = 8765
