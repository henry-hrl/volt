# Raspberry Pi als Mehrspieler-Server mit eigenem WLAN

Der Pi macht ein eigenes WLAN auf und ist gleichzeitig der Mehrspieler-Server. Alle Laptops
verbinden sich mit diesem WLAN – kein Internet nötig, keine Firewall-Freigaben, keine
Schul-/Firmennetz-Probleme.

```
 Laptop ─┐
 Laptop ─┼─ WLAN "KI-im-Ring" ── Raspberry Pi (10.42.0.1)
 Laptop ─┘                         Mehrspieler-Server :8766 + Webseite
```

## Was man braucht

- Raspberry Pi mit WLAN: Pi 3, 4, 5 oder Zero 2 W (Pi 4/5 empfohlen)
- microSD-Karte mit **Raspberry Pi OS (Bookworm oder neuer)**, Lite reicht
- Zum Einrichten einmal Internet für den Pi – am besten per **LAN-Kabel** (siehe unten)

## Einrichten (einmalig, ca. 10 Minuten)

1. **SD-Karte vorbereiten** mit dem *Raspberry Pi Imager*: Raspberry Pi OS wählen, in den
   Einstellungen Benutzername/Passwort festlegen und **SSH aktivieren**.
2. **Pi per LAN-Kabel** an den Router stecken und einschalten. Vom Laptop aus verbinden:
   `ssh benutzer@raspberrypi.local` (oder Tastatur + Bildschirm direkt am Pi).
3. **Projekt holen:**
   ```bash
   sudo apt-get install -y git
   git clone https://github.com/henry-hrl/volt.git ki-im-ring
   cd ki-im-ring
   ```
   (Ist das Repository privat, fragt git nach Zugangsdaten – oder den Projektordner per
   USB-Stick kopieren.)
4. **Einrichten:**
   ```bash
   bash pi/einrichten.sh
   ```
   Das Skript fragt nach einem WLAN-Passwort (mindestens 8 Zeichen) und erledigt den Rest:
   Python-Pakete, Server als Dienst (startet bei jedem Einschalten von selbst) und das eigene
   WLAN. Optional vorher einstellen, z. B.:
   `WLAN_NAME=Boxhalle TRAINING=aus bash pi/einrichten.sh`

> Wird über **WLAN-SSH** eingerichtet, bricht die Verbindung am Ende ab (das WLAN wird zum
> Hotspot). Der Pi richtet trotzdem alles fertig ein – deshalb lieber per LAN-Kabel.

## Spielen

1. Pi einschalten, ca. 1 Minute warten.
2. Laptops mit dem WLAN **KI-im-Ring** verbinden. Windows meldet „Kein Internet“ – das ist
   richtig so, einfach verbunden bleiben.
3. Im Spiel: **EINSTELLUNGEN → SERVER → Knopf „PI-WLAN“** (oder **F2**). Das trägt
   `10.42.0.1:8766` ein und prüft die Verbindung.
4. **MEHRSPIELER** wie gewohnt. Live-Statistik im Browser: <http://10.42.0.1:8766/>

**Konten:** Jeder Server hat seine eigenen Konten. Auf dem Pi holt man sich beim ersten Mal
einen Namen (der bisherige wird vorgeschlagen). Kronen, Krone und Spind vom Internet-Server
(fps.ms) bleiben im Spiel gespeichert und sind wieder da, sobald man zurück auf fps.ms stellt.

## Nützliche Befehle (auf dem Pi)

| Was | Befehl |
| --- | --- |
| Läuft alles? | `bash pi/status.sh` |
| Server neu starten | `sudo systemctl restart ki-im-ring` |
| Meldungen live ansehen | `journalctl -u ki-im-ring -f` |
| Eigenes WLAN aus / an | `sudo nmcli connection down KI-im-Ring` / `... up KI-im-Ring` |
| Neue Version holen | LAN-Kabel rein, `git pull`, `sudo systemctl restart ki-im-ring` |
| Server-Autostart aus | `sudo systemctl disable --now ki-im-ring` |

## Gut zu wissen

- **Daten:** Konten, Kronen und der Champion liegen auf dem Pi in `live_daten/` (die
  Online-Datenbank wird nicht benutzt – der Pi hat ja kein Internet). Mit
  `DATENBANK=online bash pi/einrichten.sh` würde er stattdessen `champion_db.txt` benutzen
  (nur sinnvoll, wenn der Pi per LAN-Kabel Internet hat).
- **Champion-Training** läuft auch auf dem Pi (pausiert während Kämpfen). Ist der Pi zu
  langsam (z. B. Zero 2 W): `TRAINING=aus bash pi/einrichten.sh`.
- **Reichweite:** Das Pi-WLAN reicht für einen Raum. Für viele Laptops gleichzeitig (mehr als
  ca. 10) ist ein Pi 4/5 besser.
- Der Pi hat keine Uhr-Batterie: Ohne Internet können Uhrzeiten im Verlauf der Webseite
  falsch sein. Auf das Spiel hat das keinen Einfluss.
