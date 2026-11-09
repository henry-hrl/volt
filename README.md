# KI im Ring – Retro-Boxspiel gegen eine lernende KI

Informatik-Projekt zum Thema **Künstliche Intelligenz und Automaten** (Abgabe 18.12.2026).
Du boxt in einer 2D-Seitenansicht gegen einen KI-Boxer. Die KI ist als endlicher Zustandsautomat
aufgebaut und lernt später mit Q-Learning und einer Markov-Vorhersage.

> **Stand: Meilenstein 1 – Grundgerüst & Kampf-Engine.** Spielbar mit Rechteck-Platzhaltern
> gegen einfache, fest programmierte Bots. Pixel-Grafik, lernende KI, Server und Sound folgen.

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
| `start_game.bat` | Startet das Spiel (richtet beim ersten Mal automatisch alles ein) |
| `run_tests.bat` | Führt alle automatischen Tests und einen kurzen Smoke-Test aus |

Optionen, z. B. `start_game.bat --bot defensiv`:

- `--bot zufall|aggressiv|defensiv` – Gegner-Typ (Standard: aggressiv)
- `--smoke` – Bot gegen Bot, beendet sich nach `--seconds` Sekunden selbst (Absturz-Test)

## Steuerung

| Taste | Aktion |
|---|---|
| A / D | Schritt zurück / vor |
| J | Jab (schnell, wenig Schaden) |
| K | Haken (langsamer, mehr Schaden) |
| L | Uppercut (langsam, viel Schaden, trifft geduckte Gegner doppelt) |
| S (halten) | Ducken (weicht Jab und Haken aus) |
| Leertaste (halten) | Blocken (wenig Schaden, kostet Ausdauer) |
| F1 | Automaten-Zustände der Kämpfer ein/aus |
| F11 | Vollbild |
| Esc | Pause (in der Pause: Q = beenden) |
| Enter / B | Nach dem Kampf: Revanche / anderer Bot |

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
ai/       KI (bisher: scripted_bots.py mit drei einfachen Gegnern)
client/   das Spiel mit Fenster (pygame-ce)
  main.py          Hauptschleife, Fixed Timestep, Smoke-Test
  input_handler.py Tasten -> Aktionen (mit Eingabe-Puffer)
  scenes/          Bildschirme (bisher: Kampf)
  render/          Zeichnen (bisher: Rechteck-Platzhalter und HUD)
server/   KI-Server und Training (ab Meilenstein 4)
tests/    automatische Tests (pytest)
docs/     Erklär-Doku für die Präsentation (Meilenstein 7)
```

## Tests

```bat
.venv\Scripts\python.exe -m pytest -v
```

Getestet werden u. a. die Übergangstabelle des Kämpfer-Automaten, Treffer, Block, Ducken, Konter,
Ausdauer, Runden, K.O., Punktwertung, Determinismus der Engine und ein Smoke-Test des Spiels.
