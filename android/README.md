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
3. Alat za programere (npr. terminal): `override val section = FeatureSection.DEVELOPER`, pa pločica ne ide na
   početni ekran nego u mrežu koju otvara pločica „Developer“ (ruta `developer`).

Pločica se na početnom ekranu pojavi samo ako PC u `system.hello` prijavi `requiredModule`.
U ekranu se akcije zovu sa `remote.call("modul.akcija", jsonArgs("arg" to vrijednost))`,
najlakše kroz `RemoteButton`, koji sam prikaže grešku u snackbar-u. Događaji sa PC-a stižu u `remote.events`.

## Objava nove verzije na GitHub

Podigni verziju na tri mjesta (`android/app/build.gradle.kts`: `versionCode` i `versionName`,
`pc/bt_remote/__init__.py`, `pc/pyproject.toml`; uvijek iste), commit, pa:

```bash
scripts/release.sh "Šta je novo (markdown)"
```

Skripta provjeri da se verzije slažu, napravi APK (i stavi ga na lokalnu mrežu, `deploy.sh`), pošalje kod
na GitHub, napravi izdanje `v<verzija>` sa `RCLin.apk` i počisti stara privremena izdanja:

- `x.y.0` ostaje zauvijek (npr. v0.10.0, na nju vodi uputstvo za stare verzije);
- zakrpe `x.y.z` (z > 0) su privremene: brišu se čim izađe novija linija `x.(y+1).0`
  (npr. v0.10.2 nestaje kad izađe v0.11.0). Briše se samo izdanje; git oznaka ostaje.

Fajl se mora zvati `RCLin.apk`, jer README vodi na
`releases/latest/download/RCLin.apk`. APK je potpisan debug ključem računara na kojem je napravljen:
nova verzija se instalira preko stare samo ako je potpisana istim ključem.
