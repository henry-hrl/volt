# Prompt für eine neue Claude Code Session: Retro-Boxspiel „KI im Ring“

> Kopiere alles ab der Linie unten in eine neue Claude Code Session, die im Ordner
> `Box-Spiel` gestartet wird.

---

## Kontext

Ich (Schüler, Informatik-Projekt) entwickle ein Spiel zum Thema **Künstliche Intelligenz und Automaten**.
Abgabe ist am **18.12.2026**. Ich programmiere nicht selbst: Du schreibst den gesamten Code.
Ich muss das Projekt aber **präsentieren und erklären** können. Deshalb sind verständlicher Code,
gute Kommentare und eine Erklär-Doku genauso wichtig wie das Spiel selbst.

Das Spiel: Ein **2D-Retro-Boxspiel in Seitenansicht**. Ich boxe als Spieler gegen einen KI-Boxer.
Die KI läuft auf einem **lokalen KI-Server** (eigener Prozess auf demselben PC), der sie hostet und trainiert.
Die KI ist als **endlicher Zustandsautomat** aufgebaut und lernt mit **Q-Learning** plus einer
**Markov-Vorhersage** meiner nächsten Aktion.

Die Figuren, Namen und das Aussehen sind **eigene Entwürfe**. Bitte keine bekannten Boxspiele nachbauen
(keine Figuren, Namen, Optik oder Musik aus existierenden Spielen).

## Technische Rahmenbedingungen

- **Betriebssystem:** Windows 11. Start per Doppelklick über `.bat`-Dateien muss funktionieren.
- **Sprache:** Python 3.11+ für alles (Spiel und Server).
- **Bibliotheken:** `pygame-ce`, `websockets` (asyncio), `numpy`, `matplotlib`, `pytest`.
  Keine schweren ML-Frameworks (kein PyTorch/TensorFlow). Alles in `requirements.txt`.
- **Sprache im Projekt:** Bezeichner (Variablen, Funktionen, Klassen) auf Englisch,
  **Kommentare, Docstrings, UI-Texte und Doku auf Deutsch**.
- **Versionsverwaltung:** Zu Beginn `git init` mit passender `.gitignore` (venv, `__pycache__`, Modelldateien optional).
  Nach jedem abgeschlossenen Meilenstein einen Commit machen.

## Projektstruktur (Vorschlag, darfst du begründet anpassen)

```
Box-Spiel/
├── shared/              # Gemeinsame Spiellogik, von Client UND Server genutzt
│   ├── config.py        # Alle Balancing-Werte (Schaden, Frames, Stamina, Rundenlänge ...)
│   ├── actions.py       # Aktionen (Enum) und ihre Eigenschaften
│   ├── fighter.py       # Kämpfer mit Animations-/Phasen-Automat
│   ├── engine.py        # Deterministische, tick-basierte Kampfsimulation (ohne Grafik!)
│   ├── observation.py   # Diskretisierung des Spielzustands für die KI
│   └── protocol.py      # Nachrichtenformate Client <-> Server (JSON)
├── ai/
│   ├── tactical_fsm.py  # Taktischer Zustandsautomat der KI
│   ├── q_agent.py       # Tabellarisches Q-Learning
│   ├── predictor.py     # Markov-/N-Gramm-Vorhersage der Spieleraktion
│   ├── scripted_bots.py # Einfache Gegner fürs Training (zufällig, aggressiv, defensiv)
│   └── brain.py         # Verbindet FSM + Q-Agent + Predictor zu einer Entscheidung
├── server/
│   ├── server.py        # WebSocket-Server: liefert Aktionen, lernt live
│   ├── trainer.py       # Headless Self-Play-Training (schnell, ohne Grafik)
│   └── models/          # Gespeicherte Q-Tabellen (JSON) und Checkpoints
├── client/
│   ├── main.py          # Einstieg, Spielschleife, Szenenwechsel
│   ├── scenes/          # Titel, Schwierigkeitswahl, Kampf, Rundenpause, Ergebnis, Statistik
│   ├── render/          # Pixel-Sprites per Code, Pixel-Schrift, Palette, Ring, HUD
│   ├── fsm_view.py      # Live-Visualisierung des KI-Automaten
│   ├── audio.py         # Chiptune-Soundeffekte per numpy generiert
│   └── net.py           # WebSocket-Client mit Offline-Fallback
├── tests/               # pytest-Tests
├── docs/                # Erklär-Doku für die Präsentation
├── start_server.bat
├── start_game.bat
├── train.bat
├── requirements.txt
└── README.md
```

**Wichtigstes Architekturprinzip:** Die Kampfregeln (`shared/engine.py`) sind **komplett von der Grafik getrennt**
und **deterministisch tick-basiert** (feste 60 Logik-Ticks pro Sekunde). Nur so kann der Server dieselben Regeln
für schnelles Self-Play ohne Fenster verwenden. Der Client rendert nur den Zustand der Engine.

## Spielmechanik

### Steuerung (einfach, nur Tastatur)

| Taste | Aktion |
|---|---|
| A / D | Schritt zurück / vor |
| J | Jab (schnell, wenig Schaden) |
| K | Haken (langsamer, mehr Schaden) |
| L | Uppercut (langsam, viel Schaden, trifft auch geduckte Gegner) |
| S (halten) | Ducken |
| Leertaste (halten) | Blocken |
| F1 | KI-Automaten-Ansicht ein/aus |
| Esc | Pause |

Steuerung in einer Konstante zentral definieren, damit sie leicht änderbar ist.

### Aktionen und Kontersystem (Schere-Stein-Papier-Prinzip)

- **Jab:** kurze Startphase, kleiner Schaden, wenig Stamina. Wird durch Ducken ausgewichen, Block reduziert stark.
- **Haken:** mittlere Startphase, mittlerer Schaden. Wird durch Ducken ausgewichen, Block reduziert.
- **Uppercut:** lange Startphase, hoher Schaden, viel Stamina. **Trifft geduckte Gegner doppelt**, wird durch Block reduziert.
  Lange Erholungsphase, also riskant und konterbar.
- **Block:** reduziert Schaden stark, kostet bei jedem geblockten Treffer etwas Stamina.
- **Ducken:** weicht Jab und Haken komplett aus, ist aber anfällig für den Uppercut.
- **Bewegung:** Abstand ist wichtig. Schläge haben eine Reichweite, außerhalb treffen sie nicht.

Jede Angriffsaktion durchläuft die Phasen **Startup → Active → Recovery** (in Ticks, in `config.py`).
Wer während der eigenen Recovery-Phase getroffen wird, nimmt Extra-Schaden (Konter).
Getroffene Kämpfer gehen kurz in einen **Hitstun**-Zustand.

### Werte und Runden

- **Lebenspunkte (HP)** und **Ausdauer (Stamina)** pro Kämpfer, beide als Balken im HUD.
- Stamina regeneriert langsam, schneller wenn man nichts tut. Bei 0 Stamina sind Schläge schwach und langsam.
- **3 Runden à 60 Sekunden.** K.O. bei 0 HP beendet den Kampf sofort.
  Nach 3 Runden gewinnt nach Punkten, wer mehr Schaden verursacht hat.
  Zwischen den Runden eine kurze Pause mit teilweiser Erholung.
- Alle Werte zentral in `shared/config.py`, damit ich das Balancing per Prompt anpassen kann.

## Die KI (Kern des Projekts, muss gut erklärbar sein)

Die KI hat **zwei Ebenen von Automaten**, das ist der rote Faden für die Präsentation:

### Ebene 1: Kämpfer-Automat (für beide Kämpfer gleich)

Jeder Kämpfer ist ein endlicher Automat mit Zuständen wie
`IDLE, WALK, JAB_STARTUP, JAB_ACTIVE, JAB_RECOVERY, …, BLOCK, DUCK, HITSTUN, KO`.
Übergänge entstehen durch Eingaben (Tasten bzw. KI-Aktion), abgelaufene Timer oder Treffer.
Bitte als **explizite Übergangstabelle** implementieren (nicht als verstreute if-Kaskaden),
damit man sie zeigen und als Diagramm darstellen kann.

### Ebene 2: Taktischer KI-Automat (nur KI)

Zustände: **`AGGRESSIV`, `DEFENSIV`, `KONTER`, `ERHOLEN`**.
- Übergänge nach klaren Regeln, z. B. eigene Stamina niedrig → `ERHOLEN`, Spieler in Recovery → `KONTER`,
  eigene HP deutlich niedriger als Spieler-HP → `DEFENSIV`, usw.
- Jeder taktische Zustand erlaubt nur eine **Teilmenge von Aktionen** (z. B. `ERHOLEN`: Zurückgehen, Blocken, Warten).

### Lernen: Q-Learning + Vorhersage

1. **Markov-/N-Gramm-Predictor (`predictor.py`):** Zählt, welche Aktion der Spieler nach seinen
   letzten 1–2 Aktionen macht, und schätzt so die Wahrscheinlichkeit seiner nächsten Aktion.
   Lernt live während jedes Kampfes. Die Statistik wird pro Spielerprofil gespeichert.
2. **Tabellarisches Q-Learning (`q_agent.py`):** Wählt innerhalb der erlaubten Aktionen des taktischen
   Zustands die beste Aktion (epsilon-greedy). Der **diskrete Beobachtungszustand** besteht z. B. aus:
   - Distanz (nah / mittel / weit)
   - eigene HP und Stamina (jeweils 3 Stufen)
   - Spieler-HP (3 Stufen)
   - aktuelle Phase des Spielers (idle / startup / active / recovery / block / duck / hitstun)
   - **vorhergesagte nächste Spieleraktion** aus dem Predictor
   - taktischer Zustand
   Die Q-Tabelle ist ein Dictionary und wird als **JSON** gespeichert, damit sie lesbar ist.
3. **Belohnung (Reward):** + verursachter Schaden, − erlittener Schaden, + erfolgreicher Block/Ausweicher,
   + großer Bonus für K.O.-Sieg, − kleiner Malus für verschwendete Stamina (Schlag ins Leere).
   Gewichte in `config.py`.
4. **Entscheidungstakt:** Die KI entscheidet nicht jeden Tick, sondern alle paar Ticks bzw. wenn ihr
   Kämpfer handlungsfähig ist. Dazu eine kleine **Reaktionszeit**, damit sie fair und menschlich wirkt.

### Training auf dem Server (beides)

- **Offline Self-Play (`trainer.py`, `train.bat`):** Headless und schnell (keine Grafik, keine Wartezeit).
  Curriculum: zuerst gegen die Scripted Bots (zufällig → aggressiv → defensiv), danach gegen frühere
  Versionen von sich selbst. Fortschritt in der Konsole (Episoden, Siegquote, durchschnittliche Belohnung).
- **Checkpoints = Schwierigkeitsstufen:** Beim Training automatisch speichern, z. B.
  - `anfaenger` (wenig trainiert, hohes Epsilon)
  - `profi` (mittel trainiert)
  - `champion` (lange trainiert, niedriges Epsilon, lernt live weiter)
- **Live-Lernen:** Während ich spiele, schickt der Client Übergänge (Zustand, Aktion, Belohnung,
  Folgezustand) an den Server. Der Server aktualisiert Q-Tabelle und Predictor und speichert nach jedem Kampf.
- **Trainingsstatistik:** Siegquote und Belohnung pro Episode in eine CSV loggen und mit matplotlib als
  **Lernkurve (PNG)** speichern. Im Spiel gibt es einen Statistik-Bildschirm, der die Kurve und Kennzahlen zeigt.

### Client ↔ Server

- WebSocket auf `localhost` (Port in `config.py`), Nachrichten als JSON, in `protocol.py` dokumentiert.
- Der **Client ist für den Kampf maßgeblich** (er führt die Engine aus). Der Server bekommt Beobachtungen
  und antwortet mit einer Aktion plus Debug-Infos (taktischer Zustand, Q-Werte, Vorhersage) für die Visualisierung.
- **Offline-Fallback (wichtig für die Präsentation!):** Wenn der Server nicht erreichbar ist oder zu langsam
  antwortet, nutzt der Client lokal dasselbe `ai/brain.py` mit dem zuletzt gespeicherten Modell.
  Im HUD wird angezeigt: „KI: Server“ bzw. „KI: Offline“.

## Retro-Look und Sound

- Intern auf eine **kleine Auflösung rendern (z. B. 320×180)** und mit Nearest-Neighbor ganzzahlig
  hochskalieren (Fenster z. B. 1280×720, Vollbild optional per F11).
- **Begrenzte eigene 16-Farben-Palette**, zentral definiert.
- **Sprites per Code generiert:** Pixel-Sprites der Boxer aus Zeichen-Arrays oder Zeichenfunktionen, für jede
  Animationsphase ein Frame (Idle mit Wippen, Schritt, Jab, Haken, Uppercut, Block, Ducken, getroffen, K.O.).
  Zwei unterscheidbare Boxer (andere Hosen/Handschuhfarben). Sprites so kapseln, dass ich sie später durch
  PNG-Dateien ersetzen kann.
- Ring mit Seilen, Pfosten, angedeutetem Publikum (einfache Pixel-Silhouetten), Ringrichter optional.
- **Pixel-Schrift** im Retro-Stil (per Code als Bitmap-Font oder skalierte kleine Schrift).
- Effekte: kurzer Bildschirm-Shake und Treffer-Blitz bei harten Treffern, „ROUND 1“ / „FIGHT!“ / „K.O.!“-Einblendungen.
- **Chiptune-Soundeffekte per numpy generiert** (Rechteck-/Rauschwellen): Treffer, Block, Whiff, Glocke,
  K.O., Menü-Piep. Optional eine kurze, eigens komponierte Loop-Melodie im Menü. Lautstärke in `config.py`, Taste M zum Stummschalten.

## Automaten-Visualisierung (F1)

Ein einblendbares Panel (Overlay oder Seitenbereich), das live zeigt:
- den **taktischen Automaten als Graph:** 4 Knoten im Kreis, Pfeile für Übergänge, der **aktive Zustand leuchtet**,
  Pfeile zeigen, wie oft der Übergang genutzt wurde,
- die **Q-Werte** der erlaubten Aktionen im aktuellen Zustand als kleine Balken (gewählte Aktion markiert),
- die **Vorhersage:** „Spieler macht vermutlich: DUCKEN (62 %)“,
- den aktuellen **Kämpfer-Zustand** beider Boxer (Ebene 1).

Das ist das Herzstück der Präsentation und muss gut lesbar sein.

## Menüs und Ablauf

Titelbildschirm → Schwierigkeitswahl (Anfänger / Profi / Champion) → Kampf (3 Runden) →
Ergebnisbildschirm (Sieger, Treffer, Trefferquote, Blocks) → zurück zum Menü.
Zusätzlich ein Menüpunkt **„KI-Statistik“** (Lernkurve, Anzahl Trainingskämpfe, Siegquote der KI)
und ein Menüpunkt **„Steuerung“**.

## Tests und Qualität

- `pytest`-Tests für: Treffer- und Konterregeln, Phasen-Übergänge, Stamina-Verhalten, Q-Learning-Update
  (an einem kleinen Zahlenbeispiel), Predictor-Wahrscheinlichkeiten, Serialisierung der Nachrichten und Modelle.
- Nach jedem Meilenstein: Tests laufen lassen **und** das Spiel tatsächlich starten, um zu prüfen,
  dass es ohne Absturz läuft (z. B. per kurzem automatischen Smoke-Test-Modus `--smoke`, der ein paar Sekunden
  KI gegen KI spielt und sich beendet).
- Code verständlich halten: kurze Funktionen, sprechende Namen, deutsche Docstrings, die das **Warum** erklären.

## Dokumentation für die Präsentation (`docs/`)

- `README.md`: Installation (venv, `pip install -r requirements.txt`), Starten, Steuerung, Training.
- `docs/architektur.md`: Überblick Client/Server/Shared mit Diagramm (Mermaid).
- `docs/automaten.md`: Kämpfer-Automat und taktischer Automat als **Mermaid-Zustandsdiagramme**
  plus Übergangstabellen, Bezug zum Informatikunterricht (Zustände, Eingaben, Übergangsfunktion).
- `docs/ki_lernen.md`: Q-Learning und Markov-Vorhersage **in Schülersprache** erklärt, mit einem
  durchgerechneten Beispiel für ein Q-Update und den verwendeten Formeln.
- `docs/praesentation_stichpunkte.md`: Stichpunkte für einen ca. 10-minütigen Vortrag inklusive Live-Demo-Ablauf.

## Vorgehen in Meilensteinen

Arbeite die Meilensteine **der Reihe nach** ab. Nach jedem Meilenstein: Tests + Smoke-Test, Commit,
kurze Zusammenfassung an mich mit dem, was ich ausprobieren soll. Warte danach auf mein OK, bevor du
den nächsten beginnst.

1. **Grundgerüst & Kampf-Engine:** Projektstruktur, venv-Anleitung, `config.py`, Engine mit Kämpfer-Automat,
   Treffer/Konter/Stamina/Runden, Tests. Spielbar mit Rechteck-Platzhaltern gegen einen einfachen Scripted Bot.
2. **Retro-Grafik & Spielgefühl:** Pixel-Sprites, Ring, HUD, Pixel-Schrift, Effekte, Menüs.
3. **KI lokal:** Taktischer Automat, Predictor, Q-Agent, `brain.py`, Reward. Erst offline im Client.
4. **Server & Training:** WebSocket-Server, Protokoll, Live-Lernen, Offline-Fallback, Self-Play-Trainer mit
   Curriculum, Checkpoints als Schwierigkeitsstufen, CSV-Log + Lernkurve.
5. **Automaten-Visualisierung (F1) & Statistik-Bildschirm.**
6. **Sound & Feinschliff:** Chiptune-Effekte, Balancing (KI soll schlagbar, aber auf „Champion“ fordernd sein).
7. **Dokumentation & Präsentation:** `docs/`-Dateien, README, finale Prüfung auf einem frischen venv.

**Zeitplan bis zur Abgabe am 18.12.2026:** Meilensteine 1–4 möglichst bis Ende November,
5–6 bis ca. 10.12., danach nur noch Doku, Tests und Puffer.

## Was du zuerst tun sollst

1. Lies diesen Prompt komplett.
2. Stelle mir **höchstens 3 kurze Rückfragen**, falls etwas wirklich unklar ist. Sonst triff sinnvolle
   Standardentscheidungen und nenne sie.
3. Zeige mir einen kurzen Plan für **Meilenstein 1** und beginne dann direkt mit der Umsetzung.
