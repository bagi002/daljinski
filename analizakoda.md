# Analiza koda

Pregledan je kod na commitu `72eb9fb` (v0.5.2). Pregled obuhvata Python servis za Ubuntu, Android aplikaciju i instalacijske skripte.

## Visok prioritet

### 1. Otkazivanje može ostaviti zakazano gašenje aktivnim

`power.shutdown` i `power.restart` provjeravaju postoji li tajmer, pa čekaju odgovor od logind-a. Ako dva zahtjeva stignu istovremeno, oba mogu proći provjeru i napraviti svoj tajmer. Drugi prepiše `self._pending`, tako da `power.cancel` otkaže samo njega. U provjeri s lažnim logind-om oba zahtjeva su dobila potvrdu, a prvi tajmer je ostao aktivan nakon otkazivanja.

**Ispravka.** Provjeru i upis tajmera uraditi kao jednu cjelinu bez čekanja između, uz ponovnu provjeru poslije logind-a. Dodati regresijski test sa dva istovremena zahtjeva i otkazivanjem. [power.py:98](pc/bt_remote/modules/power.py#L98) · [power.py:71](pc/bt_remote/modules/power.py#L71)

### 2. Uklanjanje telefona s liste dozvoljenih ne ukida njegov Wi-Fi pristup

`allowed_devices` se provjerava pri Bluetooth spajanju. Wi-Fi koristi jedan trajni ključ koji dijele svi prethodno odobreni telefoni. Telefon koji već ima ključ i dalje može upravljati računarom preko Wi-Fi-ja nakon uklanjanja s liste ili Bluetooth rasparivanja, sve dok ključ važi. Dodatno, prazna lista pušta svaki upareni uređaj, pa brisanje posljednje adrese samo po sebi ponovo otvara Bluetooth pristup svim uparenim uređajima.

**Ispravka.** Izdavati zaseban Wi-Fi ključ po uređaju i provjeravati dozvolu tog uređaja pri autentikaciji. Razdvojiti praznu listu od eksplicitne opcije koja dozvoljava sve uparene uređaje. [bluetooth.py:162](pc/bt_remote/transport/bluetooth.py#L162) · [wifi.py:70](pc/bt_remote/transport/wifi.py#L70) · [server.py:80](pc/bt_remote/server.py#L80) · [config.py:44](pc/bt_remote/config.py#L44)

## Srednji prioritet

### 3. Wi-Fi sesija prima događaje prije autentikacije

`Hub` upisuje novu sesiju u listu čim je veza uspostavljena, a `broadcast()` šalje događaje svim sesijama. Klijent tako može primiti naslov i stanje YouTube videa ili podatke o zakazanom gašenju prije provjere ključa. Sesija koja ne šalje poruke ostaje otvorena bez roka za prijavu. Rok za TLS rukovanje pokriva samo uspostavljanje TLS veze.

**Ispravka.** Slati događaje i računati aktivne klijente tek poslije uspješne autentikacije. Uvesti kratak rok za prijavu i zatvoriti sesiju kod neispravnog prvog zahtjeva. [server.py:45](pc/bt_remote/server.py#L45) · [server.py:144](pc/bt_remote/server.py#L144) · [wifi.py:134](pc/bt_remote/transport/wifi.py#L134) · [youtube.py:320](pc/bt_remote/modules/youtube.py#L320)

### 4. Prekid veze može ostaviti pritisnutu tipku ili dugme miša

Servis otkazuje aktivne zahtjeve kad se klijent odspoji. Otkazivanje između pritiska i puštanja tipke prekida niz događaja, a zajednička Mutter sesija nastavlja da živi do isteka neaktivnosti. Dugme miša uključeno opcijom „Drži“ može ostati pritisnuto kad se veza prekine prije slanja otpuštanja. Provjera s lažnim ulaznim uređajem zabilježila je `Ctrl down` bez `Ctrl up` nakon otkazivanja.

**Ispravka.** Garantovati otpuštanje privremeno pritisnutih tipki pri grešci i otkazivanju. Dugmad koja klijent drži evidentirati po sesiji i otpustiti pri prekidu. Pri planiranom prelasku s Bluetooth-a na Wi-Fi uskladiti stanje opcije „Drži“ s računarom. [server.py:64](pc/bt_remote/server.py#L64) · [input.py:101](pc/bt_remote/modules/input.py#L101) · [input.py:125](pc/bt_remote/modules/input.py#L125) · [InputFeature.kt:148](android/app/src/main/java/com/btremote/features/input/InputFeature.kt#L148)

### 5. Zakašnjeli signal iz stare Mutter sesije može poništiti novu sesiju

`close()` ukloni staru sesiju iz `self._session` prije nego što završi `call_stop()`. Novi zahtjev u međuvremenu može otvoriti novu sesiju. Ako signal `Closed` stare sesije dođe kasnije, njegov callback briše trenutno upisanu sesiju. Sličan problem postoji kad paralelni poziv dobije grešku na staroj sesiji i bez provjere prepiše `self._session`. Provjera s lažnim sesijama potvrdila je da stari callback briše novu sesiju.

**Ispravka.** Vezati callback za konkretnu sesiju i brisati referencu samo ako je ta sesija još aktivna. Isto pravilo primijeniti pri ponavljanju neuspjelog poziva. [remote_input.py:47](pc/bt_remote/services/remote_input.py#L47) · [remote_input.py:71](pc/bt_remote/services/remote_input.py#L71) · [remote_input.py:90](pc/bt_remote/services/remote_input.py#L90)

### 6. Kucanje uživo nastavlja od pogrešnog teksta nakon greške

Android postavlja `sent = now` čim stavi izmjenu u red, prije potvrde računara. Ako veza pukne i računar propusti neko slovo, sljedeća izmjena se računa kao da je slovo upisano. Brisanje više od 200 znakova dodatno se skrati na 200, a Android ipak evidentira da je cijela izmjena poslana. Duži tekst s dijakriticima takođe može isteći usred unosa. Same pauze za Unicode iznose oko 64 ms po znaku, dok telefon čeka odgovor osam sekundi, a servis po pravilu dopušta 30 sekundi.

**Ispravka.** Računati razliku od potvrđenog stanja, dijeliti duge unose i brisanja u manje zahtjeve te pri djelimičnom unosu ili prekidu tražiti ponovno usklađivanje. [InputFeature.kt:104](android/app/src/main/java/com/btremote/features/input/InputFeature.kt#L104) · [input.py:140](pc/bt_remote/modules/input.py#L140) · [input.py:161](pc/bt_remote/modules/input.py#L161) · [RemoteClient.kt:90](android/app/src/main/java/com/btremote/protocol/RemoteClient.kt#L90) · [config.py:35](pc/bt_remote/config.py#L35)

### 7. Android ponavlja Wi-Fi spajanje na zastarjelu adresu

Dok je povezan preko Bluetooth-a, telefon zatraži `system.wifi` na početku i zatim iznova pokušava koristiti iste adrese. Ako računar poslije toga dobije novu IP adresu ili pređe na drugu mrežu, telefon ostaje na Bluetooth-u dok se Bluetooth veza sama ne obnovi. Isto se dešava kada pri prvom upitu računar još nema dostupnu IP adresu.

**Ispravka.** Ponovo zatražiti adrese preko Bluetooth-a nakon niza neuspjelih Wi-Fi pokušaja, uz ograničenje učestalosti. [ConnectionManager.kt:193](android/app/src/main/java/com/btremote/connection/ConnectionManager.kt#L193) · [ConnectionManager.kt:267](android/app/src/main/java/com/btremote/connection/ConnectionManager.kt#L267) · [wifi.py:144](pc/bt_remote/transport/wifi.py#L144)

### 8. Otkazivanje zahtjeva ostavlja pokrenut sistemski proces

`proc.run()` gasi i čeka proces kada istekne njegov vlastiti rok, ali vanjsko otkazivanje prolazi mimo tog čišćenja. To se dešava kad se telefon odspoji ili istekne rok dispečera. Pokrenuta komanda može nastaviti raditi i poslije otkazivanja zahtjeva. Provjera s lažnim procesom potvrdila je da se pri otkazivanju ne pozivaju ni `kill()` ni `wait()`.

**Ispravka.** Očistiti i sačekati pokrenut proces i pri vanjskom otkazivanju, pa proslijediti `CancelledError`. [proc.py:20](pc/bt_remote/proc.py#L20) · [dispatcher.py:21](pc/bt_remote/dispatcher.py#L21) · [server.py:64](pc/bt_remote/server.py#L64)

### 9. Količina zahtjeva u obradi po vezi je neograničena

Servis pravi zaseban `asyncio` zadatak za svaku primljenu komandu i nastavlja čitati podatke. Red izlaznih poruka jeste ograničen, ali zadaci mogu nastaviti da se gomilaju dok čekaju odgovor sporih akcija ili mjesto u tom redu. Posljedica su rast potrošnje memorije i kašnjenje komandi uređaja pri velikom prilivu zahtjeva.

**Ispravka.** Ograničiti broj primljenih zahtjeva koji čekaju ili se obrađuju po sesiji. Kad se dostigne granica, pauzirati čitanje dok se ne oslobodi mjesto. [server.py:41](pc/bt_remote/server.py#L41) · [server.py:59](pc/bt_remote/server.py#L59) · [server.py:93](pc/bt_remote/server.py#L93)

### 10. YouTube link s vremenom početka gubi premotavanje tokom reklame

Android prvo šalje `youtube.play`, pa jednom pozove `youtube.seek_to`. Servis dopušta da `play` završi dok je reklama aktivna, a `seek_to` tada odbija premotavanje. Poslije reklame nema ponovnog pokušaja, pa korisnik koji pošalje link s `?t=90` može dobiti video od početka.

**Ispravka.** Predati vrijeme početka komandi za puštanje i vezati ga za traženi video, tako da se primijeni kada njegov plejer bude spreman. [YoutubeFeature.kt:115](android/app/src/main/java/com/btremote/features/youtube/YoutubeFeature.kt#L115) · [youtube.py:294](pc/bt_remote/modules/youtube.py#L294) · [youtube.py:406](pc/bt_remote/modules/youtube.py#L406) · [youtube.py:433](pc/bt_remote/modules/youtube.py#L433)

## Niži prioritet

### 11. Instalacija s prilagođenim `XDG_DATA_HOME` postavlja pogrešnu putanju servisa

Instalacijska skripta pravi virtualno okruženje ispod `XDG_DATA_HOME` kada je varijabla postavljena. Systemd jedinica uvijek očekuje izvršni fajl u `~/.local/share`. Na takvoj instalaciji servis se neće pokrenuti ili će pokrenuti staru kopiju iz podrazumijevane putanje ako ona još postoji.

**Ispravka.** Generisati `ExecStart` iz iste putanje koju instalacijska skripta koristi za virtualno okruženje, uz systemd citiranje putanje. [install.sh:6](pc/install/install.sh#L6) · [install.sh:66](pc/install/install.sh#L66) · [bt-remote.service:7](pc/install/bt-remote.service#L7)

## Provjera

- Python — `cd pc && .venv/bin/python -m pytest -q`. Prošlo svih 147 testova.
- Android — `cd android && JAVA_HOME=/snap/android-studio/current/jbr ./gradlew testDebugUnitTest --rerun-tasks`. Prošla sva 33 testa.
- Dodatne lokalne provjere s lažnim zavisnostima potvrdile su nalaze o paralelnim tajmerima, otpuštanju tipke, zakašnjelom signalu Mutter sesije i čišćenju procesa. Ostali nalazi proizlaze iz pregleda koda.
- Pregled je obavljen bez provjere integracije na fizičkom telefonu, preko Bluetooth adaptera ili u aktivnoj GNOME/Chrome sesiji.
