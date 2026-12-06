# Updating from an old version · Ažuriranje sa stare verzije

🇬🇧 [English](#english) · 🇷🇸 [Srpski](#srpski)

---

## English

Automatic updates work from **version 0.10.0** on: the computer checks GitHub every 5 minutes and the app shows
**Update** and **Download** buttons. Older versions (the app was then called **"Daljinski"**) can't update
themselves, so update them **once by hand to version 0.10.0**. It takes about 2 minutes. After that, 0.10.0
updates itself to every newer version.

### Which version do I have?

- **Phone:** Android *Settings → Apps → Daljinski* (or *RCLin*); the version is at the bottom of the app info page.
  From 0.10.0 on, it's also in the app: *⚙ Settings → Updates*.
- **Computer:** in a terminal run
  ```bash
  ~/.local/share/bt-remote/venv/bin/bt-remote --version
  ```

If either one is **older than 0.10.0**, do the steps below.

### 1. Computer

Open a terminal (`Ctrl+Alt+T`) and paste:

```bash
cd ~/daljinski && git fetch --tags && git checkout -q v0.10.0 && ./pc/install/install.sh; git checkout -q main
```

This installs exactly version 0.10.0. If it asks "Upariti telefon sada?" ("Pair a phone now?"), answer `n`:
the phone is already paired. Your settings and pairing stay as they are.

### 2. Phone

1. On the phone, open **[RCLin.apk version 0.10.0](https://github.com/bagi002/daljinski/releases/download/v0.10.0/RCLin.apk)** and download it.
2. Open the downloaded file and tap **Update**. It installs over the old "Daljinski" app: it's the same app
   under a new name, and settings and the connection to the computer are kept.
3. Open **RCLin**. The old "Daljinski" icon is gone; RCLin is the same app.

### That's it: the rest is automatic

Both the phone and the computer are now on 0.10.0. Within 5 minutes the computer checks GitHub and tells the phone
if there's anything newer. Bars appear on the app's home screen: tap **Update** for the computer and **Download**
for the phone, and you're on the latest version. From then on it works like that for every new version.

> If Android says "App not installed", uninstall the old app and install RCLin.apk again. The phone stays paired
> with the computer; just open RCLin and it connects.

---

## Srpski

Ažuriranje samo od sebe radi od **verzije 0.10.0**: računar svakih 5 minuta provjeri GitHub, a aplikacija pokaže
dugmad **Ažuriraj** i **Preuzmi**. Starije verzije (aplikacija se tada zvala **„Daljinski“**) ne mogu se same
ažurirati, pa ih **jednom ručno ažuriraj na verziju 0.10.0**. Traje oko 2 minuta. Poslije toga se 0.10.0 sama
ažurira na svaku noviju verziju.

### Koju verziju imam?

- **Telefon:** Android *Podešavanja → Aplikacije → Daljinski* (ili *RCLin*); verzija piše na dnu stranice sa podacima o aplikaciji.
  Od 0.10.0 piše i u samoj aplikaciji: *⚙ Podešavanja → Ažuriranja*.
- **Računar:** u terminalu pokreni
  ```bash
  ~/.local/share/bt-remote/venv/bin/bt-remote --version
  ```

Ako je bilo šta od toga **starije od 0.10.0**, uradi korake ispod.

### 1. Računar

Otvori Terminal (`Ctrl+Alt+T`) i nalijepi:

```bash
cd ~/daljinski && git fetch --tags && git checkout -q v0.10.0 && ./pc/install/install.sh; git checkout -q main
```

Ovo instalira tačno verziju 0.10.0. Ako te pita „Upariti telefon sada?“, odgovori `n`: telefon je već uparen.
Podešavanja i uparivanje ostaju kakvi jesu.

### 2. Telefon

1. Na telefonu otvori **[RCLin.apk verzija 0.10.0](https://github.com/bagi002/daljinski/releases/download/v0.10.0/RCLin.apk)** i preuzmi ga.
2. Otvori preuzeti fajl i pritisni **Ažuriraj**. Instalira se preko stare aplikacije „Daljinski“: to je ista
   aplikacija pod novim imenom, a podešavanja i veza sa računarom ostaju.
3. Otvori **RCLin**. Stare ikonice „Daljinski“ više nema; RCLin je ista aplikacija.

### To je to: ostalo ide samo

Telefon i računar su sada na 0.10.0. U roku od 5 minuta računar provjeri GitHub i javi telefonu ako ima nešto
novije. Na početnom ekranu aplikacije se pojave trake: pritisni **Ažuriraj** za računar i **Preuzmi** za telefon
i imaš najnoviju verziju. Od tada tako ide za svaku novu verziju.

> Ako Android kaže „Aplikacija nije instalirana“, obriši staru aplikaciju i ponovo instaliraj RCLin.apk. Telefon
> ostaje uparen sa računarom; samo otvori RCLin i spojiće se.
