#!/usr/bin/env bash
# =============================================================================
#  KI im Ring - Raspberry Pi als Mehrspieler-Server mit EIGENEM WLAN einrichten
# =============================================================================
#
#  Danach gilt:
#    * Der Pi macht ein eigenes WLAN auf (Standard-Name "KI-im-Ring", OHNE Passwort).
#    * Der Mehrspieler-Server startet bei jedem Einschalten von selbst.
#    * Die Laptops verbinden sich mit diesem WLAN und tragen im Spiel als Server
#      10.42.0.1:8766 ein (EINSTELLUNGEN -> SERVER -> Knopf "PI-WLAN" oder F2).
#    * Kein Internet nötig, keine Firewall-Freigabe auf den Laptops nötig.
#
#  Starten (im Projektordner auf dem Pi, OHNE sudo):
#      bash pi/einrichten.sh
#
#  Einstellbar über Umgebungsvariablen (alle optional):
#      WLAN_NAME=KI-im-Ring  WLAN_PASSWORT=...(leer = offenes WLAN)  LAND=DE  TRAINING=an|aus  DATENBANK=aus|online
#      Beispiel:  WLAN_NAME=Boxhalle TRAINING=aus bash pi/einrichten.sh
#
#  Voraussetzung: Raspberry Pi OS "Bookworm" oder neuer (benutzt NetworkManager / nmcli),
#  ein Pi mit WLAN (Pi 3, 4, 5, Zero 2 W). Das Skript darf mehrmals laufen.
#
#  ACHTUNG: Am Ende wird das WLAN des Pi zum Hotspot. Ist der Pi gerade per WLAN (z. B. SSH)
#  mit dem Heimnetz verbunden, bricht diese Verbindung ab. Am besten per LAN-Kabel oder
#  direkt mit Tastatur und Bildschirm einrichten.
# =============================================================================
set -euo pipefail

ORDNER="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WLAN_NAME="${WLAN_NAME:-KI-im-Ring}"
WLAN_PASSWORT="${WLAN_PASSWORT:-}"
LAND="${LAND:-DE}"
TRAINING="${TRAINING:-an}"
DATENBANK="${DATENBANK:-aus}"
PORT=8766
PI_IP=10.42.0.1
DIENST=ki-im-ring
VENV="$ORDNER/.venv-pi"

schritt() { echo; echo "==> $*"; }
fehler() { echo; echo "FEHLER: $*" >&2; exit 1; }

# ----------------------------------------------------------------- Prüfungen
[ "$(id -u)" -ne 0 ] || fehler "Bitte OHNE sudo starten:  bash pi/einrichten.sh  (sudo wird bei Bedarf gefragt)"
[ -f "$ORDNER/server/multiplayer_server.py" ] || fehler "Das Skript muss im Ordner pi/ des Projekts liegen."
command -v nmcli >/dev/null 2>&1 || fehler "nmcli fehlt. Bitte Raspberry Pi OS Bookworm (oder neuer) verwenden."
BENUTZER="$(id -un)"

if [ -n "$WLAN_PASSWORT" ]; then                 # Standard: offenes WLAN ohne Passwort
    [ "${#WLAN_PASSWORT}" -ge 8 ] || fehler "Das WLAN-Passwort braucht mindestens 8 Zeichen."
    [ "${#WLAN_PASSWORT}" -le 63 ] || fehler "Das WLAN-Passwort darf höchstens 63 Zeichen haben."
fi

if [ -n "${SSH_CONNECTION:-}" ] && ip route get 1.1.1.1 2>/dev/null | grep -q "dev wlan0"; then
    echo
    echo "Du bist per SSH über WLAN verbunden. Am Ende wird das WLAN zum Hotspot -"
    echo "die SSH-Verbindung bricht dann ab (der Pi richtet trotzdem alles fertig ein)."
    read -r -p "Trotzdem weitermachen? [j/N] " antwort
    [[ "$antwort" =~ ^[jJyY] ]] || exit 0
fi

# ----------------------------------------------------------------- 1. Python
schritt "1/4  Python-Pakete installieren (dauert beim ersten Mal ein paar Minuten)"
sudo apt-get update -qq || echo "   (apt-get update ging nicht - ohne Internet? Es geht trotzdem weiter.)"
sudo apt-get install -y -qq python3-venv python3-pip
[ -d "$VENV" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -r "$ORDNER/pi/requirements-pi.txt"
(cd "$ORDNER" && "$VENV/bin/python" -c "import server.multiplayer_server") \
    || fehler "Der Server lässt sich nicht laden (siehe Meldung oben)."
echo "   ok"

# ----------------------------------------------------------------- 2. Dienst
schritt "2/4  Server als Dienst einrichten (startet bei jedem Einschalten von selbst)"
EXTRA=""
[ "$TRAINING" = "aus" ] && EXTRA="--ohne-training"
DB_WERT="aus"                                  # ohne Internet: alles in Dateien auf dem Pi
[ "$DATENBANK" = "online" ] && DB_WERT=""      # online: champion_db.txt im Projektordner benutzen
sudo tee "/etc/systemd/system/$DIENST.service" >/dev/null <<DIENST_ENDE
[Unit]
Description=KI im Ring - Mehrspieler-Server
After=network-online.target
Wants=network-online.target

[Service]
User=$BENUTZER
WorkingDirectory=$ORDNER
Environment=PYTHONUNBUFFERED=1
Environment=KI_DATEN=$ORDNER/live_daten
Environment=CHAMPION_DB=$DB_WERT
ExecStart=$VENV/bin/python -m server.multiplayer_server --port $PORT $EXTRA
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
DIENST_ENDE
sudo systemctl daemon-reload
sudo systemctl enable --quiet "$DIENST"
sudo systemctl restart "$DIENST"
echo "   ok (Training: $TRAINING, Datenbank: $DATENBANK)"

# ----------------------------------------------------------------- 3. WLAN-Land
schritt "3/4  WLAN-Land setzen ($LAND)"
if command -v raspi-config >/dev/null 2>&1; then
    sudo raspi-config nonint do_wifi_country "$LAND" || true
fi
sudo rfkill unblock wifi 2>/dev/null || true
echo "   ok"

# ----------------------------------------------------------------- 4. Hotspot
schritt "4/4  Eigenes WLAN \"$WLAN_NAME\" aufmachen"
if [ -n "$WLAN_PASSWORT" ]; then
    WLAN_NAME="$WLAN_NAME" bash "$ORDNER/pi/wlan.sh" passwort "$WLAN_PASSWORT"
    WLAN_INFO="(Passwort: $WLAN_PASSWORT)"
else
    WLAN_NAME="$WLAN_NAME" bash "$ORDNER/pi/wlan.sh" offen
    WLAN_INFO="(ohne Passwort)"
fi

cat <<FERTIG

=====================================================================
  Fertig! Der Pi ist jetzt der Mehrspieler-Server.

  1. Laptops mit dem WLAN verbinden:   $WLAN_NAME   $WLAN_INFO
     Windows meldet "Kein Internet" - das ist richtig so, einfach verbunden bleiben.
  2. Im Spiel: EINSTELLUNGEN -> SERVER -> Knopf "PI-WLAN" (oder F2)
     = $PI_IP:$PORT
  3. Live-Statistik im Browser:        http://$PI_IP:$PORT/

  Nützlich:   bash pi/status.sh                    (läuft alles?)
              sudo systemctl restart $DIENST        (Server neu starten)
              bash pi/wlan.sh aus | an | offen      (eigenes WLAN umstellen)
=====================================================================
FERTIG
