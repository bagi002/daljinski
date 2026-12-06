#!/usr/bin/env bash
# Objavi novu verziju: provjeri verzije, napravi APK (i stavi ga u lokalnu mrežu), pošalje
# kod na GitHub, napravi izdanje sa RCLin.apk i očisti stara privremena izdanja.
#
#   scripts/release.sh "Opis izmjena (markdown)"
#
# Pravilo za stara izdanja: x.y.0 ostaje zauvijek. Zakrpe x.y.z (z > 0) su privremene:
# brišu se čim izađe novija x.(y+1).0 (ili x+1.0.0). Briše se samo izdanje na GitHub-u,
# git oznaka (tag) ostaje, pa se kod stare verzije uvijek može dobiti.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
NOTES="${1:?upotreba: scripts/release.sh \"opis izmjena\"}"

APP="$(sed -n 's/.*versionName = "\(.*\)".*/\1/p' android/app/build.gradle.kts)"
PC="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' pc/bt_remote/__init__.py)"
TOML="$(sed -n 's/^version = "\(.*\)"/\1/p' pc/pyproject.toml)"
if [ "$APP" != "$PC" ] || [ "$PC" != "$TOML" ]; then
    echo "verzije se ne slažu: aplikacija $APP, servis $PC, pyproject $TOML" >&2
    exit 1
fi
TAG="v$APP"
if gh release view "$TAG" >/dev/null 2>&1; then
    echo "izdanje $TAG već postoji: prvo podigni verziju" >&2
    exit 1
fi
# Prijave iz aplikacije bez gh-a idu ključem ugrađenim u APK (vidi android/app/build.gradle.kts).
if [ -z "${RCLIN_REPORT_TOKEN:-}" ] && [ ! -s "$HOME/.config/rclin/report-token" ]; then
    echo "upozorenje: nema ključa za prijave (~/.config/rclin/report-token): bez gh-a prijave idu preko formulara u pregledaču" >&2
fi
if [ -n "$(git status --porcelain)" ]; then
    echo "ima necommitovanih izmjena: prvo commit" >&2
    exit 1
fi

android/deploy.sh
APK="$(mktemp -d)/RCLin.apk"
cp "android/dist/RCLin-$APP.apk" "$APK"

git push -q origin HEAD:main
gh release create "$TAG" "$APK" --target main --title "RCLin $APP" --notes "$NOTES

Imaš verziju stariju od 0.10.0? [Uputstvo / guide](https://github.com/bagi002/daljinski/blob/main/docs/UPDATE-OLD.md)"
echo "objavljeno: https://github.com/bagi002/daljinski/releases/tag/$TAG"

# Čišćenje privremenih izdanja (zakrpa iz starijih x.y linija).
gh release list --limit 1000 --json tagName -q '.[].tagName' | python3 -c '
import re, subprocess, sys
tags = [t.strip() for t in sys.stdin if t.strip()]
ver = {t: tuple(map(int, m.groups())) for t in tags if (m := re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", t))}
for t, (a, b, c) in sorted(ver.items(), key=lambda kv: kv[1]):
    newer_line = any((x, y) > (a, b) and z == 0 for x, y, z in ver.values())
    if c > 0 and newer_line:
        print("brišem privremeno izdanje", t)
        subprocess.run(["gh", "release", "delete", t, "-y"], check=True)
'
