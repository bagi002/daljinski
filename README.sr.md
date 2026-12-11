# 📱 RCLin

🇬🇧 [English](README.md) · 🇷🇸 **Srpski**

> ⬆️ **Imaš verziju stariju od 0.10.0** (aplikacija se još zove „Daljinski“)? Ona se ne može sama ažurirati:
> **[ovako je jednom ručno ažuriraš na 0.10.0](docs/UPDATE-OLD.md#srpski)**. Poslije toga sve ide samo.

**Upravljaj Ubuntu računarom sa Android telefona.** Telefon razgovara direktno sa računarom: preko kućnog Wi‑Fi-ja kad je
dostupan (brže, npr. za miša), a preko Bluetooth-a kad nije. Ne treba ti internet nalog ni server, a radi i bez Wi‑Fi-ja.

Idealno za računar spojen na TV: zavališ se na kauč, na telefonu potražiš video, a on se pusti preko cijelog ekrana na računaru.

| | Šta može |
|---|---|
| ▶️ **YouTube** | Pretraga sa telefona (ista lista kao na ekranu računara) ili nalijepljen YouTube link, puštanje preko cijelog ekrana, pauza, premotavanje, klizač, **sljedeći video**, **preskakanje reklame**, **izbor kvaliteta** |
| 🔊 **Zvuk** | Glasnije, tiše, isključi zvuk, klizač. Do 150% ako je u Ubuntu-u uključeno „Pojačanje iznad 100%“. Dugmad za jačinu zvuka na telefonu mijenjaju zvuk računara (može se isključiti). |
| 🖱️ **Miš i tastatura** | Telefon kao touchpad (klik, desni klik sa dva prsta, skrolovanje sa dva prsta, prevlačenje) i tastatura za bilo koji program, sa našim slovima i prečicama (Ctrl+C, Alt+Tab, Super…) |
| 💻 **Terminal** | Terminal računara na telefonu: bash sa bojama, kucanje sa tastature telefona, traka sa Ctrl, Esc, Tab, strelicama i ^C. Radi i vim, htop, nano. Skrolovanje unazad. Ako se veza prekine, terminal te čeka 15 minuta. |
| 🤖 **Projekti** | Izaberi folder na računaru, otvori ga u VS Code-u ili Cursor-u i upravljaj Claude Code-om, Codex-om, GitHub Copilot-om ili Cursor Agent-om sa telefona, svaki u svom terminalu. Claude Code i Codex imaju i chat kao u VS Code-u, nakačen na istu sesiju kao terminal: poruke, kartice za alate, odgovori na pitanja agenta i prijedlozi /komandi. Agent radi i dok te nema; vratiš se i nastaviš. Treba `tmux`. |
| 🐙 **GitHub** | Otvori GitHub u pregledaču na računaru, traži repozitorije (ili pogledaj svoje) i jednim dodirom kloniraj neki na radnu površinu računara, pa ga otvori u VS Code-u ili u Projektima. |
| 🌐 **Browser** | Otvori Chrome, pretraži Google, kucaj u polja na stranici sa tastature telefona, Enter, Briši, Tab, nazad |
| ⏻ **Gašenje** | Ugasi ili restartuj računar, ili **ugasi kasnije** (15 min, 30 min, 1 h… ili koliko hoćeš), sa odbrojavanjem i dugmetom za otkazivanje |

Aplikacija se sama spaja čim je otvoriš. Kad na GitHub-u izađe nova verzija, aplikacija to javi i nudi dugme
**Preuzmi** (za sebe) i **Ažuriraj** (za servis na računaru), pa ništa ne moraš raditi ručno. Ako računar nije dostupan, sama se ponovo spoji kad postane dostupan.

U **podešavanjima** (zupčanik gore desno) biraš svijetlu ili tamnu temu, jezik (srpski ili engleski),
da li dugmad za jačinu na telefonu mijenjaju zvuk računara, i ručno provjeravaš ima li nova verzija.
Tu možeš i **prijaviti grešku ili predložiti poboljšanje ili novu funkciju**: postaje issue na GitHub-u
projekta, uz logove telefona i računara ako želiš (na računaru jednom treba `gh auth login`).

---

## 🚀 Instalacija (oko 5 minuta)

### Šta ti treba

- **Računar:** Ubuntu **24.04 ili noviji** sa Bluetooth-om (ugrađenim ili USB adapterom) i [Google Chrome](https://www.google.com/chrome/)
- **Telefon:** Android **8.0 ili noviji**

### 1. Računar

Otvori Terminal (`Ctrl+Alt+T`) i nalijepi:

```bash
sudo apt install -y git python3-venv
git clone https://github.com/bagi002/daljinski.git ~/daljinski
~/daljinski/pc/install/install.sh
```

Na kraju te skripta pita **„Upariti telefon sada?“**. Pritisni Enter, pa na telefonu:

1. *Podešavanja → Bluetooth → Upari novi uređaj*
2. Izaberi svoj računar i potvrdi kod

Računar prihvata uparivanje sam i pamti tvoj telefon kao jedini koji smije da upravlja njime.

> 💡 Servis se sam pokreće pri svakoj prijavi na računar. Ako hoćeš da radi odmah po paljenju (bez kucanja lozinke), uključi
> *Settings → System → Users → Automatic Login*.

### 2. Telefon

1. Na telefonu otvori **[RCLin.apk](https://github.com/bagi002/daljinski/releases/latest/download/RCLin.apk)** i preuzmi ga.
2. Otvori preuzeti fajl i instaliraj ga. Telefon će pitati da li dozvoljavaš instalaciju iz preglednika: dozvoli.
3. Otvori **RCLin** i dozvoli Bluetooth. Aplikacija sama pronađe računar sa daljinskim i spoji se (ako ih ima više, izabereš jedan).

Gotovo! 🎉

---

## ❓ Česta pitanja i problemi

<details>
<summary><b>Moj računar se ne pojavljuje na listi u aplikaciji</b></summary>

Lista prikazuje samo uparene uređaje. Upari telefon ponovo:

```bash
~/.local/share/bt-remote/venv/bin/bt-remote-pair --add-to-config
systemctl --user restart bt-remote
```
</details>

<details>
<summary><b>Aplikacija stalno piše „Čekam računar“</b></summary>

Provjeri da li servis radi:

```bash
systemctl --user status bt-remote
journalctl --user -u bt-remote -n 30
```

Ako u logu piše `odbijena veza ... nije u allowed_devices`, telefon nije na listi dozvoljenih. Upari ga ponovo (vidi iznad)
ili dodaj njegovu adresu u `allowed_devices` u `~/.config/bt-remote/config.toml` (adrese vidiš sa `bluetoothctl devices Paired`),
pa `systemctl --user restart bt-remote`.
</details>

<details>
<summary><b>Telefon je već bio uparen sa računarom od ranije</b></summary>

Onda ne moraš ponovo da uparuješ: kad te skripta pita „Upariti telefon sada?“, odgovori `n`. Skripta pokaže već
uparene uređaje i pita koji telefon smije da upravlja računarom; upiši njegov broj.
</details>

<details>
<summary><b>Gašenje kaže „sistem ne dozvoljava gašenje bez lozinke“</b></summary>

Ubuntu traži lozinku za gašenje kad je na računaru prijavljen još neki korisnik. Odjavi drugog korisnika.
</details>

<details>
<summary><b>YouTube pretraga ili kontrole prestanu da rade</b></summary>

YouTube povremeno mijenja svoju stranicu. Ažuriraj RCLin:

```bash
cd ~/daljinski && git pull && ./pc/install/install.sh
```
</details>

<details>
<summary><b>Miš i tastatura ne rade</b></summary>

Rade samo u GNOME okruženju (podrazumijevano na Ubuntu-u). Dok ih koristiš, GNOME u gornjoj traci može prikazati
ikonicu daljinskog upravljanja; nestane minut poslije zadnjeg pokreta. Ako slova č, ć, š, đ, ž ne izlaze, provjeri da je
uključen IBus: *Settings → Keyboard* (na Ubuntu-u je uključen podrazumijevano).
</details>

<details>
<summary><b>Hoću da budem prijavljen na svoj YouTube/Google nalog</b></summary>

RCLin koristi poseban Chrome profil, pa na početku nije prijavljen. Na YouTube ekranu aplikacije pritisni **Prijavi se**:
na računaru se otvori Google prijava, a e-mail i lozinku kucaš sa telefona. To radiš samo jednom;
prijava ostaje zapamćena. (Možeš se prijaviti i direktno u prozoru Chrome-a koji RCLin otvori.)
</details>

<details>
<summary><b>Aplikacija piše „Spojeno preko Bluetooth-a“ iako sam na Wi‑Fi-ju</b></summary>

Telefon i računar moraju biti u istoj mreži (isti ruter). Aplikacija sama pokušava preći na Wi‑Fi svakih 15 sekundi.
Ako imaš uključen firewall (`sudo ufw status`), otvori port: `sudo ufw allow 8766/tcp`.
Mreže za goste i neki javni Wi‑Fi-jevi ne dozvoljavaju da se uređaji vide, pa tamo ostaje Bluetooth.
</details>

<details>
<summary><b>Miš povremeno trza</b></summary>

Najčešći uzrok je štednja energije na Wi‑Fi kartici računara: kartica „drijema“ i zadržava pakete i po par stotina
milisekundi (provjera: `iw dev` pa `iw dev <ime> get power_save`). Isključi je za svoju Wi‑Fi mrežu:

```bash
nmcli connection modify "$(nmcli -g GENERAL.CONNECTION device show "$(nmcli -g DEVICE,TYPE device | grep ':wifi$' | cut -d: -f1 | head -1)")" 802-11-wireless.powersave 2
nmcli device reapply "$(nmcli -g DEVICE,TYPE device | grep ':wifi$' | cut -d: -f1 | head -1)"
```

Računar spojen kablom nema ovaj problem. Na telefonu aplikacija sama isključuje štednju dok je otvorena.
</details>

<details>
<summary><b>Zašto zvuk sa telefona ne ide na računar?</b></summary>

Namjerno je tako. Kad se telefon spoji radi daljinskog, Android bi inače poslao i muziku i pozive na zvučnike računara.
Instalacija zato isključuje da računar glumi Bluetooth zvučnik za telefone. Zvučnici i slušalice spojeni *na* računar
i dalje rade normalno. Ako ipak želiš staro ponašanje, obriši
`~/.config/wireplumber/wireplumber.conf.d/51-daljinski-bez-zvuka-sa-telefona.conf` i pokreni `systemctl --user restart wireplumber`.
</details>

<details>
<summary><b>Kako da ažuriram ili uklonim RCLin?</b></summary>

- **Samo od sebe (verzija 0.10.0 i novije):** računar svakih 5 minuta provjeri GitHub i javi telefonu kad ima nova verzija, za računar i za aplikaciju. Na početnom ekranu aplikacije se pojave trake sa dugmadima **Ažuriraj** (računar) i **Preuzmi** (telefon).
- **Starije verzije:** [uputstvo za ručno ažuriranje](docs/UPDATE-OLD.md#srpski)
- **Ručno, bilo kad:** na računaru `cd ~/daljinski && git pull && ./pc/install/install.sh`, a na telefonu preuzmi APK sa linka iznad i instaliraj ga preko starog
- **Uklanjanje:** `~/daljinski/pc/install/uninstall.sh --purge`, pa obriši aplikaciju sa telefona
</details>

---

## 🔒 Sigurnost

- Komande primaju samo **upareni** telefoni sa liste `allowed_devices` (uparivanje upiše tvoj telefon tamo automatski).
  Prazna lista ne pušta nikoga; da smije svaki upareni uređaj, mora se izričito uključiti `allow_all_paired = true`.
- **Wi‑Fi veza** (port 8766) je šifrovana (TLS). Telefon prvo mora biti uparen i spojen preko Bluetooth-a: tek tada
  dobije svoj ključ i otisak sertifikata računara. Bez ključa računar odbija vezu (i zatvara je ako se ne prijavi za 10 s),
  a prima samo adrese iz lokalne mreže. Ključ važi samo dok je telefon na listi `allowed_devices` i uparen: kad ga
  skloniš sa liste ili rasparis, gubi i Wi‑Fi pristup. Svi novi ključevi: obriši `~/.local/share/bt-remote/wifi/` i
  restartuj servis (telefoni ih preuzmu sami preko Bluetooth-a).
  Wi‑Fi se može isključiti u `~/.config/bt-remote/config.toml` (`[wifi] enabled = false`).
- **Terminal** daje telefonu pun pristup računaru kao tvoj korisnik (isto kao miš i tastatura). Svaki telefon vidi samo
  svoj terminal. Ko ga ne želi, isključi ga u `config.toml`: `disabled_modules = ["terminal"]`.
- **Ažuriranje sa telefona** preuzima izvorni kod najnovijeg izdanja samo sa GitHub-a ovog projekta i samo ako je
  novije od trenutnog, pa pokreće njegov `install.sh` (log: `~/.local/share/bt-remote/update.log`).
  Isključuje se sa `disabled_modules = ["update"]`.
- Servis radi kao tvoj korisnik, bez `sudo`.
- Chrome se pokreće sa posebnim profilom, pa tvoj obični Chrome ostaje netaknut.
- **Prijave iz aplikacije** pravi računar preko svog `gh` naloga. Bez `gh`-a ih aplikacija šalje sama, ključem
  ugrađenim u APK koji smije samo praviti issue-e u ovom repou (ključ nije u izvornom kodu).

---

## 🛠️ Za programere

```
pc/        PC servis (Python 3.12+, asyncio, BlueZ preko D-Bus-a, Chrome DevTools Protocol)
android/   Android aplikacija (Kotlin, Jetpack Compose)
docs/      PLAN.md: arhitektura, protokol, sve akcije
```

- Kako radi i protokol (JSON linije preko RFCOMM-a): [docs/PLAN.md](docs/PLAN.md)
- PC servis, testovi, alat za komandnu liniju i dodavanje modula: [pc/README.md](pc/README.md)
- Android build i dodavanje novog ekrana: [android/README.md](android/README.md)

Arhitektura je modularna: nova funkcija je jedan Python fajl u `pc/bt_remote/modules/` i jedan ekran u `android/.../features/`.
Telefon prikaže pločicu samo za module koje računar prijavi.
