# Pravila za rad na projektu RCLin

Projekat: Android aplikacija **RCLin** (`android/`) i servis `bt-remote` na računaru (`pc/`).
GitHub: `bagi002/daljinski`. Korisnik piše srpski/bosanski (latinica, ijekavica), odgovaraj isto.

## Prijave sa telefona (GitHub issues)

Iz aplikacije (Podešavanja → Prijava i prijedlozi) stižu issue-i sa oznakom `from-app` i jednom od oznaka
`bug`, `improvement`, `feature`, u naslovu `[Bug]`, `[Poboljšanje]` ili `[Nova funkcija]`. Uz njih su često
logovi telefona i servisa (u `<details>` blokovima).

Na početku rada, i obavezno prije svake nove verzije, pregledaj otvorene prijave:

```bash
gh issue list --repo bagi002/daljinski --state open --label from-app
gh issue view <broj> --repo bagi002/daljinski --comments
```

### Bug

1. Sam provjeri da li je stvarno bug: pročitaj opis i logove, pronađi uzrok u kodu, po mogućnosti ga ponovi
   (test, lokalni servis).
2. Ako jeste: dodaj oznaku `confirmed` i komentar sa uzrokom (`gh issue edit <br> --add-label confirmed`,
   `gh issue comment <br> --body ...`).
3. Ako nije bug (radi kako treba, greška korisnika, duplikat): komentar sa objašnjenjem, pa zatvori.
4. **Prije objave svake nove verzije ispravi sve otvorene potvrđene bugove** (`--label confirmed`). Commit
   poruka ima `Fixes #<broj>`, pa se issue zatvori sam kad kod stigne na GitHub.

### Poboljšanje (improvement)

1. Sam procijeni da li je stvarno dobro: korist za korisnika, rizik, uklapa li se u aplikaciju.
2. **Ako si siguran da je dobro:** uradi ga (u sljedećoj verziji), commit sa `Fixes #<broj>`.
3. **Ako nisi siguran:** dodaj oznaku `needs-review` i komentar sa svojom analizom: šta tačno traži, prednosti,
   mane i rizici, kako bi se uradilo (koji fajlovi), procjena posla, tvoja preporuka. Ne radi ga dok korisnik ne odluči.

### Nova funkcija (feature)

Svaku novu funkciju koju korisnik još nije pregledao: dopuni issue komentarom sa analizom (kao za poboljšanje:
šta traži, kako bi se uradilo, posao, rizici, preporuka) i dodaj oznaku `needs-review`. Radi je tek kad je
korisnik odobri.

Kad korisnik odluči o `needs-review` issue-u (odobri ili odbije), skini tu oznaku.

## Verzije i objava

- Svaku novu verziju odmah objavi na GitHub-u, ne čekaj potvrdu. Verzija je uvijek ista na tri mjesta:
  `android/app/build.gradle.kts` (`versionCode` +1, `versionName`), `pc/bt_remote/__init__.py`, `pc/pyproject.toml`.
- Objava: commit, pa `scripts/release.sh "Šta je novo (markdown)"`. Skripta napravi APK i stavi ga na lokalnu
  mrežu, pošalje kod, napravi izdanje sa `RCLin.apk` i obriše privremena izdanja: `x.y.0` ostaju zauvijek, a
  zakrpe `x.y.z` (z > 0) se brišu čim izađe novija `x.(y+1).0`. Tagovi ostaju (uputstvo za stare verzije
  koristi `v0.10.0`).
- Ključ za prijave (`~/.config/rclin/report-token`: fine-grained token, samo Issues read/write na
  `bagi002/daljinski`) se ugrađuje u APK ako postoji; bez njega prijave bez `gh`-a idu preko formulara.
  Korisnik ga dodaje sam (issue sa oznakom `owner-task`). Ključ nikad ne ide u git ni u poruke.
- Prije objave: svi testovi prolaze (`cd pc && .venv/bin/python -m pytest -q`;
  `cd android && JAVA_HOME=/snap/android-studio/current/jbr ./gradlew testDebugUnitTest`) i nema otvorenih
  potvrđenih bugova (vidi gore).
- Servis na ovom računaru: `~/.local/share/bt-remote/venv/bin/pip install -q ./pc && systemctl --user restart bt-remote`.
  Nikad ne testiraj stvarno gašenje ili restart računara.
