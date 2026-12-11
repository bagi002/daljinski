# bt-remote: PC servis

Servis koji prima komande sa telefona preko Bluetooth-a (RFCOMM) i izvršava ih.
Arhitektura i protokol: [../docs/PLAN.md](../docs/PLAN.md).

## Instalacija (servis koji se sam pokreće)

```bash
./install/install.sh
```

Skripta napravi Python okruženje u `~/.local/share/bt-remote/venv`, config u
`~/.config/bt-remote/config.toml` (ako ne postoji) i korisnički systemd servis
`bt-remote` koji se pokreće pri prijavi na računar. Može se pokretati više puta
(tako se i ažurira), a postojeći config ne dira. Uklanjanje: `./install/uninstall.sh`
(`--purge` briše i config).

```bash
systemctl --user status bt-remote        # da li radi
journalctl --user -u bt-remote -f        # logovi uživo
systemctl --user restart bt-remote       # poslije izmjene config-a
```

Da servis radi odmah po paljenju računara, uključi automatsku prijavu:
*Settings → System → Users → Automatic Login*.

## Moduli

| Modul | Akcije | Napomena |
|-------|--------|----------|
| `system` | `hello`, `ping`, `wifi` | `wifi` daje podatke za Wi‑Fi vezu (ključ, otisak sertifikata), samo preko Bluetooth-a. |
| `power` | `shutdown [delay_s]`, `restart [delay_s]`, `cancel`, `status` | Odgovor stiže odmah, akcija ide nakon `power.delay_s` (1.5 s) ili nakon `delay_s` (tajmer, do 24 h, sa obavještenjem na ekranu i minut prije gašenja). Prije toga se pita logind da li je dozvoljeno. Događaj `power.timer` kad se tajmer promijeni. |
| `volume` | `get`, `set level`, `up step`, `down step`, `mute [muted]` | `wpctl` na podrazumijevanom izlazu. `up` ide najviše do 100% (do 150% ako je u Ubuntu-u uključeno „Pojačanje iznad 100%“) i uključuje zvuk ako je bio isključen. `get` vraća i `max` (100 ili 150). |
| `input` | `move dx dy`, `click [button] [double]`, `button button pressed`, `scroll [dy] [dx]`, `key key [repeat]`, `text text` | Miš i tastatura za cijeli računar preko GNOME-ovog `org.gnome.Mutter.RemoteDesktop` API-ja (bez root-a). Sesija se otvara pri prvom pokretu i zatvara poslije 60 s neaktivnosti. Znakovi van ASCII-ja (č, ć, š…) kucaju se kao Ctrl+Shift+U + hex (IBus). `move` i `scroll` se ne bilježe u log. |
| `terminal` | `open cols rows [sid cwd agent]`, `write data`, `resize cols rows`, `refresh`, `detach`, `close` (sve sa opc. `sid`) | Login ljuska u PTY-u (po jedna za svaki telefon), a uz nju i terminali AI agenata (`sid` po izboru, agent u tmux sesiji koja radi i kad se telefon odspoji). Ekran se iscrtava na računaru (`pyte`), a telefon dobija samo promijenjene redove u događaju `terminal.screen` (samo taj telefon). Kad se telefon odspoji, ljuska čeka 15 min. `close` gasi ljusku i sve pokrenuto iz nje. Šta se kuca ne bilježi se u log. |
| `projects` | `recent`, `list [path]`, `agents [path]`, `open_editor path [editor]` (`code`/`cursor`; `open_vscode path` je stari naziv), `close_agent agent path` | Projekti za Developer odjeljak: izbor foldera (samo unutar home-a), otvaranje u VS Code-u ili Cursor-u i AI agenti (Claude Code, Codex, Copilot, Cursor Agent) u njemu. Kad agent izađe sa greškom, poruka ostaje na ekranu do Enter-a. Agenta pokreće `terminal.open` sa `agent` i `cwd`. Treba `tmux`. |
| `chat` | `open`, `send`, `choose`, `key`, `commands`, `interrupt`, `stop`, `new`, `leave` (sve sa `agent path`) | Chat kao u VS Code-u (Claude Code, Codex), nakačen na agenta koji radi u tmux sesiji (isti kao u terminalu). Razgovor se čita iz zapisa samog agenta, poruke i /komande se otkucaju u terminal, a pitanja agenta (dozvole, meniji) čitaju se sa ekrana i odgovaraju strelicama + Enter. tmux radi kao zaseban systemd posao, pa restart servisa ne gasi agente. |
| `github` | `open [repo]`, `search query`, `mine`, `clone repo`, `clones`, `cancel id` | GitHub u Chrome-u na računaru, pretraga repozitorija (GitHub API; sa `gh` prijavom i privatni) i kloniranje na radnu površinu u pozadini (napredak događajem `github.clone`). Klonirani folder ide u nedavne projekte. |
| `update` | `check`, `install` | Najnovije izdanje sa GitHub-a (`[update] repo`, podrazumijevano `bagi002/daljinski`). `install` preuzme izvorni kod tog taga (samo ako je noviji), raspakuje ga u `~/.local/share/bt-remote/updates/` i pokrene njegov `pc/install/install.sh` kao zaseban `systemd-run --user` posao (jer skripta restartuje servis). Log: `~/.local/share/bt-remote/update.log`. |
| `feedback` | `report kind title description app_info app_log include_logs` | Prijava sa telefona (`bug`, `improvement`, `feature`) kao issue na GitHub-u preko `gh` (mora biti prijavljen: `gh auth login`). Uz logove servisa (`journalctl`), bez Bluetooth adresa, imena računara i korisnika. Bez `gh`: vraća link na formular, a prijavu čuva u `~/.local/share/bt-remote/reports/`. |
| `browser` | `open [url]`, `search query`, `type text`, `key key`, `back`, `close` | Chrome preko CDP-a, sa posebnim profilom (`~/.local/share/bt-remote/chrome-profile`). Pokreće se kao zaseban systemd servis `bt-remote-chrome-*`, pa preživi restart bt-remote-a. `type`/`key` idu u polje koje je u fokusu. |
| `youtube` | `open`, `search query [limit]`, `play id`, `toggle_pause`, `seek delta_s`, `seek_to position_s`, `fullscreen on`, `next`, `skip_ad`, `quality`, `set_quality quality`, `close`, `state` | Pretraga otvori stranicu sa rezultatima na računaru i pročita listu iz nje (`ytInitialData`), pa telefon dobije isto što je na ekranu; yt-dlp je rezerva. Kontrole preko `<video>` elementa. Dok traje reklama premotavanje vraća `not_ready`. Događaj `youtube.state` svake ~1 s dok je video otvoren i neko je spojen. |

## Razvoj

```bash
cd pc
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

.venv/bin/pytest                                  # testovi
.venv/bin/python -m bt_remote --dev-tcp           # servis: Bluetooth + TCP na 127.0.0.1:8765
.venv/bin/python -m bt_remote --dev-tcp --no-bluetooth   # samo TCP
```

U drugom terminalu (radi i bez venv-a, koristi samo standardnu biblioteku):

```bash
python3 tools/cli.py system.hello
python3 tools/cli.py system.ping
python3 tools/cli.py              # interaktivno: upisuješ npr. "system.ping"
```

Konfiguracija (nije obavezna): kopiraj `config.example.toml` u `~/.config/bt-remote/config.toml`.

## Test sa telefonom (bez naše aplikacije)

1. **Upari telefon i računar** (samo jednom): `bt-remote-pair --add-to-config` (iz venv-a)
   otvara prozor od 3 minute. Na telefonu u Bluetooth podešavanjima izaberi svoj računar
   i potvrdi. Računar prihvata sam, a telefon se upisuje u `allowed_devices`.
2. U `~/.config/bt-remote/config.toml` uključi `spp_compat = true` u sekciji `[bluetooth]`, pa
   restartuj servis (`systemctl --user restart bt-remote`).
3. Na telefon instaliraj **Serial Bluetooth Terminal** (Kai Morich, Play Store).
4. U njoj: *Settings → Send → Newline* = **LF**. Zatim *Devices → Bluetooth Classic* i tapni računar.
   Zahvaljujući `spp_compat`, UUID ne treba podešavati.
5. Spoji se i pošalji:
   ```
   {"v":1,"type":"req","id":1,"action":"system.ping","args":{}}
   ```
   Odgovor treba da bude:
   ```
   {"v":1,"type":"res","id":1,"ok":true,"data":{"pong":true}}
   ```

## Dodavanje modula

Novi fajl u `bt_remote/modules/`, na primjer `primjer.py`:

```python
from bt_remote.module import Module, action
from bt_remote.errors import BadArgs

class PrimjerModule(Module):
    name = "primjer"

    @action("pozdrav")
    async def pozdrav(self, ime: str, puta: int = 1) -> dict:
        if puta < 1:
            raise BadArgs("puta mora biti >= 1")
        return {"poruka": " ".join([f"zdravo {ime}"] * puta)}
```

Modul se sam pojavi u `system.hello`, a poziva se kao `primjer.pozdrav`.
Argumenti se provjeravaju po potpisu funkcije, a greške su u `bt_remote/errors.py`
(`BadArgs`, `NotReady`, `ActionFailed`). Događaje modul šalje sa `self.ctx.emit("primjer.nesto", {...})`.

## Rješavanje problema

- **`bluetoothd trenutno nije dostupan`**: `systemctl status bluetooth`. Servis se sam registruje kad bluetoothd krene.
- **Telefon ne nalazi servis**: `bluetoothctl show | grep 5f1b6c2e` mora prikazati naš UUID dok servis radi.
- **`odbijena veza ... nije u allowed_devices`**: dodaj adresu telefona (`bluetoothctl devices Paired`) u config.
- **`sistem ne dozvoljava gašenje bez lozinke`**: logind traži autentifikaciju, npr. jer je
  prijavljen još neki korisnik. Provjera:
  `busctl --system call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager CanPowerOff`
  mora vratiti `"yes"`.
- **`komanda 'wpctl' nije instalirana`**: zvuk ne ide preko PipeWire-a (`sudo apt install wireplumber`).
- **Chrome se ne otvara**: `journalctl --user -u 'bt-remote-chrome-*'`. Provjeri da port 9222
  nije zauzet (`ss -ltn | grep 9222`), ili promijeni `chrome.debug_port`.
- **Želim biti prijavljen na Google/YouTube u Chrome-u daljinskog**: to je poseban profil;
  prijavi se jednom u prozoru koji otvori daljinski i prijava ostaje zapamćena.
- **YouTube pretraga ne radi** (`YouTube pretraga nije uspjela`): obično zastario yt-dlp. Pokreni
  ponovo `./install/install.sh`, jer on ažurira yt-dlp.
