# KI im Ring – Retro-Boxspiel gegen eine lernende KI

Informatik-Projekt zum Thema **Künstliche Intelligenz und Automaten** (Abgabe 18.12.2026).
Du boxt in einer 2D-Seitenansicht gegen einen KI-Boxer. Die KI ist als endlicher Zustandsautomat
aufgebaut und lernt später mit Q-Learning und einer Markov-Vorhersage.

> **Stand: Meilenstein 4 – KI-Server & Training.** Der KI-Boxer „Volt“ entscheidet mit einem
> taktischen Automaten, einer Markov-Vorhersage und Q-Learning. Er läuft auf einem eigenen
> KI-Server und lernt dort live weiter; ohne Server spielt er offline im Spiel.
> Trainiert wird ohne Grafik per Self-Play (`train.bat`). Es folgen Automaten-Grafik (F1),
> Statistik-Bildschirm und Sound.

## Installation (einmalig)

Voraussetzung: **Python 3.11 oder neuer** (python.org).

Am einfachsten: **`setup.bat` doppelklicken.** Das legt eine eigene Python-Umgebung `.venv`
im Projektordner an und installiert alle Bibliotheken aus `requirements.txt`.

Von Hand in der Konsole geht es so:

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Hinweis: Eine eigene Umgebung ist wichtig, weil sich das alte `pygame` und `pygame-ce` nicht vertragen.

## Starten

| Datei | Was passiert |
|---|---|
| `start_server.bat` | Startet den KI-Server (zuerst starten, Fenster offen lassen) |
| `start_game.bat` | Startet das Spiel (richtet beim ersten Mal automatisch alles ein) |
| `train.bat` | Trainiert die KI ohne Grafik: alle Stufen neu oder den Champion weiter |
| `run_tests.bat` | Führt alle automatischen Tests und einen kurzen Smoke-Test aus |

**Mit Server spielen:** erst `start_server.bat`, dann `start_game.bat`. Unten rechts im Kampf steht
dann grün **„KI: SERVER“**. Läuft kein Server (oder antwortet er zu langsam), spielt die KI
automatisch im Spiel weiter – dann steht dort orange **„KI: OFFLINE“**.

Optionen, z. B. `start_game.bat --scene fight --difficulty champion`:

- `--scene title|fight|controls|stats` – mit welchem Bildschirm das Spiel startet (Standard: Titel)
- `--difficulty anfaenger|profi|champion` – Schwierigkeitsstufe beim Direktstart
- `--offline` – KI-Server nicht benutzen
- `--smoke` – Bot gegen KI, beendet sich nach `--seconds` Sekunden selbst (Absturz-Test)

Ablauf: Titel → Gegner wählen (Anfänger / Profi / Champion) → Kampf über 3 Runden → Ergebnis
(Sieger, Treffer, Trefferquote, Blocks …) → Revanche oder Hauptmenü.

## Steuerung

| Taste | Aktion |
|---|---|
| A / D | Schritt zurück / vor |
| J | Jab (schnell, wenig Schaden) |
| K | Haken (langsamer, mehr Schaden) |
| L | Uppercut (langsam, viel Schaden, trifft geduckte Gegner doppelt) |
| S (halten) | Ducken (weicht Jab und Haken aus) |
| Leertaste (halten) | Blocken (wenig Schaden, kostet Ausdauer) |
| F1 | KI-Gehirn (Taktik, Vorhersage, Q-Werte) und Automaten-Zustände ein/aus |
| F11 | Vollbild |
| Esc | Pause-Menü (Weiter / Aufgeben / Beenden) |
| W/S + Enter | In Menüs auswählen und bestätigen |

Die Tasten stehen zentral in `shared/config.py` (`CONTROLS`).

## Regeln in Kürze

- Jeder Schlag hat drei Phasen: **Startup → Active → Recovery**. Treffen kann er nur in der Active-Phase
  und nur, wenn der Gegner in Reichweite ist.
- Wer in seiner eigenen Recovery-Phase getroffen wird, nimmt **Konter-Schaden** (×1,5).
- Getroffene Kämpfer sind kurz im **Hitstun** und können nichts tun.
- **Ausdauer** sinkt bei Schlägen und geblockten Treffern und erholt sich am schnellsten beim Stillstehen.
  Ohne genug Ausdauer sind Schläge halb so stark und langsamer.
- **3 Runden à 60 Sekunden.** K.O. beendet den Kampf sofort, sonst gewinnt, wer mehr Schaden verursacht hat.

Alle Zahlen (Schaden, Phasenlängen, Reichweiten, Ausdauer, Rundenlänge) stehen in `shared/config.py`.

## Projektstruktur

```
shared/   Spielregeln ohne Grafik (von Spiel UND später vom KI-Server benutzt)
  config.py    alle Balancing-Werte und die Steuerung
  actions.py   die Aktionen (Jab, Haken, Block, ...)
  fighter.py   der Kämpfer als endlicher Automat (Übergangstabelle TRANSITIONS)
  engine.py    deterministische Kampfsimulation mit 60 Ticks pro Sekunde
  observation.py was die KI "sieht": Abstand, HP, Ausdauer ... in wenigen Stufen
  protocol.py    Nachrichtenformate Spiel <-> KI-Server (JSON)
ai/       die KI
  tactical_fsm.py  taktischer Automat (AGGRESSIV / DEFENSIV / KONTER / ERHOLEN)
  predictor.py     Markov-Vorhersage der nächsten Spieleraktion
  q_agent.py       tabellarisches Q-Learning (Q-Tabelle als JSON)
  reward.py        Belohnung für das Lernen
  brain.py         verbindet Automat + Vorhersage + Q-Learning zu einer Entscheidung
  scripted_bots.py drei einfache Gegner (Zufall, Aggressiv, Defensiv) fürs Training
  training.py      Kämpfe ohne Grafik austragen (Grundlage fürs Training)
client/   das Spiel mit Fenster (pygame-ce)
  main.py          Hauptschleife, Fixed Timestep, Smoke-Test
  app.py           gemeinsame Ressourcen (Schrift, Sprites, Ring)
  input_handler.py Tasten -> Aktionen (mit Eingabe-Puffer)
  net.py           Verbindung zum KI-Server (Hintergrund-Thread) mit Offline-Fallback
  scenes/          Bildschirme: Titel, Gegnerwahl, Steuerung, Statistik, Kampf, Ergebnis
  render/          Grafik: palette.py (16 Farben), pixel_font.py, sprites.py (Boxer),
                   ring.py (Halle/Publikum), hud.py, effects.py (Wackeln, Blitz, Funken)
server/   KI-Server und Training
  server.py        WebSocket-Server: liefert Aktionen, lernt live, speichert nach jedem Kampf
  trainer.py       Self-Play-Training mit Curriculum, CSV-Protokoll und Lernkurve
  models/          gelernte Q-Tabellen: anfaenger.json, profi.json, champion.json
  models/profiles/ Vorhersage-Statistik pro Spielerprofil (nicht im Git)
  models/checkpoints/ Zwischenstände fürs Self-Play (nicht im Git)
  logs/            training.csv, lernkurve.png, training_summary.json, live_kaempfe.csv
tests/    automatische Tests (pytest)
docs/     Erklär-Doku für die Präsentation (Meilenstein 7)
```

## Die KI in Kürze

Volt entscheidet etwa alle 0,1 Sekunden neu, wenn sein Boxer handlungsfähig ist. Er sieht den
Kampf mit einer **Reaktionszeit** (8–18 Ticks, je nach Stufe), damit er fair bleibt.

1. **Taktischer Automat** (`ai/tactical_fsm.py`): Aus der Situation werden Signale berechnet
   (z. B. `AUSDAUER_NIEDRIG`, `LUECKE`, `RUECKSTAND`). Eine Übergangstabelle bestimmt daraus die Taktik:
   AGGRESSIV, DEFENSIV, KONTER oder ERHOLEN. Jede Taktik erlaubt nur bestimmte Aktionen.
2. **Vorhersage** (`ai/predictor.py`): Volt zählt, welche Aktion du nach deinen letzten 1–2 Aktionen
   machst (Markov-Kette), und schätzt so deine nächste Aktion.
3. **Q-Learning** (`ai/q_agent.py`): Unter den erlaubten Aktionen wählt Volt die mit dem höchsten
   Q-Wert. Nach jeder Entscheidung wird der Wert mit der Belohnung verbessert:
   `Q(s,a) ← Q(s,a) + α·(r + γ·max Q(s',a') − Q(s,a))`.

| Stufe | Zufall (ε) | Reaktionszeit | Lernt im Kampf weiter |
|---|---|---|---|
| Anfänger | 30 % | 18 Ticks (0,30 s) | nein |
| Profi | 10 % | 12 Ticks (0,20 s) | nein |
| Champion | 3 % | 8 Ticks (0,13 s) | ja, speichert nach jedem Kampf |

Die Vorhersage (was du als Nächstes machst) lernt bei **allen** Stufen mit und wird pro
Spielerprofil gespeichert.

## Training (`train.bat`)

Das Training läuft ohne Fenster und so schnell der PC kann (ein Kampf dauert etwa 0,1–0,2 s).
`train.bat` fragt, was trainiert werden soll:

1. **Alle Stufen neu** (3000 Kämpfe, einige Minuten) – Curriculum:
   Zufalls-Bot (10 %) → Aggressiv-Bot (25 %) → Defensiv-Bot (25 %) → **Self-Play** gegen frühere
   Versionen von Volt, gemischt mit den Bots (40 %). Unterwegs werden die Stufen gespeichert:
   **Anfänger** nach Phase 1, **Profi** nach Phase 2, **Champion** am Ende.
2. **Champion weiter** (1000 Kämpfe) – baut auf dem aktuellen Champion auf, auch auf dem, was er
   live gegen dich gelernt hat.

Die Konsole zeigt alle 100 Kämpfe Siegquote, durchschnittliche Belohnung und Größe der Q-Tabelle.
Danach liegen in `server/logs/`: `training.csv` (eine Zeile pro Kampf), `lernkurve.png`
(Siegquote und Belohnung über die Zeit) und `training_summary.json` (Siegquoten der fertigen KI).

Eigene Länge: `train.bat --episoden 5000` oder `train.bat --weiter --episoden 2000`.

## Grafik

- Gezeichnet wird in **320×180 Pixeln** und pixelgenau auf 1280×720 vergrößert. Texte und HUD
  liegen auf einer zweiten Ebene mit 640×360 Pixeln.
- Alle Farben stammen aus einer **eigenen 16-Farben-Palette** (`client/render/palette.py`).
- Die **Boxer werden per Code gezeichnet**: Jede Animationsphase ist eine „Pose“ (Handschuh-Positionen,
  Vorlehnen, In-die-Knie-Gehen) in `client/render/sprites.py`. Der Spieler hat eine blaue Hose und rote
  Handschuhe, der KI-Roboter „Volt“ eine rote Hose und gelbe Handschuhe.
- **Eigene Bilder verwenden:** Eine PNG-Datei unter `client/assets/sprites/<player|ai>/<frame>.png`
  ersetzt automatisch die gezeichnete Pose (97×72 Pixel, Boxer schaut nach rechts, Füße unten
  in der Mitte). Frame-Namen: `idle_0`, `idle_1`, `walk_0`, `walk_1`, `block`, `duck`,
  `jab_startup`, `jab_active`, `jab_recovery`, `hook_…`, `uppercut_…`, `hit`, `ko`.
- Effekte: Bildschirm-Wackeln und kurzes Einfrieren („Hitstop“) bei harten Treffern, weißer
  Treffer-Blitz, Funken, Texte wie „KONTER!“ und „AUSGEWICHEN!“, jubelndes Publikum.

## Tests

```bat
.venv\Scripts\python.exe -m pytest -v
```

Getestet werden u. a. die Übergangstabelle des Kämpfer-Automaten, Treffer, Block, Ducken, Konter,
Ausdauer, Runden, K.O., Punktwertung, Determinismus der Engine, Pixel-Schrift, Sprites (auch der
PNG-Austausch), Effekte, Menüs, Szenenwechsel und ein Smoke-Test des Spiels.
