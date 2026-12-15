#!/usr/bin/env bash
# =============================================================================
#  Das eigene WLAN des Raspberry Pi umstellen (ohne alles neu einzurichten)
# =============================================================================
#      bash pi/wlan.sh offen              WLAN OHNE Passwort (Standard, klappt mit jedem Laptop)
#      bash pi/wlan.sh passwort GEHEIM12  WLAN mit Passwort (mindestens 8 Zeichen)
#      bash pi/wlan.sh aus                eigenes WLAN aus (Pi geht wieder ins normale WLAN)
#      bash pi/wlan.sh an                 eigenes WLAN wieder an
#      bash pi/wlan.sh status             zeigt, was gerade läuft
#
#  Anderer Name:  WLAN_NAME=Boxhalle bash pi/wlan.sh offen
#
#  ACHTUNG: Ist man gerade per WLAN mit dem Pi verbunden (SSH), bricht die Verbindung beim
#  Umstellen ab. Danach neu verbinden: mit dem Pi-WLAN, dann  ssh BENUTZER@10.42.0.1
# =============================================================================
set -euo pipefail

WLAN_NAME="${WLAN_NAME:-KI-im-Ring}"
PI_IP=10.42.0.1

fehler() { echo "FEHLER: $*" >&2; exit 1; }
command -v nmcli >/dev/null 2>&1 || fehler "nmcli fehlt (Raspberry Pi OS Bookworm oder neuer nötig)."

anlegen() {   # $1 = Passwort oder leer (= offenes WLAN)
    local passwort="${1:-}"
    local sicherheit=()
    if [ -n "$passwort" ]; then
        [ "${#passwort}" -ge 8 ] || fehler "Das Passwort braucht mindestens 8 Zeichen."
        [ "${#passwort}" -le 63 ] || fehler "Das Passwort darf höchstens 63 Zeichen haben."
        # Nur WPA2 mit AES. "pmf disable": Der WLAN-Chip des Pi kann PMF als Hotspot nicht
        # zuverlässig - sonst sehen Windows-Laptops das WLAN, können sich aber nicht verbinden.
        sicherheit=(wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$passwort" wifi-sec.proto rsn
                    wifi-sec.pairwise ccmp wifi-sec.group ccmp wifi-sec.pmf disable)
    fi
    sudo rfkill unblock wifi 2>/dev/null || true
    sudo nmcli connection delete "$WLAN_NAME" >/dev/null 2>&1 || true
    sudo nmcli connection add type wifi ifname wlan0 con-name "$WLAN_NAME" ssid "$WLAN_NAME" \
        autoconnect yes connection.autoconnect-priority 100 \
        802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.channel 6 \
        ipv4.method shared ipv4.addresses "$PI_IP/24" ipv6.method disabled \
        "${sicherheit[@]}" >/dev/null
    if [ -n "$passwort" ]; then
        echo "WLAN \"$WLAN_NAME\" mit Passwort \"$passwort\" - wird jetzt eingeschaltet ..."
    else
        echo "WLAN \"$WLAN_NAME\" OHNE Passwort - wird jetzt eingeschaltet ..."
    fi
    echo "(Wer per WLAN-SSH verbunden ist, fliegt jetzt raus: mit \"$WLAN_NAME\" verbinden, dann ssh $(id -un)@$PI_IP)"
    sudo nmcli connection up "$WLAN_NAME" >/dev/null
    echo "Fertig. Im Spiel: EINSTELLUNGEN -> SERVER -> PI-WLAN ($PI_IP:8766)"
}

case "${1:-status}" in
    offen)
        anlegen "" ;;
    passwort)
        [ -n "${2:-}" ] || fehler "Passwort fehlt:  bash pi/wlan.sh passwort GEHEIM12"
        anlegen "$2" ;;
    aus)
        sudo nmcli connection modify "$WLAN_NAME" connection.autoconnect no
        sudo nmcli connection down "$WLAN_NAME" || true
        echo "Eigenes WLAN aus (bleibt auch nach Neustart aus). Wieder an:  bash pi/wlan.sh an" ;;
    an)
        sudo nmcli connection modify "$WLAN_NAME" connection.autoconnect yes
        sudo nmcli connection up "$WLAN_NAME" >/dev/null
        echo "Eigenes WLAN \"$WLAN_NAME\" ist an." ;;
    status)
        nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT connection show
        echo
        if nmcli -t -f 802-11-wireless-security.key-mgmt connection show "$WLAN_NAME" 2>/dev/null | grep -q wpa-psk; then
            echo "\"$WLAN_NAME\": mit Passwort"
        elif nmcli connection show "$WLAN_NAME" >/dev/null 2>&1; then
            echo "\"$WLAN_NAME\": offen (ohne Passwort)"
        else
            echo "\"$WLAN_NAME\" ist nicht eingerichtet:  bash pi/wlan.sh offen"
        fi ;;
    *)
        fehler "Unbekannt: $1  (offen | passwort GEHEIM12 | aus | an | status)" ;;
esac
