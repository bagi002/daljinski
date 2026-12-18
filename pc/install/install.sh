#!/usr/bin/env bash
# Instalira ili ažurira bt-remote kao korisnički systemd servis.
# Može se pokretati više puta: postojeći config se ne dira.
set -euo pipefail
shopt -u patsub_replacement 2>/dev/null || true  # bash 5.2: "&" u ${x//a/b} bez posebnog značenja

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/bt-remote"
VENV="$DATA_DIR/venv"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/bt-remote"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="bt-remote.service"

say() { printf '\033[1m==> %s\033[0m\n' "$*"; }
die() { printf '\033[31mGREŠKA: %s\033[0m\n' "$*" >&2; exit 1; }

if [ "$(id -u)" -eq 0 ]; then
    die "pokreni bez sudo: servis radi kao tvoj korisnik"
fi

say "Provjeravam potrebne programe"
for cmd in python3 wpctl bluetoothctl systemctl busctl; do
    command -v "$cmd" >/dev/null || die "nedostaje '$cmd'"
done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' \
    || die "potreban je Python 3.12 ili noviji"
python3 -c 'import venv, ensurepip' 2>/dev/null \
    || die "nedostaje python3-venv (sudo apt install python3-venv)"
if ! command -v google-chrome >/dev/null && ! command -v google-chrome-stable >/dev/null \
    && ! command -v chromium >/dev/null && ! command -v chromium-browser >/dev/null; then
    printf '\033[33mUPOZORENJE: Google Chrome nije instaliran; YouTube i Browser neće raditi.\n'
    printf '            Preuzmi ga sa https://www.google.com/chrome i pokreni skriptu ponovo.\033[0m\n'
fi

say "Python okruženje: $VENV"
mkdir -p "$DATA_DIR"
# Nadogradnja sistema (npr. Ubuntu sa Python 3.13 na 3.14) ostavi venv bez paketa: njegov site-packages
# je za staru verziju. Tada ga pravimo iznova.
if [ -x "$VENV/bin/python" ] && ! "$VENV/bin/python" -c \
        'import os, sys, sysconfig; sys.exit(not os.path.isdir(sysconfig.get_path("purelib")))' 2>/dev/null; then
    say "Python je nadograđen, pravim okruženje iznova"
    rm -rf "$VENV"
fi
if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet --upgrade "$SRC_DIR"
# yt-dlp mora biti svjež: YouTube često mijenja stranicu i stare verzije prestanu raditi.
"$VENV/bin/pip" install --quiet --upgrade yt-dlp

say "Konfiguracija: $CONFIG_DIR/config.toml"
mkdir -p "$CONFIG_DIR"
if [ -f "$CONFIG_DIR/config.toml" ]; then
    echo "    postoji, ne mijenjam je"
    # Ranije je prazna lista allowed_devices puštala svaki upareni uređaj. Sada to radi
    # samo izričito allow_all_paired = true; postojećim instalacijama zadržavamo staro ponašanje.
    if grep -qE '^[[:space:]]*allowed_devices[[:space:]]*=[[:space:]]*\[[[:space:]]*\]' "$CONFIG_DIR/config.toml" \
        && ! grep -qE '^[[:space:]]*allow_all_paired' "$CONFIG_DIR/config.toml"; then
        sed -i -E '0,/^[[:space:]]*allowed_devices[[:space:]]*=[[:space:]]*\[[[:space:]]*\]/s//&\nallow_all_paired = true  # dodao install.sh: zadržava staro ponašanje (smije svaki upareni uređaj)/' \
            "$CONFIG_DIR/config.toml"
        echo "    dodano allow_all_paired = true (prazna lista je ranije puštala svaki upareni uređaj)"
    fi
else
    cp "$SRC_DIR/config.example.toml" "$CONFIG_DIR/config.toml"
    echo "    napravljena iz config.example.toml"
fi

# Računar ne smije glumiti Bluetooth zvučnik za telefon (inače zvuk telefona ode na računar
# čim se telefon spoji radi daljinskog). Zvučnici/slušalice spojeni NA računar i dalje rade.
WP_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/wireplumber/wireplumber.conf.d"
WP_CONF="51-daljinski-bez-zvuka-sa-telefona.conf"
if command -v wireplumber >/dev/null; then
    if ! cmp -s "$SRC_DIR/install/$WP_CONF" "$WP_DIR/$WP_CONF" 2>/dev/null; then
        say "Zvuk sa telefona ostaje na telefonu: $WP_DIR/$WP_CONF"
        mkdir -p "$WP_DIR"
        cp "$SRC_DIR/install/$WP_CONF" "$WP_DIR/$WP_CONF"
        systemctl --user restart wireplumber 2>/dev/null || true
    fi
fi

say "Systemd servis: $UNIT_DIR/$UNIT"
mkdir -p "$UNIT_DIR"
# ExecStart iz iste putanje kao venv, citirano po systemd pravilima (razmaci, ", \ i %).
EXEC="$VENV/bin/bt-remote"
EXEC="${EXEC//\\/\\\\}"
EXEC="${EXEC//\"/\\\"}"
EXEC="${EXEC//%/%%}"
UNIT_TEXT="$(cat "$SRC_DIR/install/$UNIT")"
printf '%s\n' "${UNIT_TEXT//@EXEC@/\"$EXEC\"}" > "$UNIT_DIR/$UNIT"
# Privremeni razvojni servis (systemd-run) ne smije raditi uporedo sa pravim.
systemctl --user stop bt-remote-dev.service 2>/dev/null || true
systemctl --user daemon-reload
systemctl --user enable "$UNIT" >/dev/null
systemctl --user restart "$UNIT"

sleep 2
if systemctl --user is-active --quiet "$UNIT"; then
    say "Servis radi"
else
    journalctl --user -u "$UNIT" -n 20 --no-pager -o cat || true
    die "servis nije pokrenut, vidi log iznad"
fi
journalctl --user -u "$UNIT" -n 8 --no-pager -o cat | sed 's/^/    /'

# Prva instalacija: ponudi uparivanje telefona odmah.
if [ -t 0 ] && ! grep -qE '^allowed_devices *= *\[ *"' "$CONFIG_DIR/config.toml"; then
    echo
    read -r -p "Upariti telefon sada? [D/n] " answer
    case "${answer:-d}" in
        [nN]*)
            # Telefon je možda već uparen od ranije: ponudi da se izabere sa liste.
            mapfile -t PAIRED < <(bluetoothctl devices Paired 2>/dev/null | sed -n 's/^Device \([0-9A-F:]\{17\}\) \(.*\)$/\1 \2/p')
            if [ "${#PAIRED[@]}" -gt 0 ]; then
                echo "Već upareni uređaji:"
                for i in "${!PAIRED[@]}"; do echo "  $((i + 1)). ${PAIRED[$i]}"; done
                read -r -p "Broj telefona koji smije upravljati računarom (Enter = preskoči): " pick
                if [[ "$pick" =~ ^[0-9]+$ ]] && [ "$pick" -ge 1 ] && [ "$pick" -le "${#PAIRED[@]}" ]; then
                    addr="${PAIRED[$((pick - 1))]%% *}"
                    "$VENV/bin/python" -c 'import sys; from bt_remote.pair import add_to_config; add_to_config(sys.argv[1])' "$addr"
                    systemctl --user restart "$UNIT"
                    say "Dozvoljen telefon $addr"
                fi
            fi
            ;;
        *)
            echo "Na telefonu otvori Podešavanja -> Bluetooth -> upari novi uređaj i izaberi '$(hostname)'."
            echo "Potvrdi kod na telefonu (računar prihvata sam). Imaš 3 minute."
            if "$VENV/bin/bt-remote-pair" --add-to-config; then
                systemctl --user restart "$UNIT"
                say "Telefon je uparen"
            fi
            ;;
    esac
fi

cat <<EOF

Gotovo. Servis se sam pokreće kad se prijaviš na računar.

  Status:        systemctl --user status bt-remote
  Logovi:        journalctl --user -u bt-remote -f
  Uparivanje:    $VENV/bin/bt-remote-pair --add-to-config
                 (zatim na telefonu u Bluetooth podešavanjima izaberi '$(hostname)')
  Ažuriranje:    ponovo pokreni ovu skriptu
  Uklanjanje:    $SRC_DIR/install/uninstall.sh

Da servis radi odmah po paljenju računara (bez kucanja lozinke), uključi
automatsku prijavu: Settings -> System -> Users -> Automatic Login.
EOF
