# RCLin: Android aplikacija

Kotlin + Jetpack Compose, samo Android (minSdk 26). Spaja se na PC servis (`../pc`)
preko Bluetooth RFCOMM-a, po UUID-u servisa. Protokol: [../docs/PLAN.md](../docs/PLAN.md), 3.1.

## Build

```bash
export JAVA_HOME=/snap/android-studio/current/jbr   # JDK iz Android Studio-a
./gradlew assembleDebug          # app/build/outputs/apk/debug/app-debug.apk
./gradlew testDebugUnitTest      # unit testovi
```

Objavljivanje za telefon: `./deploy.sh` napravi APK i servira ga u lokalnoj mreži na
`http://<IP računara>:8070/` (korisnički servis `daljinski-apk`, služi samo folder `dist/`).
Prije nove verzije povećaj `versionCode`/`versionName` u `app/build.gradle.kts`.

## Struktura

| Paket | Šta radi |
|-------|----------|
| `protocol/` | Poruke (`Protocol`), `RemoteClient` (zahtjev/odgovor po id-u, događaji, timeout), `Transport` interfejs |
| `bluetooth/` | `RfcommTransport`: RFCOMM socket, čitanje i pisanje linija |
| `connection/` | `ConnectionManager` (spajanje, `system.hello`, ponovno spajanje 1/2/5/10 s), `Remote` (ono što ekrani koriste), Android Bluetooth i pamćenje izabranog računara |
| `features/` | `RemoteFeature` interfejs, `FeatureRegistry`, po jedan paket po funkcionalnosti |
| `ui/` | Početni ekran, izbor računara, tema, zajedničke komponente (`RemoteButton`, `ConfirmDialog`, `FeatureScaffold`) |

## Nova funkcionalnost

1. Novi paket `features/<ime>/` sa objektom koji implementira `RemoteFeature`
   (`id`, `title`, `icon`, `requiredModule`, `Screen(remote, onBack)`).
2. Dodaj ga u `FeatureRegistry.all`.

Pločica se na početnom ekranu pojavi samo ako PC u `system.hello` prijavi `requiredModule`.
U ekranu se akcije zovu sa `remote.call("modul.akcija", jsonArgs("arg" to vrijednost))`,
najlakše kroz `RemoteButton`, koji sam prikaže grešku u snackbar-u. Događaji sa PC-a stižu u `remote.events`.

## Objava nove verzije na GitHub

```bash
./gradlew assembleDebug
cp app/build/outputs/apk/debug/app-debug.apk /tmp/RCLin.apk
cp /tmp/RCLin.apk /tmp/Daljinski.apk
gh release create v<verzija> /tmp/RCLin.apk /tmp/Daljinski.apk --title "RCLin <verzija>" --notes "..."
```

Fajl se mora zvati `RCLin.apk`, jer README vodi na
`releases/latest/download/RCLin.apk`. Isti APK ide i kao `Daljinski.apk`: verzije do 0.9.x
traže to ime kad se ažuriraju iz aplikacije. APK je potpisan debug ključem računara na kojem je napravljen:
nova verzija se instalira preko stare samo ako je potpisana istim ključem.
