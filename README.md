# KI im Ring – Retro-Boxspiel gegen eine lernende KI

Informatik-Projekt zum Thema **Künstliche Intelligenz und Automaten** (Abgabe 18.12.2026).
Du boxt in einer 2D-Seitenansicht gegen einen KI-Boxer. Die KI ist als endlicher Zustandsautomat
aufgebaut und lernt später mit Q-Learning und einer Markov-Vorhersage.

> **Stand: Meilenstein 6 – Sound & Feinschliff.** Der KI-Boxer „Volt“ entscheidet mit
> einem taktischen Automaten, einer Markov-Vorhersage und Q-Learning. Er rechnet direkt im Spiel;
> der Champion lernt zusätzlich auf dem Mehrspieler-Server (fps.ms) aus allen Kämpfen. Mit **F1** sieht man
> live, was im Automaten passiert; der Menüpunkt **KI-Statistik** zeigt die Lernkurve.
> Chiptune-Sound und Menü-Melodie werden per Code erzeugt. Es folgt die Präsentations-Doku.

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
| `train.bat` | Trainiert die KI ohne Grafik (jede Stufe einzeln, neu oder weiter) |
| `start_multiplayer_server.bat` | Startet den Mehrspieler-Server (Mensch gegen Mensch über das Netzwerk) |
| `build_exe.bat` | Baut `KI-im-Ring.exe` (läuft ohne Python) und stellt sie auf Wunsch zum Download bereit |
| `run_tests.bat` | Führt alle automatischen Tests und einen kurzen Smoke-Test aus |

**Wo rechnet Volt?** Direkt im Spiel, mit dem gespeicherten Modell der gewählten Stufe (unten
rechts im Kampf steht z. B. „KI: CHAMPION“). Nach jedem Kampf speichert das Spiel, was Volt gelernt
hat (Champion: Q-Tabelle, alle Stufen: Vorhersage über dich), und schreibt eine Zeile ins
Kampf-Protokoll für die KI-Statistik. Der Champion lernt außerdem auf dem Mehrspieler-Server aus
allen geteilten Kämpfen (siehe „Der Champion lernt auf dem Server mit“).

Optionen, z. B. `start_game.bat --scene fight --difficulty champion`:

- `--scene title|fight|stats|settings|multiplayer|tutorial` – mit welchem Bildschirm das Spiel startet (Standard: Titel)
- `--difficulty anfaenger|profi|champion` – Schwierigkeitsstufe beim Direktstart
- `--offline` – ohne Internet: keine Update-Prüfung, keine Kämpfe teilen
- `--smoke` – Bot gegen KI, beendet sich nach `--seconds` Sekunden selbst (Absturz-Test)

Ablauf gegen die KI: Titel → GEGEN DIE KI → Gegner wählen (Anfänger / Profi / Champion) → Kampf über 3 Runden → Ergebnis
(Sieger, Treffer, Trefferquote, Blocks …) → Revanche oder Hauptmenü.

## EXE bauen und verteilen

Mit **`build_exe.bat`** entsteht aus dem Spiel eine einzige Datei **`dist\KI-im-Ring.exe`** (gut 25 MB).
Sie enthält Python, pygame-ce, numpy, das ganze Spiel und die trainierte KI – Mitspieler brauchen
also nichts zu installieren.

1. `build_exe.bat` doppelklicken. Es fragt, ob die EXE gleich zum Herunterladen bereitgestellt
   werden soll (J/N), und dann nach der **Versionsnummer** (Enter übernimmt den Vorschlag,
   z. B. 1.0.0 → 1.0.1).
2. Das Skript lässt die Tests laufen, baut die EXE (1–3 Minuten) und startet sie zum Selbsttest
   kurz im Smoke-Test-Modus (ein Spielfenster ist ein paar Sekunden zu sehen).
3. Mit „J“ landet die EXE zusätzlich in **`downloads/`**. Danach hochladen:
   `git add shared/version.py downloads` → `git commit -m "Version 1.0.1"` → `git push`.
   fps.ms baut den Server neu und bietet die EXE an.

**Herunterladen:** Auf der Webseite des Servers erscheint der Bereich **„Spiel herunterladen“**
mit Versionsnummer und Größe. Die Datei kommt direkt vom Server (`/download`).

**Automatische Updates:** Die EXE fragt beim Start den eingestellten Server, ob es eine neuere
Version gibt (`/api/version`). Wenn ja, steht im Titelbildschirm **„NEUE VERSION … VERFÜGBAR –
U: JETZT AKTUALISIEREN“**. Mit **U** lädt das Spiel die neue EXE herunter (mit Fortschrittsbalken
und Prüfsumme), mit **Enter** startet es neu: Ein kleines Hilfsskript wartet, bis das Spiel
geschlossen ist, ersetzt die Datei und startet die neue Version (Protokoll:
`%TEMP%\ki-im-ring-update.log`). Wer das Spiel mit `start_game.bat` startet, bekommt mit U
stattdessen die Download-Seite im Browser.

**Gut zu wissen:**

- Die EXE speichert Einstellungen, Lernstand und Spielerprofil in `%APPDATA%\KI im Ring`. Nach
  einem Update werden dort die Modelle und Trainings-Logs durch die neuen ersetzt; Einstellungen,
  Spielerprofil und das Protokoll der eigenen Kämpfe bleiben erhalten.
- Als Server-Adresse ist in der EXE die aus deinen eigenen Einstellungen voreingestellt
  (z. B. `volt.hostedbyfps.com`), damit Mitspieler sofort online spielen können.
- Windows kennt die EXE nicht (sie ist nicht signiert). Beim ersten Start einer heruntergeladenen
  EXE warnt SmartScreen: **„Weitere Informationen“ → „Trotzdem ausführen“**. Updates über das Spiel
  selbst lösen diese Warnung nicht aus.
- Die EXE liegt im Git-Repository, damit der Server (fps.ms) sie ausliefern kann. Jede Version macht das
  Repository um gut 25 MB größer – für ein Schulprojekt mit einigen Versionen ist das in Ordnung.
- Direkt in der Konsole: `build_exe.bat --version 1.2.0 --publish` (ohne Fragen),
  `--ohne-tests`, `--ohne-selbsttest`, `--server ADRESSE` (andere Voreinstellung).

## Mehrspieler (Mensch gegen Mensch)

Zwei Spieler boxen über das Netzwerk gegeneinander – jeder an seinem eigenen PC.

1. **Server starten:** auf *einem* Rechner `start_multiplayer_server.bat` doppelklicken und das
   Fenster offen lassen. Es zeigt die Adressen an, unter denen der Server erreichbar ist
   (z. B. `192.168.1.20:8766`). Beim ersten Start fragt die Windows-Firewall nach – „Zulassen“.
2. **Server wählen:** Unter **EINSTELLUNGEN → SERVER** (oder direkt im Mehrspieler-Menü) klappt
   eine Liste auf: **INTERNET** (fps.ms), **PI-WLAN**, **DIESER PC** (`127.0.0.1:8766`), früher
   benutzte Adressen und **ANDERE ADRESSE ...** zum Eintippen (oder Einfügen mit **Strg+V**).
   Das Spiel prüft zuerst, ob dort wirklich ein KI-im-Ring-Server erreichbar ist; nur dann wird
   der Server gespeichert.
3. **Name:** Beim ersten Öffnen von **MEHRSPIELER** fragt das Spiel nach deinem Namen (2 bis 10
   Zeichen). Jeden Namen gibt es nur **einmal**: Der Server legt dafür ein Konto an und gibt dem
   Spiel einen geheimen Schlüssel (steht in `einstellungen.json` – nicht weitergeben). Danach meldet
   sich das Spiel bei jeder Verbindung automatisch an; ändern lässt sich der Name nicht mehr. Er
   steht im Kampf, im Turnierbaum und bei öffentlichen Partys.
4. **Party erstellen:** Spieler A wählt **PARTY ERSTELLEN**, stellt Art und Sichtbarkeit ein und
   bekommt einen **4-stelligen Code**.
5. **Beitreten:** **PARTY BEITRETEN** zeigt beides auf einem Bildschirm: oben den Code eintippen
   (oder mit Strg+V einfügen), unten die Liste der öffentlichen Partys – auswählen und Enter oder
   einfach anklicken.

**Raspberry Pi mit eigenem WLAN:** Ein Raspberry Pi kann Server *und* WLAN zugleich sein – die
Laptops verbinden sich mit seinem WLAN, ganz ohne Internet und Firewall-Freigaben. Einrichten
mit `bash pi/einrichten.sh` auf dem Pi, im Spiel dann in der Server-Liste **PI-WLAN** wählen.
Schritt für Schritt: [pi/ANLEITUNG.md](pi/ANLEITUNG.md). Jeder Server hat eigene
Konten; das Spiel merkt sich die Konten aller Server, beim Wechsel geht nichts verloren.

**Spieler entfernen (kicken):** Im Turnier-Warteraum hat der Ersteller neben jedem Teilnehmer ein
**X** zum Anklicken. Im Duell gibt es für den Ersteller nach dem Kampf **GEGNER ENTFERNEN** – die
Party wartet dann mit demselben Code auf einen neuen Mitspieler. Wer entfernt wurde, sieht eine
Meldung und kann derselben Party (unter demselben Namen) nicht gleich wieder beitreten.

**Kronen, Krone und Spind:**

- Für jeden gewonnenen Online-Kampf (Duell oder Turnierkampf) gibt es **+1 Krone**. Siege, weil
  der Gegner aufgibt oder geht, zählen nicht. Den Stand zeigt das Mehrspieler-Menü.
- Wer ein **Turnier gewinnt**, trägt eine **Krone auf dem Kopf** – in jedem Kampf, auch gegen die
  KI. Wer den Kronenträger online besiegt (nicht durch Aufgabe), **übernimmt die Krone**; wer ein
  Turnier verliert, gibt sie ab.
- Im **SPIND** (Mehrspieler-Menü) kauft man mit Kronen Accessoires: Stirnband (3), Sonnenbrille
  (5), Cap (8), Zylinder (15) und Meistergürtel (25). Der Boxer links probiert das ausgewählte
  Teil gleich an (Vorschau, auch vor dem Kauf). Gekauftes zieht man mit Enter an und aus;
  pro Platz (Kopf, Augen, Bauch) trägt man eines, die Krone verdeckt eine Mütze. Online sieht
  auch der Gegner die Sachen. Konten liegen auf dem Server in derselben Datenbank wie der
  Champion (sonst in `live_daten/spieler.json`), siehe `server/accounts.py`.

**Power-ups (Option beim Party-Erstellen):** Ist **POWER-UPS: AN**, hält der Server den Kampf
nach 15 Sekunden und danach alle 30 Sekunden Kampfzeit kurz an – die Uhr steht still. Beide
Boxer bekommen dieselbe Aufgabe, wer sie zuerst löst, bekommt das vorher angesagte Power-up:

- *Minispiele:* **Mathe** (Ergebnis eintippen) oder **Tippen** (Wort/Satz abtippen wie bei
  Typeracer), jeweils mit Enter abschicken. Falsche Antworten sperren kurz.
- *Power-ups:* **Kraft** (8 Sekunden 50 % mehr Schaden), **Schild** (fängt bis zu 20 Schaden ab,
  höchstens 12 Sekunden), **Heilung** (+20 Leben), **Ausdauer** (sofort voll). Was gerade wirkt,
  steht unter den Lebensbalken. Zuschauer sehen das Minispiel mit.
- Kämpfe mit Power-ups gehen nicht ans Champion-Training (sie lassen sich nicht exakt
  nachspielen). Alle Zahlen stehen in `shared/config.py` (`POWERUP_...`), die Logik in
  `server/powerups.py`, die Einblendung in `client/scenes/minigame.py`.

**Privat oder öffentlich:** Eine *private* Party findet man nur mit dem Code. Eine *öffentliche*
steht zusätzlich in der Liste im Spiel und auf der Webseite des Servers, bis sie voll ist.

**Duell oder Turnier:**

- *Duell:* zwei Spieler, ein Kampf, danach Revanche, wenn beide wollen.
- *Turnier:* K.-o.-System mit 4, 8 oder 16 Plätzen. Es startet von selbst, wenn alle Plätze besetzt
  sind; der Ersteller kann es mit Enter auch früher starten (ab 2 Spielern, freie Plätze werden
  zu Freilosen). Der **Turnierbaum** zeigt alle Paarungen und Ergebnisse live. Wer verliert,
  scheidet aus und kann **live zuschauen**: einen laufenden Kampf im Turnierbaum anklicken (oder
  Enter, W/S wählt den Kampf) – man sieht ihn genau wie die Boxer, ESC führt zurück zum Baum.
  Beginnt der eigene nächste Kampf, geht es automatisch dorthin. Zwischen den Runden sind
  8 Sekunden Pause. Bei einem
  Unentschieden kommt weiter, wer mehr Lebenspunkte hat. Wer das Turnier verlässt, gibt auf –
  der Gegner kommt kampflos weiter.

Kopieren und Einfügen: Im Adressfeld gehen **Strg+V** (einfügen), **Strg+C** (kopieren),
**Strg+X** (ausschneiden) und **Entf** (Feld leeren). Im Warteraum kopiert **Strg+C** den
Party-Code (zum Verschicken per Chat), bei der Code-Eingabe fügt **Strg+V** ihn ein.

**Spielerfarben:** Der Server lost jedem Spieler beim Erstellen oder Beitreten **zufällig** eine
Farbe aus (Blau, Rot, Grün, Gelb, Orange, Weiß, Grau, Braun) – wählen kann man sie nicht. In einer
Party und in einem Turnier hat **jeder eine andere Farbe** (8 Farben für bis zu 8 Plätze). Die
Farbe färbt **Handschuhe und Hose** des eigenen Boxers und steht **beim Namen** – im Kampf, im
Ergebnis, im Turnierbaum und auf der Webseite. Im Warteraum steht „DEINE FARBE: …“, zu Beginn
jedes Kampfs „DU BIST …“. So weiß jeder sofort, welcher Boxer er ist. Gegen die KI bekommt man
ebenfalls eine zufällige Farbe (nie Gelb – das hat Volt).

Wer die Party erstellt, boxt links, wer beitritt, rechts. Für beide gilt:
A bewegt den eigenen Boxer nach links, D nach rechts. Nach dem Kampf gibt es eine Revanche,
wenn beide sie wählen. Mit Esc öffnet man ein Menü zum Verlassen (der Kampf läuft dabei weiter).

**Wo kann der Server laufen?**

- *Gleicher PC:* zum Ausprobieren zwei Spiele und den Server auf einem Rechner starten.
- *Gleiches Netzwerk (WLAN/LAN):* Server auf einem PC, die anderen verbinden sich mit seiner IP.
- *Internet:* Server bei fps.ms hosten (siehe unten) oder Port 8766 im Router an den
  Server-PC weiterleiten. Die Spieler tragen dann diese Adresse ein.

**Hosten bei fps.ms (GitHub-Deployment):**

1. Container mit Python anlegen und das GitHub-Repository verbinden.
2. **Deploy-Skript:** nichts ändern – das Standard-Skript holt den Code und installiert
   `requirements.txt` nach `.local`.
3. **Startup:** „App py file“ bleibt **`app.py`**. Diese Datei im Projekt startet den
   Mehrspieler-Server; den Port nimmt er aus `SERVER_PORT` (gibt fps.ms vor), die Pakete findet er
   in `.local`.
4. Nach dem Deploy steht im Panel unter **Console** die **Public URL**, z. B.
   `faint-forge.hostedbyfps.com`. Im Spiel unter **EINSTELLUNGEN → SERVER → ANDERE ADRESSE ...**
   genau diese Adresse eintragen (ohne `https://`; ist es ein anderer Server als
   `volt.hostedbyfps.com`, auch `INTERNET_SERVER_ADDRESS` in `shared/config.py` ändern); das Spiel verbindet sich automatisch verschlüsselt (wss, Port 443).
   Die Server-Prüfung zeigt sofort, ob es klappt. Im Browser zeigt dieselbe Adresse die Webseite.
5. Bei jedem `git push` baut fps.ms neu (Verlauf und Statistik beginnen dann leer).

**Die Webseite des Servers:** Öffnet man die Adresse des Servers im Browser (lokal
`http://127.0.0.1:8766/`, bei fps.ms `https://mein-server.hostedbyfps.com`), sieht man eine Seite im
Look des Spiels – gleiche 16-Farben-Palette, gleiche Pixel-Schrift, im Hintergrund das **Publikum**
der Halle (Pixel-Köpfe, Scheinwerfer, Blitzlichter; je mehr Kämpfe laufen, desto unruhiger). Im
Browser-Tab steht das Spiel-Symbol (roter Boxhandschuh) als Favicon. Alles steht in Boxen:

- **Kopfzeile:** Titel, Server-Status, Laufzeit („Online seit …“) und ein kleiner Knopf
  **Spiel laden** mit Version und Größe.
- **Jetzt gerade:** Anzeigetafel mit Spieler online, laufenden Kämpfen, Duell-Partys und
  Turnieren (mit Mini-Verläufen) und darunter **Spieler online in der letzten Stunde** als Linie –
  mit der Maus darauf zeigt sie Uhrzeit, Spieler und laufende Kämpfe.
- **Live-Kämpfe:** jedes laufende Duell und jeder Turnierkampf mit Namen in Spielerfarbe,
  Lebens- und Ausdauerbalken, Runde, Rundenuhr, Treffern und Zahl der Zuschauer im Spiel.
- **Turniere:** der Turnierbaum laufender Turniere.
- **Öffentliche Partys**.
- **Verlauf:** Kennzahlen seit dem Start (Kämpfe, K.-o.-Quote, Turniere, Rekord), **So enden die
  Kämpfe** (K.O. / Punkte / Aufgabe) und **Meiste Siege** als sortierte Balken, die letzten
  40 Kämpfe – ein Klick klappt die **Gegenüberstellung** beider Boxer auf (Balken von der Mitte
  nach außen in den Spielerfarben: Treffer, Schläge, Quote, Schaden, Konter, Geblockt,
  Ausgewichen, Leben am Ende) – und die **beendeten Turniere** mit Turnierbaum.

Die Grafiken sind einfarbig (gelb), die Spielerfarben kennzeichnen nur Spieler und stehen immer
neben dem Namen. Alles aktualisiert sich jede Sekunde (`/api/stats` liefert es als JSON).
Verlauf und Zeitreihe liegen nur im Speicher: Startet der Server neu (z. B. nach einem
Deploy), beginnen sie leer. Code: `server/website.py`.

**Admin-Bereich (`/admin`):** Unter `http://SERVER/admin` (z. B. `http://10.42.0.1:8766/admin`
oder `https://volt.hostedbyfps.com/admin`) verwaltet man Spieler und Partys:

- *Spieler:* alle Konten mit Suche – Kronen setzen, Krone geben/nehmen, Accessoires im Spind
  geben/nehmen, Konto **sperren** (fliegt sofort raus; das Spiel zeigt „DEIN KONTO IST GESPERRT“)
  oder **löschen**. Änderungen gelten sofort, auch für Spieler, die gerade online sind.
- *Live:* wer gerade verbunden ist (**rauswerfen**) und alle Partys/Turniere (**schließen**).
- **Passwort:** steht nie im Code. Entweder die Umgebungsvariable **`ADMIN_PASSWORT`** setzen
  (z. B. bei fps.ms, wie `CHAMPION_DB`) oder das Passwort in die Datei **`admin_passwort.txt`**
  im Projektordner schreiben (steht in `.gitignore` – nie committen!). Ohne Passwort ist der
  Admin-Bereich aus; nach 5 falschen Versuchen ist er 5 Minuten zu. Das Passwort bleibt nur im
  geöffneten Browser-Tab gespeichert. Code: `server/admin.py`, Seite: `server/admin_page.py`.

**Gegen Lags:**

- Der Server rechnet jeden Kampf mit 60 Ticks pro Sekunde, schickt den Zustand aber nur
  **30-mal pro Sekunde** (`config.SNAPSHOT_EVERY`). Treffer und andere Ereignisse werden gesammelt
  mitgeschickt, K.O. und Rundenwechsel gehen sofort raus. Jeder Zustand wird nur einmal in Text
  umgewandelt und direkt in die Leitungen geschrieben (keine Warteschlange pro Spieler).
- Die Datenbank wird nie im Kampf-Takt gelesen (ein Hintergrund-Thread holt den Champion-Stand).
- Das **Champion-Training pausiert, solange gekämpft wird**, und nimmt den Kämpfen keine Rechenzeit.
- **Messen:** Im Online-Kampf steht unten rechts der **Ping** (Weg zum Server und zurück). Die
  Webseite zeigt oben rechts den **Takt** des Servers (wie viele ms ein Tick höchstens zu spät
  kam) und seine **CPU-Last**. Hoher Ping = Internet; „Takt verzögert“ oder CPU nahe 100 % = der
  Server ist zu schwach. Lasttest auf einem PC: 20 gleichzeitige Kämpfe brauchen gut 40 % eines Kerns.

**Wie es technisch funktioniert** (`server/multiplayer_rooms.py`, `shared/netplay.py`): Der Server
rechnet jeden Kampf mit derselben Engine wie im Einzelspieler („server-autoritativ“). Die Spiele
schicken nur Tastendrücke und bekommen 60-mal pro Sekunde den Spielzustand zurück. So sehen beide
dasselbe, und niemand kann schummeln. Auch das Turnier ist ein Automat:
WARTEN → LÄUFT (Runde für Runde) → BEENDET.

## Tutorial

Beim **allerersten Start** beginnt das Spiel mit einem kurzen **Tutorial**: ein Übungskampf, in
dem Volt nur Trainingspuppe ist. Schritt für Schritt kommen Bewegen, Jab, Haken, Uppercut (Volt
duckt sich – der Uppercut trifft trotzdem), Ducken und Blocken (Volt schlägt Jabs), zum Schluss
Ausdauer und Runden. Jeder Schritt hat eine kleine Aufgabe („Triff Volt 3-mal mit dem Jab“);
geschafft → „GUT GEMACHT!“ → nächster Schritt. Niemand geht K.O., die Uhr steht still. Angezeigt
werden die **eigenen** Tasten aus der Tastenbelegung.

**ESC** (oder der Knopf **ÜBERSPRINGEN**) beendet das Tutorial jederzeit. Danach startet es nicht
mehr von selbst; im Titelmenü kann man es unter **TUTORIAL** wiederholen. Wer schon vorher
gespielt hat (vorhandene `einstellungen.json`), bekommt es nicht automatisch.
Code: `client/scenes/tutorial_scene.py`, Direktstart: `start_game.bat --scene tutorial`.

## Steuerung

| Taste | Aktion |
|---|---|
| A / D | Schritt zurück / vor |
| J | Jab (schnell, wenig Schaden) |
| K | Haken (langsamer, mehr Schaden) |
| L | Uppercut (langsam, viel Schaden, trifft geduckte Gegner doppelt) |
| S (halten) | Ducken (weicht Jab und Haken aus) |
| Leertaste (halten) | Blocken (wenig Schaden, kostet Ausdauer) |
| F1 | DEBUG-Ansicht ein/aus (siehe unten) |
| F11 | Vollbild |
| Esc | Pause-Menü (Weiter / Aufgeben / Beenden); im Titelmenü zweimal Esc = Spiel beenden |
| M | Ton an/aus |
| W/S + Enter | In Menüs auswählen und bestätigen |

Die Tasten stehen zentral in `shared/config.py` (`CONTROLS`).

**Maus:** Alle Menüs lassen sich auch mit der Maus bedienen – Eintrag anfahren wählt ihn aus,
**Linksklick** bestätigt, **Rechtsklick** geht zurück (wie Esc), das **Mausrad** blättert. Bei
Einstellungen ändert ein Klick auf die linke/rechte Hälfte des Werts ihn wie A/D. Oben links gibt
es meist einen Knopf **< ZURÜCK**. Im laufenden Kampf ist die Maus aus (und unsichtbar), im
Pausenmenü geht sie wieder. Technik: Klickbares meldet sich beim Zeichnen als „Klickfläche“ an,
ein Klick löst dieselbe Taste aus wie die Tastatur (`client/mouse.py`).

## Regeln in Kürze

- Jeder Schlag hat drei Phasen: **Startup → Active → Recovery**. Treffen kann er nur in der Active-Phase
  und nur, wenn der Gegner in Reichweite ist.
- Wer in seiner eigenen Recovery-Phase getroffen wird, nimmt **Konter-Schaden** (×1,5).
- Getroffene Kämpfer sind kurz im **Hitstun** und können nichts tun.
- **Ausdauer** sinkt bei Schlägen und geblockten Treffern und erholt sich am schnellsten beim Stillstehen.
  Ohne genug Ausdauer sind Schläge halb so stark und langsamer.
- **Blocken** kostet halb so viel Ausdauer wie der Schlag des Gegners. Reicht die Ausdauer nicht mehr,
  bricht die Deckung („DECKUNG WEG!“) und der Schlag trifft voll.
- **3 Runden à 45 Sekunden.** K.O. beendet den Kampf sofort, sonst gewinnt, wer mehr Schaden verursacht hat.

Alle Zahlen (Schaden, Phasenlängen, Reichweiten, Ausdauer, Rundenlänge) stehen in `shared/config.py`.

## Projektstruktur

```
shared/   Spielregeln ohne Grafik (von Spiel, Training UND Mehrspieler-Server benutzt)
  config.py    alle Balancing-Werte und die Steuerung
  actions.py   die Aktionen (Jab, Haken, Block, ...)
  fighter.py   der Kämpfer als endlicher Automat (Übergangstabelle TRANSITIONS)
  engine.py    deterministische Kampfsimulation mit 60 Ticks pro Sekunde
  observation.py was die KI "sieht": Abstand, HP, Ausdauer ... in wenigen Stufen
  netplay.py     Nachrichtenformate Spiel <-> Mehrspieler-Server
  version.py     Versionsnummer des Spiels (setzt build_exe.bat)
  palette.py     die 16-Farben-Palette (Spiel und Server-Webseite)
  player_colors.py die Spielerfarben (Handschuhe, Hose, Name)
  accessories.py die Accessoires aus dem Spind (Preise in Kronen) und die Krone
  powerups.py    Power-ups und Minispiele (Mathe, Tippen) im Mehrspieler
  pixel_glyphs.py die Zeichen der Pixel-Schrift (Spiel und Server-Webseite)
  player_input.py Tasten -> Aktionen mit Eingabe-Puffer (Spiel und Mehrspieler-Server)
ai/       die KI
  tactical_fsm.py  taktischer Automat (AGGRESSIV / DEFENSIV / KONTER / ERHOLEN)
  predictor.py     Markov-Vorhersage der nächsten Spieleraktion
  q_agent.py       tabellarisches Q-Learning (Q-Tabelle als JSON)
  reward.py        Belohnung für das Lernen
  brain.py         verbindet Automat + Vorhersage + Q-Learning zu einer Entscheidung
  replay.py        Kämpfe aufzeichnen, exakt nachspielen und daraus lernen
  scripted_bots.py drei einfache Gegner (Zufall, Aggressiv, Defensiv) fürs Training
  training.py      Kämpfe ohne Grafik austragen (Grundlage fürs Training)
client/   das Spiel mit Fenster (pygame-ce)
  main.py          Hauptschleife, Fixed Timestep, Smoke-Test
  app.py           gemeinsame Ressourcen (Schrift, Sprites, Ring)
  ai_player.py     Volt im Kampf: Gehirn im Spiel, speichert nach dem Kampf, Kampf-Protokoll
  champion_sync.py Kämpfe an den Server schicken, neuesten Champion holen
  multiplayer.py   Verbindung zum Mehrspieler-Server und Server-Prüfung
  updater.py       Update-Prüfung, Download und Austausch der EXE
  userdata.py      EXE: Daten im Benutzerordner (%APPDATA%\KI im Ring) vorbereiten
  clipboard.py     Zwischenablage (Strg+C / Strg+V)
  mouse.py         Maussteuerung: Klickflächen lösen dieselben Tasten aus wie die Tastatur
  fsm_view.py      DEBUG-Ansicht (F1)
  settings.py      eigene Einstellungen (einstellungen.json)
  stats_data.py    liest Trainings- und Kampfdaten für die KI-Statistik
  scenes/          Bildschirme: Titel, Tutorial, Gegnerwahl, KI-Statistik, Einstellungen, Kampf, Ergebnis,
                   Mehrspieler (online_scenes.py), Server-Liste (server_picker.py), Spind (locker_scene.py), Minispiele (minigame.py)
  render/          Grafik: palette.py (16 Farben), pixel_font.py, sprites.py (Boxer),
                   ring.py (Halle/Publikum), hud.py, effects.py (Wackeln, Blitz, Funken),
                   charts.py (Diagramme im Pixel-Stil)
server/   Training und Mehrspieler-Server
  trainer.py       Training mit Curriculum (adaptiv / Self-Play), bester Stand, CSV und Lernkurve
  live_training.py Champion lernt auf dem Mehrspieler-Server aus echten Kämpfen (eigener Prozess)
  champion_store.py  Speicher für den Champion: MySQL-Datenbank oder Dateien
  multiplayer_server.py  Mehrspieler-Server: Netzwerk-Teil (WebSockets, Takt, Web-Anfragen)
  multiplayer_rooms.py   Logik: Kämpfe, Duell-Partys, Turniere, öffentliche Liste, Statistik
  accounts.py            Spielerkonten: einmalige Namen, Kronen, Krone, Spind (Datenbank oder Datei)
  powerups.py            Power-ups: Kampf anhalten, Minispiel-Duell leiten, Power-up verteilen
  website.py             Webseite des Servers im Spiel-Design mit Live-Statistik
  admin.py, admin_page.py  Admin-Bereich /admin: Spieler und Partys verwalten (mit Passwort)
  downloads.py           liefert die Spiel-EXE aus (/download) und meldet die Version
requirements-build.txt   nur zum Bauen der EXE (PyInstaller)
tools/build_exe.py       baut die EXE (wird von build_exe.bat aufgerufen)
pi/                      Raspberry Pi als Server mit eigenem WLAN (einrichten.sh, wlan.sh, status.sh, ANLEITUNG.md)
downloads/               die veröffentlichte EXE + version.json (liefert der Server aus)
app.py                   Startdatei für Hoster, die app.py starten (z. B. fps.ms)
live_daten/              Champion-Training auf dem Server (entsteht dort, nicht im Git)
  models/          gelernte Q-Tabellen: anfaenger.json, profi.json, champion.json
  models/profiles/ Vorhersage-Statistik pro Spielerprofil (nicht im Git)
  models/checkpoints/ Zwischenstände fürs Self-Play (nicht im Git)
  logs/            training.csv, lernkurve.png, training_summary.json, live_kaempfe.csv
tests/    automatische Tests (pytest)
docs/     Erklär-Doku für die Präsentation (Meilenstein 7)
```

## Die KI in Kürze

Volt entscheidet alle 4 Ticks neu, wenn sein Boxer handlungsfähig ist, und zusätzlich sofort
(„Reflex“), sobald er sieht, dass du die Phase wechselst – zum Beispiel ausholst. Er sieht den Kampf
aber mit einer menschlichen **Reaktionszeit** (0,23–0,4 s je nach Stufe, mit zufälliger Schwankung
von ±3 Ticks), damit er fair bleibt: Auf einen schnellen Jab kann er nicht rechtzeitig reagieren,
er muss ihn vorhersagen.

1. **Taktischer Automat** (`ai/tactical_fsm.py`): Aus der Situation werden Signale berechnet
   (z. B. `AUSDAUER_NIEDRIG`, `LUECKE`, `RUECKSTAND`). Eine Übergangstabelle bestimmt daraus die Taktik:
   AGGRESSIV, DEFENSIV, KONTER oder ERHOLEN. Jede Taktik erlaubt nur bestimmte Aktionen, und ein
   **Reichweiten-Filter** streicht Schläge, die dich gar nicht erreichen können. Stehst du weit weg,
   bleibt einem aggressiven Volt nur „Vor“: Er kommt zu dir. Duckst du dich, sind Jab und Haken
   gesperrt (sie gingen über dich hinweg) – dann bleibt nur der Uppercut, notfalls geht Volt dafür näher ran.
2. **Vorhersage** (`ai/predictor.py`): Volt zählt, welche Aktion du nach deinen letzten 1–2 Aktionen
   machst (Markov-Kette), und schätzt so deine nächste Aktion.
3. **Beobachtung** (`shared/observation.py`): Der Zustand für die Q-Tabelle besteht aus Abstand,
   eigener Ausdauer, deiner Phase (beim Ausholen mit Schlagart – gegen den Haken hilft Ducken, gegen
   den Uppercut ist Ducken falsch), der Vorhersage und der Taktik. Die HP stehen bewusst nicht darin:
   Den HP-Unterschied kennt schon der taktische Automat. So hat die Tabelle nur 2376 mögliche
   Zustände und Volt lernt schnell.
4. **Q-Learning** (`ai/q_agent.py`): Unter den erlaubten Aktionen wählt Volt die mit dem höchsten
   Q-Wert. Nach jeder Entscheidung wird der Wert mit der Belohnung verbessert:
   `Q(s,a) ← Q(s,a) + α·(r + γ·max Q(s',a') − Q(s,a))`.

| Stufe | Zufall (ε) | Reaktionszeit | Lernt im Kampf weiter |
|---|---|---|---|
| Anfänger | 30 % | 24 Ticks (0,40 s) | nein |
| Profi | 10 % | 18 Ticks (0,30 s) | nein |
| Champion | 3 % | 14 Ticks (0,23 s) | ja, speichert nach jedem Kampf |

Die Vorhersage (was du als Nächstes machst) lernt bei **allen** Stufen mit und wird pro
Spielerprofil gespeichert.

## DEBUG-Ansicht (F1)

Während des Kampfes zeigt **F1** live, wie die KI arbeitet (standardmäßig aus):

- **Links – taktischer Automat (Ebene 2):** die vier Zustände AGGRESSIV, DEFENSIV, KONTER und ERHOLEN
  als Graph. Der aktive Zustand leuchtet, jeder Pfeil ist ein Übergang aus der Übergangstabelle,
  die Zahl daran sagt, wie oft er in diesem Kampf benutzt wurde. Ein gerade benutzter Pfeil blinkt
  gelb. Darunter: der letzte Wechsel und das Signal, das ihn ausgelöst hat.
- **Rechts – Gedanken der KI:** was Volt „sieht“ (Abstand, HP, Ausdauer, Phase des Gegners), die
  Q-Werte der erlaubten Aktionen (die gewählte ist markiert, „zufällig ausprobiert“ = Erkunden),
  die letzte Belohnung und die Vorhersage „Spieler macht vermutlich: …“ mit Wahrscheinlichkeiten.
- **Unten – Kämpfer-Automat (Ebene 1) beider Boxer:** aktueller Zustand mit Timer und die aktive
  Phase (Ruhe, Laufen, Start, Aktiv, Erholung, Block, Ducken, Stun, K.O.).

Ob die Ansicht beim Kampfstart an ist und wie groß sie ist (klein/mittel/groß), stellst du unter
**Einstellungen** ein. Code: `client/fsm_view.py`.

## Einstellungen (Menü)

- **Effekte / Musik:** Lautstärke in 10-%-Schritten (A/D).
- **DEBUG beim Start:** DEBUG-Ansicht zu Beginn jedes Kampfes an oder aus (Standard: aus).
- **DEBUG-Größe:** klein, mittel oder groß.
- **Steuerung:** zeigt alle Tasten. Zum Ändern: Zeile wählen, Enter, neue Taste drücken. Ist sie schon vergeben,
  tauschen die beiden Steuerungen ihre Tasten. F11 bleibt immer Vollbild.
- **Server:** Adresse des Mehrspieler-Servers (wird vor dem Speichern geprüft, siehe Mehrspieler).
- **Standard:** Ton, DEBUG-Ansicht und Tasten zurück auf die Werte aus `shared/config.py`
  (Name und Server bleiben).

Alles wird sofort in `einstellungen.json` im Projektordner gespeichert (nicht im Git).

## KI-Statistik (Menü)

Der Menüpunkt **KI-STATISTIK** zeigt die Lernkurve einer Stufe (mit A/D wechseln) aus
`server/logs/training_<stufe>.csv` als zwei Diagramme (Siegquote und Belohnung, gleitender
Durchschnitt über 100 Kämpfe, Trainingsphasen markiert) und daneben: Trainingskämpfe pro Stufe,
Größe der Q-Tabelle, Siegquoten der Stufe gegen die Bots, Kämpfe gegen Menschen und deine
Lieblingsaktion laut Vorhersage.

## Der Champion lernt auf dem Server mit

Der Mehrspieler-Server trainiert den **Champion** mit echten Kämpfen weiter:

- **Duelle und Turnierkämpfe** zeichnet der Server selbst auf.
- **Kämpfe gegen die KI** (jede Stufe) schickt jedes Spiel nach dem Kampf an den Server – nur die
  Tastendrücke beider Boxer, kein Name. Abschaltbar unter **EINSTELLUNGEN → KÄMPFE TEILEN**.

Ein Kampf wird nur als Folge von Eingaben gespeichert (wenige KB), denn die Engine ist
deterministisch: Nachgespielt kommt exakt derselbe Kampf heraus. Ein eigener **Lern-Prozess**
(damit laufende Kämpfe nicht ruckeln) spielt jeden Kampf nach und prüft, ob das gemeldete
Ergebnis stimmt – sonst wird er verworfen. Dann lernt der Champion aus **beiden** Boxern: Er sieht
jede Situation so, wie er sie im Kampf sehen würde (Reaktionszeit, Taktik, Vorhersage), und
bewertet per Q-Learning die Aktion, die der Mensch bzw. die KI wirklich gemacht hat
(`ai/replay.py`). Nach jedem Kampf trainiert er zusätzlich kurz gegen die Bots, damit er nichts
verlernt. Alle 20 Kämpfe wird geprüft (40 Kämpfe gegen jeden Bot, **reproduzierbar**: jeder
Prüfkampf hat einen festen Zufallsstart, dasselbe Modell bekommt immer denselben Wert): Nur wenn er nicht schlechter
geworden ist, wird der neue Stand **veröffentlicht**; deutlich schlechter → zurück zum letzten
guten Stand (`server/live_training.py`).

- **Die EXE** holt sich beim Start den neuesten veröffentlichten Champion (`/api/champion`).
- **Die Webseite** zeigt unter „Champion lernt mit“ Version, Zahl der gelernten Kämpfe (nach
  Duellen, Turnieren und Kämpfen gegen die KI) und die Stärke.
- **Gespeichert** wird in der **Champion-Datenbank** (MySQL), wenn Zugangsdaten eingetragen sind –
  sonst in `live_daten/` (nicht im Git; anderer Ordner: Umgebungsvariable `KI_DATEN`).
- **Ins Projekt holen** (zum Committen): `python -m tools.pull_champion`.

**Champion-Datenbank (dauerhaft, gemeinsam für Server und lokales Training):**

Mit einer MySQL-Datenbank arbeiten der Server und dein PC mit **demselben** Champion: Das Spielen
trainiert ihn auf dem Server, und `train.bat` trainiert ihn lokal weiter. In der Datenbank liegen
alle veröffentlichten Versionen (mit Stärke und Quelle: repository / server / lokal), der Stand des
Trainings und die Kämpfe, die noch gelernt werden müssen (`server/champion_store.py`).

- **Zugangsdaten nie ins Git!** Format: `mysql://BENUTZER:PASSWORT@HOST:3306/DATENBANK`
  (ein `jdbc:` davor ist erlaubt; Sonderzeichen im Passwort URL-kodiert, z. B. `^` = `%5E`).
  - **Auf dem Server (fps.ms):** im Panel die Umgebungsvariable **`CHAMPION_DB`** mit dieser
    Adresse anlegen und den Server neu starten. In der Konsole steht dann
    „Champion-Training: an (Datenbank mysql://…:***@…)“.
  - **Lokal:** die Adresse in die Datei **`champion_db.txt`** im Projektordner schreiben (steht in
    `.gitignore`).
- **Lokal trainieren:** `train.bat` → Champion → **Weitertrainieren** holt den aktuellen Champion
  aus der Datenbank, lernt zuerst alle aufgezeichneten Kämpfe, die in ihm noch nicht stecken
  (Duelle, Turniere, Kämpfe gegen die KI), trainiert dann gegen die Bots und legt das Ergebnis dort ab – **nur wenn es nicht schlechter ist**
  (gleiche Prüfung wie auf dem Server). Auch „Neu anfangen“ legt das Ergebnis nur ab, wenn es
  besser ist. Der Server übernimmt eine neuere Version beim nächsten Durchgang von selbst.
- `python -m tools.push_champion` legt den lokalen Champion direkt in die Datenbank (wenn er nicht
  schlechter ist), `python -m tools.push_champion --info` zeigt den Stand dort.
- Ist die Datenbank leer, startet der Server mit dem Champion aus dem Repository als Version 1.
- Ausschalten: Server mit `--ohne-training` starten.

## Training (`train.bat`)

Jede Stufe ist ein **eigenes Modell** und wird **einzeln** trainiert – mit eigenem Lehrplan und
mit ihrer eigenen Reaktionszeit. Das Training läuft ohne Fenster, so schnell der PC kann.
`train.bat` fragt zuerst nach der Stufe, dann nach der Art:

| Stufe | Kämpfe (neu / weiter) | Lehrplan (Curriculum) |
|---|---|---|
| Anfänger | 500 / 300 | Zufall → Aggressiv |
| Profi | 2000 / 800 | Zufall → Aggressiv → Defensiv → Dauerfeuer → Ducker |
| Champion | 20000 / 5000 | Zufall → Aggressiv → **adaptiv** (alle Bots gemischt, schwere öfter) |

- **Neu anfangen** überschreibt nur das Modell der gewählten Stufe.
- **Weitertrainieren** baut auf dem vorhandenen Modell auf (beim Champion auch auf dem, was er live
  gegen dich gelernt hat): gemischt gegen alle Bots seines Lehrplans, beim Champion adaptiv.
- **Alle drei** trainiert Anfänger, Profi und Champion nacheinander (gut eine Stunde).

**Warum der Champion so trainiert wird:** Früher lernte er die Bots nacheinander und zum Schluss
gegen sich selbst (Self-Play). Dabei *verlernte* er die früheren Gegner wieder – am Ende war er
gegen Dauerfeuer, Reaktiv und Ducker schwächer als der Profi. Jetzt kämpft er fast die ganze Zeit
**gemischt gegen alle Bots**; gegen wen er zuletzt oft verloren hat, der kommt öfter dran
(„adaptiv“). Alle 1000 Kämpfe wird geprüft, wie stark er ist (Durchschnitt und schwächstes
Ergebnis gegen alle Bots), und am Ende wird der **beste Zwischenstand** behalten.

Die Bots: *Zufall* (macht irgendwas), *Aggressiv* (geht nach vorne), *Defensiv* (blockt, duckt,
kontert), *Dauerfeuer* (schlägt fast immer denselben Schlag), *Ducker* (duckt sich ständig, kontert
mit dem Uppercut), *Reaktiv* (weicht aus und kontert wie ein geübter Mensch, mit 0,2 s Reaktionszeit).

Die Konsole zeigt alle 100 Kämpfe Siegquote, durchschnittliche Belohnung und Größe der Q-Tabelle.
Danach liegen in `server/logs/`: `training_<stufe>.csv` (eine Zeile pro Kampf),
`lernkurve_<stufe>.png` und `training_summary.json` (Siegquoten jeder Stufe gegen alle Bots).

Direkt in der Konsole: `train.bat --stufe profi`, `train.bat --stufe champion --weiter --episoden 3000`.

## Sound

Alle Klänge entstehen beim Start per numpy aus Rechteck-, Dreieck- und Rauschwellen
(`client/audio.py`), es gibt keine Audiodateien: Treffer (leicht/schwer/Konter), Block, Ausweichen,
Schlag-Wusch, Ringglocke, K.O. mit jubelndem Publikum, Menü-Piepser und eine eigene kleine
Menü-Melodie in a-Moll. Lautstärken: `SOUND_VOLUME` und `MUSIC_VOLUME` in `shared/config.py`.
Ohne Soundkarte läuft das Spiel einfach stumm.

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
