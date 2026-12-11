# Daljinski Bluetooth: plan, arhitektura i taskovi

Verzija dokumenta: 1 (2026-12-05)

## 1. Cilj

Softver kojim se Ubuntu računar kontroliše sa Android telefona preko Bluetooth-a.
Sistem ima dva dijela:

1. **PC servis**: radi u pozadini na računaru, pokreće se sam i izvršava komande koje stignu sa telefona.
2. **Android aplikacija**: daljinski upravljač, jednostavan za korištenje.

Kod se piše **modularno**: nova funkcionalnost je jedan novi modul na računaru i jedan novi ekran u aplikaciji, bez izmjena jezgra.

### Funkcionalnosti prve verzije (use case-ovi)

| # | Use case | Opis |
|---|----------|------|
| UC1 | Gašenje / restart | Korisnik bira "Ugasi" ili "Restart", potvrdi u dijalogu i računar izvrši akciju. |
| UC2 | Zvuk | Pojačaj, smanji, isključi/uključi zvuk. Aplikacija prikazuje trenutni nivo. Fizička dugmad za jačinu na telefonu, dok je aplikacija otvorena, mijenjaju zvuk računara. |
| UC3 | Chrome + pretraga | Otvara se Chrome. Korisnik na telefonu ukuca tekst i on se pretražuje u Chrome-u na računaru. |
| UC4 | YouTube | Dugme "YouTube" otvara YouTube preko cijelog ekrana. Na telefonu se pretražuje, bira video, a video se pušta preko cijelog ekrana. Kontrole su pauza/nastavak, premotavanje naprijed i nazad, i klizač pozicije. |

### Okruženje (provjereno na računaru)

- Ubuntu 25.10, GNOME na **Wayland**-u
- Python 3.13, BlueZ 5.83, PipeWire (`wpctl`), Google Chrome
- Telefon: Android

---

## 2. Ključne tehničke odluke

| Odluka | Izbor | Zašto |
|--------|-------|-------|
| Bluetooth veza | **Klasični Bluetooth RFCOMM** (serijski kanal) | Android ga direktno podržava. Veza je pouzdan tok bajtova, jednostavnija od BLE-a. |
| Registracija servisa na PC-u | BlueZ **D-Bus Profile API** (`ProfileManager1.RegisterProfile`) | Radi bez root-a i bez zastarjelog `sdptool`-a. BlueZ objavljuje SDP zapis sa našim UUID-om, a telefon nas nalazi po UUID-u. |
| Jezik PC servisa | **Python 3 + asyncio** | Brz razvoj i dobre biblioteke za D-Bus, WebSocket i YouTube. |
| Pokretanje servisa | **systemd korisnički servis** (`systemctl --user`) | Mora raditi u korisničkoj sesiji zbog zvuka (PipeWire) i Chrome-a (ekran). Kreće automatski nakon prijave. Za potpuno automatski start uključuje se GNOME auto-login. |
| Upravljanje Chrome-om | **Chrome DevTools Protocol (CDP)** | Na Wayland-u se tastatura ne može simulirati sa `xdotool`. CDP preko lokalnog WebSocket-a otvara stranice, kuca tekst, šalje tastere i čita stanje videa (pozicija, trajanje, pauza). Ovo je pouzdanije od simuliranja tastature. |
| Chrome profil | **Poseban profil** za daljinski (`~/.local/share/bt-remote/chrome-profile`) | Chrome ne dozvoljava CDP na glavnom profilu. U ovaj profil se jednom prijaviš na YouTube/Google. |
| YouTube pretraga | Lista se čita sa YouTube stranice otvorene na PC-u (`window.ytInitialData`), rezerva je **yt-dlp** (`ytsearch`) | Telefon vidi isti spisak i redoslijed kao ekran računara. Ne treba API ključ. Telefon dobije čistu listu (naslov, kanal, trajanje, id), a sličice učitava sam sa `i.ytimg.com`. |
| Zvuk | `wpctl` (PipeWire) | Standard na Ubuntu 25.10. |
| Gašenje / restart | `systemctl poweroff` / `reboot` (logind) | Aktivni lokalni korisnik to smije bez lozinke. |
| Android aplikacija | **Kotlin + Jetpack Compose** (native) | Samo Android, a za klasični RFCOMM su Flutter paketi slabo održavani. Native daje najdirektniji pristup. |
| Format poruka | **JSON, jedna poruka po liniji** (`\n` na kraju) | Lako za čitanje, debug i proširenje. |

---

## 3. Arhitektura

```
┌─────────────── Android telefon ───────────────┐        ┌──────────────────── Ubuntu PC ─────────────────────┐
│                                               │        │                                                    │
│  UI (Compose ekrani po funkcionalnosti)       │        │  bt-remote servis (systemd --user)                 │
│   Home │ Power │ Zvuk │ Browser │ YouTube     │        │                                                    │
│        │                                      │        │   Transport (BlueZ RFCOMM)  [+ TCP za razvoj]      │
│  FeatureRegistry (koji ekrani postoje)        │        │        │                                           │
│        │                                      │  BT    │   Dispatcher: "modul.akcija" -> funkcija           │
│  RemoteClient (zahtjev/odgovor, događaji) ────┼─RFCOMM─┤        │                                           │
│        │                                      │  JSON  │   Moduli: system │ power │ volume │ browser │ youtube│
│  RfcommTransport (socket, čitanje linija)     │ linije │        │                                │       │     │
│                                               │        │   Servisi: ChromeController (CDP) ◄─┴───────┘     │
└───────────────────────────────────────────────┘        │            wpctl, systemctl, yt-dlp               │
                                                         └────────────────────────────────────────────────────┘
```

### 3.1 Protokol (ugovor između telefona i PC-a)

Svaka poruka je jedan JSON objekat u UTF-8, završen znakom `\n`. Polje `v` je verzija protokola (sada `1`).

**Zahtjev** (telefon → PC):
```json
{"v":1,"type":"req","id":17,"action":"volume.up","args":{"step":5}}
```

**Odgovor** (PC → telefon), uvijek sa istim `id`:
```json
{"v":1,"type":"res","id":17,"ok":true,"data":{"level":45,"muted":false}}
{"v":1,"type":"res","id":17,"ok":false,"error":{"code":"bad_args","message":"step mora biti 1-100"}}
```

**Događaj** (PC → telefon, bez `id`, šalje se samoinicijativno):
```json
{"v":1,"type":"event","name":"youtube.state","data":{"title":"...","position_s":63.2,"duration_s":245.0,"paused":false}}
```

**Kodovi grešaka:** `bad_request` (poruka nije ispravan zahtjev: loš JSON, nedostaju polja, preduga poruka; `id` je `null` ako se ne može pročitati), `unknown_action`, `bad_args`, `not_ready` (npr. Chrome nije pokrenut), `failed` (akcija nije uspjela ili je istekla), `internal`.

**Wi‑Fi:** isti protokol ide i preko TLS-a na portu 8766 (`transport/wifi.py`). Telefon podatke za vezu dobije
akcijom `system.wifi` preko Bluetooth-a, provjerava otisak sertifikata (SHA-256), a prva poruka preko Wi‑Fi-ja mora
biti `system.hello` sa `token`; inače računar odgovori `unauthorized` i zatvori vezu (i ako se ne prijavi za 10 s).
Ključ je po telefonu (`<bluetooth adresa>.<HMAC tajne računara>`) i pri svakoj prijavi se provjerava da je telefon
i dalje u `allowed_devices` i uparen. Neprijavljena veza ne prima događaje i ne broji se kao klijent. Telefon prvo pokuša Wi‑Fi, pa
Bluetooth; sa Bluetooth-a svakih 15 s pokuša preći na Wi‑Fi, a na Wi‑Fi-ju svakih 5 s šalje `system.ping`.

**Rukovanje (handshake):** prva poruka telefona poslije spajanja je `system.hello`. PC odgovara listom modula i akcija koje podržava, a telefon prikazuje samo funkcionalnosti koje PC ima:
```json
{"v":1,"type":"req","id":1,"action":"system.hello","args":{"client":"android","app_version":"0.1.0"}}
{"v":1,"type":"res","id":1,"ok":true,"data":{"server_version":"0.1.0","hostname":"moj-pc","protocol":1,
  "modules":{"system":["hello","ping"],"power":["shutdown","restart"],"volume":["get","set","up","down","mute"],
             "browser":["open","search","type","key","back","close"],
             "youtube":["open","search","play","toggle_pause","seek","seek_to","fullscreen","state"]}}}
```

**Bluetooth UUID servisa:** `5f1b6c2e-8a3d-4f7b-9c1e-2d4a6b8e0f13`. Isti UUID koriste PC i aplikacija.

### 3.2 Lista akcija u v1

| Akcija | Argumenti | Vraća (`data`) |
|--------|-----------|----------------|
| `system.hello` | `client`, `app_version`, `token` (samo preko Wi‑Fi-ja) | vidi gore, plus `"transport":"bluetooth"\|"wifi"` |
| `system.ping` | – | `{"pong":true}` |
| `system.wifi` | – | `{"enabled","port","addresses":[...],"token","cert_sha256"}`; daje se samo preko Bluetooth-a (i lokalnog razvojnog TCP-a), preko Wi‑Fi-ja vraća `unauthorized` |
| `power.shutdown` | `delay_s` (0-86400, podrazumijevano 0) | `{"in_s","pending","remaining_s"}`. Sa 0 se izvrši 1-2 s poslije odgovora; sa `delay_s` je to tajmer (obavještenje na PC-u odmah i minut prije gašenja) |
| `power.restart` | `delay_s` | isto |
| `power.cancel` | – | `{"pending":null,"remaining_s":null}`; `not_ready` ako ništa nije zakazano |
| `power.status` | – | `{"pending":"shutdown"\|"restart"\|null,"remaining_s"}` |
| događaj `power.timer` | – | isto kao `power.status`, kad se tajmer postavi, otkaže ili ne uspije (tajmer živi u servisu i gubi se kad se servis restartuje) |
| `volume.get` | – | `{"level":0-150,"muted":bool,"max":100 ili 150}` (`max` je 150 kad je u GNOME-u uključeno pojačanje iznad 100%) |
| `volume.set` | `level` (0-`max`) | isto kao `get` |
| `volume.up` / `volume.down` | `step` (podrazumijevano 5) | isto kao `get` |
| `volume.mute` | `muted` (bool, bez njega se prebacuje) | isto kao `get` |
| `input.move` | `dx`, `dy` (pikseli, relativno) | `{}` |
| `input.click` | `button` (`left`/`right`/`middle`), `double` (bool) | `{}` |
| `input.button` | `button`, `pressed` (bool) | `{}`: drži/pušta dugme (prevlačenje) |
| `input.scroll` | `dy` (koraci, + = dolje), `dx` | `{}` |
| `input.key` | `key`: ime ili kombinacija (`enter`, `backspace`, `ctrl+c`, `alt+tab`, `super`, `f11`…), `repeat` (1-200) | `{}`: ide u prozor koji je u fokusu |
| `input.text` | `text` (do 2000 znakova) | `{"typed"}`: ASCII kao tipke, ostalo preko Ctrl+Shift+U |
| `terminal.open` | `cols`, `rows`, opc. `sid` (podrazumijevano `shell`; `[a-z0-9-]`), `cwd` + `agent` (`claude`/`codex`/`copilot`/`cursor`: agent u tmux sesiji u tom folderu) | `{"reattached"}`: otvara ljusku ili se vraća u postojeću, pa šalje cijeli ekran |
| `terminal.detach` | opc. `sid` | `{}`: telefon napustio ekran; bez događaja dok ponovo ne pozove `open` |
| `terminal.write` | `data` (do 8192 znakova; tipke kao u xterm-u, npr. `\r`, `\x03`, `\x1b[A`) | `{}` |
| `terminal.resize` | `cols` (20-300), `rows` (5-200) | `{}` |
| `terminal.refresh` | – | `{}`: ponovo šalje cijeli ekran |
| `terminal.close` | opc. `sid` | `{}`: gasi ljusku i sve procese njene sesije (za agenta i tmux sesiju) |
| `projects.recent` | – | `{"home","folders":[{"path","name","git"}]}`: otvarani sa telefona + VS Code „Open Recent“ |
| `projects.list` | opc. `path` (unutar home-a) | `{"path","parent","home","git","dirs":[{"name","git"}]}` |
| `projects.agents` | opc. `path` | `{"agents":[{"id","name","available","running","chat"}],"editors":[{"id","name","available"}]}` |
| `projects.open_editor` | `path`, opc. `editor` (`code`, `cursor`) | `{"path","editor"}`: editor na računaru (`projects.open_vscode` = isto sa `code`) |
| `projects.close_agent` | `agent`, `path` | `{"closed"}`: gasi tmux sesiju agenta |
| `github.open` | opc. `repo` | `{"url"}`: github.com (ili repozitorij) u Chrome-u na računaru |
| `github.search` / `github.mine` | `query` / – | `{"repos":[{"full_name","description","stars","language","private","url","updated"}]}`: pretraga / repozitoriji prijavljenog korisnika (`gh auth login`) |
| `github.clone` | `repo` (`vlasnik/repo`, https ili ssh adresa) | posao `{"id","repo","path","state","progress","percent"?,"error"?}`: kloniranje na radnu površinu u pozadini |
| `github.clones` / `github.cancel` | – / `id` | `{"clones","desktop"}` / prekini kloniranje |
| događaj `github.clone` | – | isti oblik kao posao; `state`: `running`/`done`/`error`/`cancelled` |
| `chat.open` | `agent` (`claude`/`codex`), `path` | `{"chat","seq","state","prompt","activity","footer","items","session"}`: chat nakačen na agenta u njegovoj tmux sesiji (isti kao u terminalu); razgovor iz zapisa agenta |
| `chat.send` | `agent`, `path`, `text` | `{"chat"}`: poruka ili /komanda se otkuca u terminal agenta (pokrene ga ako ne radi; poruka čeka dok agent ne bude spreman) |
| `chat.choose` | `agent`, `path`, `index` | `{}`: odgovor na pitanje agenta sa ekrana (strelice do opcije + Enter) |
| `chat.key` | `agent`, `path`, `key` (`interrupt`/`escape`/`mode`) | `{}`: Esc ili Shift+Tab (režim rada) |
| `chat.commands` | `agent`, `path` | `{"commands":[{"name","description","hint"}]}`: /komande za prijedloge |
| `chat.interrupt` / `chat.stop` / `chat.new` / `chat.leave` | `agent`, `path` | Esc / ugasi agenta (tmux sesiju) / novi razgovor (`/clear`, `/new`) / telefon napustio ekran |
| događaj `chat.event` | – | `{"chat","seq","state":"stopped"|"starting"|"idle"|"working","prompt":{"text","options","selected"}|null,"activity","footer","item"?}`; stavka: `{"id","kind":"user"|"text"|"tool"|"error"|"info","text"?,"name"?,"summary"?,"status"?,"output"?}`. Preskočen `seq` = telefon ponovo zove `chat.open`. |
| događaj `terminal.screen` | – | `{"seq","full","cols","rows","lines":[[y,[[tekst,fg,bg,flags]...]]...],"history":[...],"cursor":[x,y],"cursor_visible","app_cursor","alternate","title","alive","sid"}`. Ide samo telefonu čiji je terminal. Boje su hex bez `#` (prazno = podrazumijevana), flags: 1 bold, 2 kurziv, 4 podvučeno, 8 obrnuto. Ako `seq` preskoči, telefon traži `terminal.refresh`. |
| `update.check` | `force?` | `{"current","latest","available","notes","installing","apk_url"}` (GitHub se pamti 2 min; `apk_url` je APK istog izdanja, za telefon) |
| događaj `update.available` | – | isti podaci kao `update.check`; računar provjerava GitHub svakih 5 min i javlja kad izađe novo izdanje |
| `feedback.report` | `kind` (bug/improvement/feature), `title`, `description?`, `app_info?` (objekat), `app_log?`, `include_logs?` | `{"created": true, "url", "number"}` ili, bez `gh`, `{"created": false, "url"` (formular), `"saved", "reason"}` |
| `update.install` | – | `{"version","started"}`: pokreće ažuriranje; servis se restartuje, telefon se sam ponovo spoji |
| `browser.open` | `url` (opciono, podrazumijevano google.com) | `{}` |
| `browser.search` | `query` | `{}` (otvara Google pretragu) |
| `browser.type` | `text` | `{"field","focused_now"}`: kuca u polje u fokusu. Ako nijedno nije u fokusu, fokusira prvo vidljivo polje (npr. pretragu) i označi stari tekst da ga novi zamijeni. Bez polja vraća `not_ready`. |
| `browser.key` | `key`: `Enter`, `Backspace`, `Tab`, `Escape`, `ArrowUp/Down/Left/Right` | `{}` |
| `browser.back` / `browser.close` | – | `{}` |
| `youtube.open` | – | `{}` (YouTube preko cijelog ekrana) |
| `youtube.search` | `query`, `limit` (podrazumijevano 15) | `{"query","corrected_query","results":[{"id","title","channel","duration_s","live","thumbnail"}]}`. PC otvara stranicu sa rezultatima, a lista se čita iz njenih podataka (`ytInitialData`), pa je ista kao na ekranu. `corrected_query` je upit za koji YouTube stvarno prikazuje rezultate. Ako stranica ne da ništa, koristi se yt-dlp (i ispravka "Did you mean" ako je ima) |
| `youtube.play` | `id`, `start_s` (opciono, početak iz linka `?t=`) | `{}` (pušta video, player preko cijelog ekrana; početak ide u URL pa važi i poslije reklame) |
| `youtube.toggle_pause` | – | stanje |
| `youtube.seek` | `delta_s` (npr. -10, +10, +30) | stanje |
| `youtube.seek_to` | `position_s` | stanje |
| `youtube.fullscreen` | `on` (bool) | stanje |
| `youtube.skip_ad` | – | stanje + `"method":"button"\|"seek"`: klik na "Preskoči", a ako ga nema, reklama se premota do kraja; `not_ready` kad nema reklame |
| `youtube.next` | – | stanje novog videa (dugme "Sljedeći" u plejeru, kao Shift+N) |
| `youtube.quality` | – | `{"current","current_label","preferred","available":[{"id","label"}]}` |
| `youtube.set_quality` | `quality` ("auto" ili id, npr. "hd1080") | isto kao `youtube.quality`; YouTube izbor pamti i za sljedeće videe |
| `youtube.close` | – | `{"closed":bool}`: zatvara Chrome prozor daljinskog |
| `youtube.account` | – | `{"signed_in":bool}`: da li je Chrome daljinskog prijavljen na Google (YouTube kolačići; bez pokretanja Chrome-a čita profil) |
| `youtube.sign_in` | – | `{"url"}`: otvara Google prijavu u običnom prozoru; telefon kuca preko `browser.type` / `browser.key` |
| `youtube.state` | – | `{"title","video_id","position_s","duration_s","paused","ended","fullscreen","ad","quality"}`, ili `{"video_id":null}` kad video nije otvoren |
| događaj `youtube.state` | – | šalje se svake ~1 s dok je otvoren video |

### 3.3 Modularnost: kako se dodaje nova funkcionalnost

**Na PC-u**: novi fajl u `pc/bt_remote/modules/`. Jezgro ga pronađe automatski, a u `config.toml` se može isključiti.
```python
from bt_remote.module import Module, action

class VolumeModule(Module):
    name = "volume"

    @action("up")
    async def up(self, step: int = 5) -> dict:
        ...
        return await self.get()
```
Modul dobija `self.ctx` sa konfiguracijom, loggerom, `emit(name, data)` za događaje i zajedničkim servisima (npr. `ctx.chrome`). Argumenti se provjeravaju po potpisu funkcije, a pogrešni vraćaju `bad_args`.

**Na telefonu**: novi paket u `features/` sa klasom koja implementira `RemoteFeature`, dodana u listu `FeatureRegistry`:
```kotlin
interface RemoteFeature {
    val id: String               // "volume"
    val title: String            // "Zvuk"
    val icon: ImageVector
    val requiredModule: String   // ekran se prikazuje samo ako ga PC prijavi u hello
    @Composable fun Screen(client: RemoteClient, onBack: () -> Unit)
}
```

### 3.4 Struktura repozitorija

```
daljinski bluthut/
├── docs/PLAN.md                      ← ovaj dokument
├── pc/
│   ├── pyproject.toml
│   ├── config.example.toml
│   ├── bt_remote/
│   │   ├── __main__.py               ← ulaz: python -m bt_remote
│   │   ├── config.py
│   │   ├── protocol.py               ← parsiranje/serijalizacija poruka
│   │   ├── module.py                 ← Module, @action, registar
│   │   ├── dispatcher.py
│   │   ├── transport/bluetooth.py    ← BlueZ Profile1 + RFCOMM
│   │   ├── transport/tcp.py          ← samo za razvoj (127.0.0.1)
│   │   ├── services/chrome.py        ← ChromeController (CDP)
│   │   └── modules/{system,power,volume,browser,youtube}.py
│   ├── tools/cli.py                  ← test klijent sa terminala
│   ├── install/{bt-remote.service,install.sh,uninstall.sh}
│   └── tests/
└── android/                          ← Gradle projekat
    └── app/src/main/java/.../btremote/
        ├── bluetooth/RfcommTransport.kt
        ├── protocol/{Messages.kt,RemoteClient.kt}
        ├── connection/{ConnectionManager.kt,DeviceStore.kt}
        ├── features/{FeatureRegistry.kt,power/,volume/,browser/,youtube/}
        └── ui/{HomeScreen.kt,ConnectScreen.kt,theme/}
```

### 3.5 Sigurnost

- Spojiti se mogu samo **upareni (paired)** uređaji: BlueZ profil traži autentifikaciju.
- U `config.toml` postoji `allowed_devices = ["AA:BB:..."]`. Ako lista nije prazna, ostali upareni uređaji se odbijaju.
- Gašenje i restart traže potvrdu u aplikaciji.
- CDP port sluša samo na `127.0.0.1` i radi samo na posebnom Chrome profilu.
- Jedan telefon je spojen u isto vrijeme.

---

## 4. Plan rada (faze)

| Faza | Taskovi | Rezultat |
|------|---------|----------|
| 1. Jezgro PC-a | T1 | Telefon (ili test aplikacija) se spaja preko BT-a i dobija odgovor na `system.hello` |
| 2. PC funkcionalnosti | T2, T3, T4 | Sve akcije iz 3.2 rade iz terminala (`tools/cli.py`), a servis se pokreće sam |
| 3. Android | T5, T6 | Aplikacija pokriva UC1-UC4 |

Redoslijed i zavisnosti: **T1 → (T2, T3 → T4)**, a **T5** može paralelno odmah poslije T1, jer je protokol definisan ovdje. **T6** ide poslije T5 i PC modula.

```
T1 ──┬── T2
     ├── T3 ── T4
     └── T5 ── T6 (treba T2, T4)
```

---

## 5. Taskovi

Svaki task je jedna cjelina koja se može završiti, testirati i predati nezavisno. "Gotovo" znači da su ispunjeni svi kriterijumi prihvatanja.

---

### T1: PC jezgro: protokol, Bluetooth server, modularni dispečer

**Status:** urađeno (2026-12-05). Svi kriterijumi provjereni; ping sa telefona (Redmi Note 14 Pro+) preko Bluetooth-a radi. Dodato: `bluetooth.spp_compat` (standardni SPP za test terminal aplikacije) i `bt-remote-pair` (uparivanje bez klikanja na računaru).

**Cilj:** servis koji prihvata Bluetooth RFCOMM vezu, čita JSON poruke, prosljeđuje ih modulima i vraća odgovore. Sve ostale PC funkcionalnosti se kače na ovo.

**Opseg:**
- Python paket `pc/bt_remote` (`pyproject.toml`, Python ≥3.12). Zavisnosti: `dbus-fast`, a za testove `pytest` i `pytest-asyncio`.
- `protocol.py`: parsiranje i serijalizacija poruka iz 3.1, validacija polja i greške po kodovima. Maksimalna dužina linije je 64 KB, duže poruke se odbijaju.
- `module.py`: bazna klasa `Module`, dekorator `@action(name)`, registar koji automatski učitava sve module iz `bt_remote/modules/`. Argumenti se provjeravaju i pretvaraju po potpisu funkcije (tipovi `int`, `float`, `bool`, `str`, podrazumijevane vrijednosti). Nepoznat ili pogrešan argument daje `bad_args`.
- `dispatcher.py`: prima zahtjev, nađe `modul.akcija` i pozove je. Neuhvaćen izuzetak daje `internal` greška sa porukom, a servis ne pada. Šalje događaje preko `ctx.emit`.
- `transport/bluetooth.py`: registracija profila preko BlueZ D-Bus API-ja (`org.bluez.ProfileManager1.RegisterProfile`) sa UUID-om iz 3.1, `Role=server`, `RequireAuthentication=true`. Implementacija `org.bluez.Profile1` (`NewConnection` prima fd socket-a, `RequestDisconnection`, `Release`). Čitanje i pisanje linija na tom socket-u preko asyncio. Provjera `allowed_devices`. Kad se BlueZ restartuje ili adapter ugasi i upali, profil se registruje ponovo.
- `transport/tcp.py`: isti protokol preko TCP-a na `127.0.0.1:8765`, uključuje se sa `--dev-tcp`. Služi za razvoj bez telefona.
- `modules/system.py`: `system.hello` (vraća listu modula i akcija iz registra) i `system.ping`.
- `config.py`: čita `~/.config/bt-remote/config.toml` (ako postoji). Polja: `allowed_devices`, `disabled_modules`, `log_level`, `chrome.*`, `youtube.*`. Postoji `config.example.toml`.
- Logovanje na stdout (završi u `journalctl --user -u bt-remote`): ko se spojio, koja akcija, trajanje, greške.
- `tools/cli.py`: interaktivni klijent preko TCP-a, npr. `python tools/cli.py volume.up step=10`, ispisuje odgovore i događaje.
- Testovi: protokol (ispravne i neispravne poruke), registar i validacija argumenata, dispečer (nepoznata akcija, izuzetak u modulu).

**Ne ulazi:** konkretni moduli osim `system`, instalacija kao servis (T2).

**Kriterijumi prihvatanja:**
1. `python -m bt_remote --dev-tcp` se pokrene, a `tools/cli.py system.hello` vrati listu modula.
2. Sa Android aplikacijom **Serial Bluetooth Terminal** (podešen custom UUID iz 3.1), na uparenom telefonu: poslana linija `{"v":1,"type":"req","id":1,"action":"system.ping","args":{}}` vrati `{"v":1,"type":"res","id":1,"ok":true,"data":{"pong":true}}`.
3. Neispravan JSON, nepoznata akcija i pogrešni argumenti vraćaju odgovarajuću grešku, a veza ostaje otvorena.
4. Prekid veze sa telefona ne ruši servis. Novo spajanje radi bez restarta servisa.
5. Novi modul (testni fajl u `modules/`) se pojavi u `system.hello` bez izmjena jezgra.
6. `pytest` prolazi.

---

### T2: PC moduli Gašenje i Zvuk, plus instalacija kao servis

**Status:** urađeno (2026-12-05). Zvuk testiran na računaru; gašenje/restart pokriveni automatskim testovima (stvarno gašenje se za sada ne testira, po dogovoru). Servis instaliran i uključen kao `bt-remote`.

**Cilj:** prva stvarno upotrebljiva verzija PC strane (UC1, UC2) koja se sama pokreće.

**Opseg:**
- `modules/power.py`: `shutdown` i `restart`. Odgovor se pošalje odmah, a akcija se izvrši nakon ~1.5 s (`systemctl poweroff` / `systemctl reboot`), da telefon dobije potvrdu. Greška logind-a (npr. polkit odbije) vraća `failed` sa porukom.
- `modules/volume.py`: `get`, `set`, `up`, `down`, `mute` preko `wpctl` na `@DEFAULT_AUDIO_SINK@`. `up` ograničava na 100% (`-l 1.0`). Parsira izlaz `wpctl get-volume` (npr. `Volume: 0.45 [MUTED]`) u `{"level":45,"muted":true}`. Sve akcije vraćaju novo stanje.
- Komande se pokreću kroz zajednički pomoćnik `run(cmd, timeout)`, sa timeout-om i greškom `failed` ako komanda ne uspije. Pomoćnik je u jezgru, za buduće module.
- `install/bt-remote.service`: systemd **user** unit, `After=` i `PartOf=graphical-session.target`, `WantedBy=graphical-session.target`, `Restart=on-failure`.
- `install/install.sh`: napravi venv u `~/.local/share/bt-remote/venv`, instalira paket, kopira `config.example.toml` ako config ne postoji, instalira i uključi unit (`systemctl --user enable --now`). Na kraju ispiše uputstvo za uparivanje telefona (`bluetoothctl`: `discoverable on`, `pairable on`). Skripta se može pokrenuti više puta (služi i za update). Postoji i `uninstall.sh`.
- `pc/README.md`: instalacija, uparivanje, auto-login (opciono), gledanje logova, rješavanje problema.
- Testovi: parsiranje `wpctl` izlaza (više primjera), power modul sa mock-ovanim pokretanjem komande.

**Kriterijumi prihvatanja:**
1. `cli.py volume.up step=10` pojača zvuk za 10% i vrati novo stanje. `volume.mute` isključi i uključi zvuk.
2. `cli.py power.restart` vrati odgovor i restartuje računar.
3. Poslije `install.sh` i restarta računara (sa prijavom) servis radi (`systemctl --user status bt-remote`) i telefon se može spojiti.
4. Ponovno pokretanje `install.sh` ne kvari postojeći config.

---

### T3: PC upravljanje Chrome-om (CDP) i modul Browser

**Status:** urađeno (2026-12-05). Svi kriterijumi provjereni na računaru (Wayland). Chrome se pokreće kao zaseban systemd servis, pa preživi restart bt-remote-a.

**Cilj:** UC3, otvaranje Chrome-a i pretraga ili kucanje sa telefona. Ovdje se pravi i `ChromeController` koji koristi i YouTube (T4).

**Opseg:**
- Zavisnost: `websockets`.
- `services/chrome.py`, klasa `ChromeController` (jedna instanca u `ctx.chrome`):
  - `ensure_running(fullscreen: bool)`: ako Chrome sa našim profilom ne radi, pokreće `google-chrome --user-data-dir=<profil> --remote-debugging-port=<port> --no-first-run --no-default-browser-check`, čeka da CDP endpoint (`http://127.0.0.1:<port>/json/version`) odgovori (timeout 15 s). Ako radi, koristi postojeći.
  - Pronalazi i drži "naš" tab: CDP sesija na aktivnoj stranici, a ako je nema, otvara novu.
  - `navigate(url)`, `insert_text(text)` (`Input.insertText`), `press_key(key)` (`Input.dispatchKeyEvent` keyDown/keyUp sa ispravnim `code`/`windowsVirtualKeyCode`), `evaluate(js)` (`Runtime.evaluate`, vraća vrijednost), `set_window_state("fullscreen"|"maximized"|"normal")` (`Browser.getWindowForTarget` + `Browser.setWindowBounds`), `back()`, `close()`.
  - Ako se Chrome zatvori ili WebSocket pukne, sljedeći poziv ponovo uspostavlja vezu ili pokreće Chrome.
  - Okruženje za pokretanje Chrome-a: nasljeđuje `WAYLAND_DISPLAY`/`DISPLAY` iz korisničke sesije. Dodaje `--ozone-platform-hint=auto`.
- Konfiguracija: `chrome.binary`, `chrome.profile_dir`, `chrome.debug_port` (podrazumijevano 9222).
- `modules/browser.py`: `open` (maximized, URL ili google.com), `search` (navigira na `https://www.google.com/search?q=<url-enkodovan upit>`), `type`, `key` (dozvoljeni tasteri iz 3.2), `back`, `close`.
- Kad se Chrome prvi put pokrene sa novim profilom, korisnik se jednom prijavi na Google/YouTube. Ovo ide u README.
- Testovi: mapiranje tastera u CDP parametre, kodiranje URL-a pretrage. Za `ChromeController` je dovoljan ručni test (vidi kriterijume).

**Kriterijumi prihvatanja:**
1. `cli.py browser.open` otvori Chrome preko većeg dijela ekrana. Kad Chrome već radi, ne otvara novi prozor.
2. `cli.py browser.search query="vremenska prognoza Banja Luka"` prikaže Google rezultate.
3. Klik u neko polje na stranici, pa `browser.type text="zdravo"` i `browser.key key=Enter` upišu tekst i potvrde ga.
4. Ručno zatvoren Chrome, pa ponovo `browser.open`: Chrome se otvori ponovo bez restarta servisa.
5. Sve radi na Wayland sesiji.

---

### T4: PC modul YouTube

**Status:** urađeno (2026-12-05). Svi kriterijumi provjereni na računaru, uključujući reklame (dvije zaredom): za vrijeme reklame pauza radi, a premotavanje vraća `not_ready`. Dodato u stanje: `ad`, `ended`, a u rezultate pretrage `live`.

**Cilj:** UC4, YouTube preko cijelog ekrana, pretraga, puštanje i kontrola videa sa telefona.

**Opseg:**
- Zavisnost: `yt-dlp` (koristi se kao Python biblioteka, `extract_flat`, pretraga `ytsearch<N>:<upit>`). Poziv ide u thread pool, sa timeout-om 15 s. `install.sh` ažurira yt-dlp pri svakom pokretanju.
- `modules/youtube.py`, preko `ctx.chrome`:
  - `open`: `ensure_running`, navigacija na `https://www.youtube.com`, prozor u `fullscreen`.
  - `search`: vraća rezultate (`id`, `title`, `channel`, `duration_s`, `thumbnail` = `https://i.ytimg.com/vi/<id>/mqdefault.jpg`), a Chrome paralelno otvara `youtube.com/results?search_query=...`, tako da se rezultati vide i na ekranu računara.
  - `play`: navigacija na `https://www.youtube.com/watch?v=<id>`, čeka da postoji `<video>` element (timeout 15 s), pokreće reprodukciju i uključuje player fullscreen (taster `f` preko CDP-a ako player već nije fullscreen; provjera preko `document.fullscreenElement`).
  - `toggle_pause`, `seek` (`video.currentTime += delta`, ograničeno na [0, trajanje]), `seek_to`, `fullscreen` (taster `f` ili `Escape` prema traženom stanju), `state` (čitanje iz `video` elementa i naslova stranice). Sva JS logika je na jednom mjestu (konstante sa skriptama), da se lako popravi kad YouTube promijeni stranicu.
  - Akcije koje traže video kad on nije otvoren vraćaju `not_ready`.
  - Dok je klijent spojen i otvorena je `watch` stranica, modul šalje događaj `youtube.state` svake ~1 s. Kad video nije otvoren, ne šalje ništa.
- Testovi: pretvaranje yt-dlp rezultata u format odgovora (na snimljenom primjeru), računanje `seek` granica.

**Kriterijumi prihvatanja:**
1. `youtube.open` prikaže YouTube preko cijelog ekrana.
2. `youtube.search query="lofi"` vrati ≥10 rezultata sa svim poljima u roku od ~5 s, a ekran računara prikaže iste rezultate.
3. `youtube.play id=<id iz pretrage>` pusti video preko cijelog ekrana.
4. `seek delta_s=30`, `seek delta_s=-10`, `seek_to position_s=60`, `toggle_pause` rade i vraćaju tačno stanje.
5. `cli.py` prikazuje događaje `youtube.state` dok video svira, sa pozicijom koja raste.
6. Reklama prije videa ne ruši ništa: kontrole i `state` rade kad se reklama završi. Preskakanje reklama nije dio v1.

---

### T5: Android jezgro: povezivanje, protokol, modularni UI

**Status:** urađeno (2026-12-05). Build i 18 unit testova prolaze; aplikacija se instalira slanjem APK-a Bluetooth-om. Odstupanja od plana: izabrani računar se pamti u SharedPreferences (umjesto DataStore), a podrazumijevani timeout poziva je 8 s (umjesto 5 s), jer `youtube.play` i pretraga traju duže.

**Cilj:** aplikacija koja se spaja na računar, drži vezu i prikazuje početni ekran sa funkcionalnostima koje PC podržava. Konkretni ekrani dolaze u T6.

**Opseg:**
- Gradle projekat u `android/`: Kotlin, Jetpack Compose, Material 3, `minSdk 26`, `targetSdk` najnoviji stabilni, kotlinx-serialization, Coroutines/Flow, Navigation Compose. Jednostavan ručni DI (`AppContainer`), bez Hilt-a.
- Dozvole: `BLUETOOTH_CONNECT` (Android 12+) sa zahtjevom u toku rada i objašnjenjem ako je odbijena. Za starije verzije `BLUETOOTH`. Ako je Bluetooth isključen, aplikacija nudi da ga uključi.
- `RfcommTransport`: `createRfcommSocketToServiceRecord(UUID)`, spajanje na IO dispečeru, čitanje linija u korutini, upis sa mutex-om. Expose-uje `incoming: Flow<String>` i stanje veze.
- `RemoteClient`: dodjela `id`-a, `suspend fun call(action, args): JsonObject` sa timeout-om 5 s i korelacijom odgovora po `id`. Greške se pretvaraju u `RemoteException(code, message)`. `events: SharedFlow<Event>`. Poslije spajanja automatski šalje `system.hello` i čuva `capabilities`.
- `ConnectionManager`: stanja `Disconnected / Connecting / Connected(hostname) / Error(poruka)`. Ponovno spajanje sa backoff-om (1, 2, 5, 10 s) kad veza pukne. Spaja se kad je aplikacija u prvom planu, a prekida poslije ~30 s u pozadini.
- `ConnectScreen`: lista **uparenih** uređaja (`bondedDevices`, bez skeniranja i bez dozvole za lokaciju) i izbor računara. Izbor se pamti (DataStore) i sljedeći put se aplikacija spaja automatski. Kratko uputstvo kako upariti računar u Android podešavanjima.
- `FeatureRegistry` i interfejs `RemoteFeature` iz 3.3. `HomeScreen` prikazuje mrežu velikih pločica samo za funkcionalnosti čiji je `requiredModule` u `capabilities`. Na vrhu je traka stanja veze (ime računara, spojeno ili spajanje).
- Zajednički UI dijelovi: dugme sa vibracijom (haptic), dijalog potvrde, prikaz greške (snackbar sa porukom iz `RemoteException`).
- Unit testovi: serijalizacija i parsiranje poruka, `RemoteClient` (korelacija, timeout, greška, događaj) sa lažnim transportom.

**Kriterijumi prihvatanja:**
1. Na telefonu uparenom sa računarom (servis iz T1/T2 radi): izbor računara, spajanje i prikaz imena računara na Home-u.
2. Pri sljedećem otvaranju aplikacija se spoji automatski bez biranja.
3. Kad se servis na PC-u ugasi, aplikacija prikaže "spajanje..." i spoji se sama kad servis ponovo krene.
4. Home prikazuje samo pločice za module koje PC prijavi. Testna pločica čiji modul ne postoji se ne vidi.
5. Unit testovi prolaze.

---

### T6: Android ekrani: Gašenje, Zvuk, Browser, YouTube

**Status:** implementirano (2026-12-05), verzija 0.2.0; čeka završni test na telefonu. Dodato uz plan: pločice u boji, dugmad Gore/Dolje (PageUp/PageDown) na ekranu Chrome i oznaka "REKLAMA" u plejeru.

**Cilj:** UC1-UC4 na telefonu, jednostavno za korištenje jednom rukom.

**Opseg** (svaki ekran je zaseban paket u `features/` i registruje se u `FeatureRegistry`):
- **Power:** dva velika dugmeta, "Ugasi" i "Restart". Oba traže dijalog potvrde. Poslije uspjeha se prikaže poruka, a gubitak veze se tada ne prikazuje kao greška.
- **Zvuk:** veliki prikaz nivoa (%), dugmad −/+, dugme mute i klizač (šalje `volume.set` kad se pusti). Stanje se učitava pri otvaranju. **Fizička dugmad za jačinu na telefonu** dok je aplikacija u prvom planu šalju `volume.up/down` umjesto da mijenjaju zvuk telefona, a ovo se može isključiti u podešavanjima. Brza −/mute/+ traka je i na Home-u.
- **Browser:** dugme "Otvori Chrome", polje za pretragu sa dugmetom "Traži" (i Enter na tastaturi), te sekcija "Kucanje" (tekst se šalje sa `browser.type`, plus dugmad Enter, Backspace, Tab, Nazad).
- **YouTube:**
  - Pri otvaranju ekrana se šalje `youtube.open`.
  - Pretraga na vrhu i lista rezultata (sličica preko Coil-a, naslov, kanal, trajanje). Klik pušta video (`youtube.play`).
  - Panel plejera (vidljiv kad postoji `youtube.state`): naslov, klizač pozicije (`seek_to` kad se pusti), vrijeme `1:03 / 4:05`, velika dugmad ⏪10 s / ⏯ / 10 s⏩, dugmad ±30 s i dugme za fullscreen. Stanje se osvježava iz događaja `youtube.state`.
  - Prazna stanja i greške: nema rezultata, nema interneta za sličice (prikaže se lista bez slika), `not_ready`.
- Dok traje poziv dugme pokazuje da radi, a ne može se pritisnuti dvaput za akcije koje nisu idempotentne (power).

**Kriterijumi prihvatanja** (ručni test na pravom telefonu i računaru):
1. UC1: "Restart", pa potvrda, i računar se restartuje. Bez potvrde se ništa ne desi.
2. UC2: −/+, mute, klizač i fizička dugmad telefona mijenjaju zvuk računara, a prikaz na telefonu prati stvarni nivo.
3. UC3: "Otvori Chrome", pa upit, pa "Traži", i na računaru se pojave Google rezultati.
4. UC4: YouTube pločica otvori YouTube preko cijelog ekrana. Pretraga sa telefona, izbor videa, video ide preko cijelog ekrana. Premotavanje ±10/±30 s, klizač i pauza rade, a pozicija na telefonu se pomjera dok video svira.
5. Sve radi na udaljenosti ~5 m od računara, bez gledanja u ekran računara za osnovne radnje.

---

## 6. Kasnije (nije dio v1, arhitektura to podržava)

- Touchpad / miš i tastatura za cijeli sistem: novi PC modul preko `uinput` (virtuelni uređaj, radi i na Wayland-u) i novi ekran sa touchpad-om.
- Media tasteri za bilo koji plejer (MPRIS preko D-Bus-a).
- Preskakanje YouTube reklama, liste (playlists), "sljedeći video".
- Zaključavanje ekrana, spavanje (suspend), tajmer za gašenje.
- Obavještenja sa PC-a na telefonu (događaji već postoje u protokolu).
- Wi-Fi kao rezervni transport (isti protokol preko TCP-a, transport sloj je već odvojen).

## 7. Rizici i napomene

| Rizik | Mjera |
|-------|-------|
| YouTube mijenja izgled stranice, pa JS skripte prestanu raditi | Sve skripte su na jednom mjestu u `youtube.py`. Kontrole koriste standardni `<video>` element, koji se rijetko mijenja. |
| yt-dlp prestane raditi zbog promjena na YouTube-u | `install.sh` ga ažurira. Greška se jasno prikaže na telefonu. |
| Servis ne radi dok se korisnik ne prijavi | Uključiti GNOME auto-login (opisano u README-u). |
| Polkit odbije gašenje (npr. drugi korisnik je prijavljen) | Vraća se `failed` sa porukom. U README-u stoji opcionalno polkit pravilo. |
| Domet Bluetooth-a ~10 m, zidovi smanjuju | Prihvatljivo za upotrebu u sobi. |
