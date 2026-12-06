# Updating from an old version · Ažuriranje sa stare verzije

🇬🇧 [English](#english) · 🇷🇸 [Srpski](#srpski)

---

## English

Automatic updates work from **version 0.10.0** on: the computer checks GitHub every 5 minutes and the app shows
**Update** and **Download** buttons. Older versions (the app was then called **"Daljinski"**) can't update
themselves to RCLin, so update **once by hand**. It takes about 2 minutes.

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
cd ~/daljinski && git pull && ./pc/install/install.sh
```

If it asks "Upariti telefon sada?" ("Pair a phone now?"), answer `n`: the phone is already paired.
Your settings and pairing stay as they are.

### 2. Phone

1. On the phone, open **[RCLin.apk](https://github.com/bagi002/daljinski/releases/latest/download/RCLin.apk)** and download it.
2. Open the downloaded file and tap **Update**. It installs over the old "Daljinski" app: it's the same app
   under a new name, and settings and the connection to the computer are kept.
3. Open **RCLin**. The old "Daljinski" icon is gone; RCLin is the same app.

### That's it

From now on the computer tells the phone about new versions. When a bar appears on the app's home screen, tap
**Update** for the computer and **Download** for the phone.

> If Android says "App not installed", uninstall the old app and install RCLin.apk again. The phone stays paired
> with the computer; just open RCLin and it connects.

---

## Srpski

Ažuriranje samo od sebe radi od **verzije 0.10.0**: računar svakih 5 minuta provjeri GitHub, a aplikacija pokaže
dugmad **Ažuriraj** i **Preuzmi**. Starije verzije (aplikacija se tada zvala **„Daljinski“**) ne mogu same preći
na RCLin, pa ih ažuriraj **jednom ručno**. Traje oko 2 minuta.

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
cd ~/daljinski && git pull && ./pc/install/install.sh
```

Ako te pita „Upariti telefon sada?“, odgovori `n`: telefon je već uparen.
Podešavanja i uparivanje ostaju kakvi jesu.

### 2. Telefon

1. Na telefonu otvori **[RCLin.apk](https://github.com/bagi002/daljinski/releases/latest/download/RCLin.apk)** i preuzmi ga.
2. Otvori preuzeti fajl i pritisni **Ažuriraj**. Instalira se preko stare aplikacije „Daljinski“: to je ista
   aplikacija pod novim imenom, a podešavanja i veza sa računarom ostaju.
3. Otvori **RCLin**. Stare ikonice „Daljinski“ više nema; RCLin je ista aplikacija.

### To je to

Od sada računar sam javlja telefonu za nove verzije. Kad se na početnom ekranu aplikacije pojavi traka, pritisni
**Ažuriraj** za računar i **Preuzmi** za telefon.

> Ako Android kaže „Aplikacija nije instalirana“, obriši staru aplikaciju i ponovo instaliraj RCLin.apk. Telefon
> ostaje uparen sa računarom; samo otvori RCLin i spojiće se.
