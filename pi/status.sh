#!/usr/bin/env bash
# Zeigt, ob auf dem Raspberry Pi alles läuft: Server-Dienst, eigenes WLAN, verbundene Laptops.
#     bash pi/status.sh
DIENST=ki-im-ring
PORT=8766

echo "== Server-Dienst"
if systemctl is-active --quiet "$DIENST"; then
    echo "   läuft"
else
    echo "   läuft NICHT  ->  sudo systemctl restart $DIENST"
fi

echo "== Eigenes WLAN"
nmcli -t -f NAME,TYPE,DEVICE connection show --active | grep ":802-11-wireless:" \
    | sed 's/:802-11-wireless:/  auf /; s/^/   /' || echo "   kein WLAN aktiv"
echo "   Adresse des Pi: $(ip -4 -o addr show wlan0 2>/dev/null | awk '{print $4}' | cut -d/ -f1)"

echo "== Verbundene Geräte im WLAN"
ip neigh show dev wlan0 2>/dev/null | awk '$NF != "FAILED" {print "   " $1}' || true

echo "== Antwortet der Server?"
if command -v curl >/dev/null 2>&1 && curl -fsS -m 3 "http://127.0.0.1:$PORT/" >/dev/null; then
    echo "   ja (Webseite: http://10.42.0.1:$PORT/)"
else
    echo "   nein (siehe Meldungen unten)"
fi

echo "== Letzte Meldungen des Servers"
journalctl -u "$DIENST" -n 15 --no-pager 2>/dev/null | sed 's/^/   /'
