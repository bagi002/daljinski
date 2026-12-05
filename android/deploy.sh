#!/usr/bin/env bash
# Napravi debug APK i objavi ga u lokalnoj mreži, da se preuzme sa telefona:
#   http://<IP računara>:8070/
# Server radi kao korisnički systemd servis "daljinski-apk" i služi samo folder dist/.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST="$DIR/dist"
PORT="${PORT:-8070}"
UNIT="daljinski-apk"
export JAVA_HOME="${JAVA_HOME:-/snap/android-studio/current/jbr}"

cd "$DIR"
./gradlew --console=plain -q assembleDebug

VERSION="$(sed -n 's/.*versionName = "\(.*\)".*/\1/p' app/build.gradle.kts)"
mkdir -p "$DIST"
rm -f "$DIST"/*.apk
cp app/build/outputs/apk/debug/app-debug.apk "$DIST/Daljinski-$VERSION.apk"
BUILT="$(date '+%d.%m.%Y. %H:%M')"
cat > "$DIST/index.html" <<EOF
<!DOCTYPE html>
<html lang="sr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Daljinski $VERSION</title>
<style>
 body{font-family:system-ui,sans-serif;background:#111318;color:#e3e2e6;margin:0;padding:32px 20px;text-align:center}
 a.btn{display:block;margin:32px auto;max-width:420px;padding:22px;border-radius:18px;background:#9db7ff;
       color:#0b1b4d;font-size:22px;font-weight:600;text-decoration:none}
 p{color:#a8acb8;line-height:1.5}
</style></head><body>
<h1>Daljinski</h1>
<p>Verzija <b>$VERSION</b>, napravljena $BUILT</p>
<a class="btn" href="Daljinski-$VERSION.apk">Preuzmi aplikaciju</a>
<p>Kad se preuzme, otvori fajl i izaberi <b>Instaliraj</b> (ili <b>Ažuriraj</b>).</p>
</body></html>
EOF

if ! systemctl --user is-active --quiet "$UNIT"; then
    systemctl --user reset-failed "$UNIT" 2>/dev/null || true
    systemd-run --user --quiet --unit="$UNIT" \
        python3 -m http.server "$PORT" --bind 0.0.0.0 --directory "$DIST"
    sleep 1
fi

IP="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')"
echo "Daljinski $VERSION objavljen: http://${IP:-<IP računara>}:$PORT/"
