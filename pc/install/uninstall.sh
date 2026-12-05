#!/usr/bin/env bash
# Uklanja bt-remote servis i njegovo Python okruženje.
# Config (~/.config/bt-remote) se zadržava, osim uz --purge.
set -euo pipefail

DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/bt-remote"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/bt-remote"
UNIT_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/bt-remote.service"

systemctl --user disable --now bt-remote.service 2>/dev/null || true
rm -f "$UNIT_FILE"
systemctl --user daemon-reload
rm -rf "$DATA_DIR/venv"
WP_CONF="${XDG_CONFIG_HOME:-$HOME/.config}/wireplumber/wireplumber.conf.d/51-daljinski-bez-zvuka-sa-telefona.conf"
if [ -f "$WP_CONF" ]; then
    rm -f "$WP_CONF"
    systemctl --user restart wireplumber 2>/dev/null || true
fi
echo "Servis i Python okruženje uklonjeni."

if [ "${1:-}" = "--purge" ]; then
    rm -rf "$CONFIG_DIR" "$DATA_DIR"
    echo "Uklonjena i konfiguracija ($CONFIG_DIR)."
else
    echo "Konfiguracija ostaje u $CONFIG_DIR (obriši je sa: $0 --purge)."
fi
echo "Upareni telefon ostaje uparen; ukloni ga u Bluetooth podešavanjima ako želiš."
