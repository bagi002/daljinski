# 📱 RCLin

🇬🇧 **English** · 🇷🇸 [Srpski](README.sr.md)

> ⬆️ **Running a version older than 0.10.0** (the app is still called "Daljinski")? It can't update itself:
> **[update it manually to 0.10.0, once](docs/UPDATE-OLD.md#english)**. After that, updates are automatic.

**Control your Ubuntu computer from your Android phone.** The phone talks directly to the computer: over your home Wi‑Fi
when it's available (faster, e.g. for the mouse) and over Bluetooth when it isn't. No account or server needed, and it works without Wi‑Fi too.

Perfect for a computer hooked up to a TV: lean back on the couch, find a video on your phone, and it plays full screen on the computer.

| | What it does |
|---|---|
| ▶️ **YouTube** | Search from the phone (the same list as on the computer's screen) or paste a YouTube link, full-screen playback, pause, seek, slider, **next video**, **skip ad**, **choose quality** |
| 🔊 **Sound** | Louder, quieter, mute, slider. Up to 150% if "Over-Amplification" is enabled in Ubuntu. The phone's volume buttons change the computer's volume (can be turned off). |
| 🖱️ **Mouse & keyboard** | The phone as a touchpad (click, two-finger right click, two-finger scroll, drag) and a keyboard for any program, with accented letters and shortcuts (Ctrl+C, Alt+Tab, Super…) |
| 💻 **Terminal** | The computer's terminal on your phone: bash with colors, typing from the phone's keyboard, a key bar with Ctrl, Esc, Tab, arrows and ^C. vim, htop and nano work too. Scrollback. If the connection drops, the terminal waits for you for 15 minutes. |
| 🤖 **Projects** | Pick a folder on the computer, open it in VS Code or Cursor, and drive Claude Code, Codex, GitHub Copilot or Cursor Agent from the phone, each in its own terminal. Claude Code and Codex also have a chat view like in VS Code, attached to the same session as the terminal: messages, tool cards, answers to the agent's questions and /command suggestions. The agent keeps working while you're away; come back and continue. Needs `tmux`. |
| 🐙 **GitHub** | Open GitHub in the computer's browser, search repositories (or list your own) and clone one to the computer's desktop with one tap, then open it in VS Code or in Projects. |
| 🌐 **Browser** | Open Chrome, search Google, type into fields on the page from the phone's keyboard, Enter, Delete, Tab, back |
| ⏻ **Power** | Shut down or restart the computer, or **shut down later** (15 min, 30 min, 1 h… or any time you like), with a countdown and a cancel button |

The app connects by itself as soon as you open it, and reconnects on its own when the computer becomes reachable again.
When a new version comes out on GitHub, the app tells you and offers a **Download** button (for itself) and an **Update** button
(for the service on the computer), so there's nothing to do by hand.

In **Settings** (the gear at the top right) you pick a light or dark theme, the language (English or Serbian),
whether the phone's volume buttons control the computer, and you can check for a new version manually.
There you can also **report a bug or suggest an improvement or a new feature**: it becomes an issue on this
GitHub project, with the phone's and the computer's logs if you want (the computer needs `gh auth login` once).

---

## 🚀 Installation (about 5 minutes)

### What you need

- **Computer:** Ubuntu **24.04 or newer** with Bluetooth (built-in or a USB adapter) and [Google Chrome](https://www.google.com/chrome/)
- **Phone:** Android **8.0 or newer**

### 1. Computer

Open a terminal (`Ctrl+Alt+T`) and paste:

```bash
sudo apt install -y git python3-venv
git clone https://github.com/bagi002/daljinski.git ~/daljinski
~/daljinski/pc/install/install.sh
```

At the end the script asks **"Upariti telefon sada?"** ("Pair a phone now?"). Press Enter, then on the phone:

1. *Settings → Bluetooth → Pair new device*
2. Pick your computer and confirm the code

The computer accepts the pairing by itself and remembers your phone as the only one allowed to control it.

> 💡 The service starts by itself every time you log in. If you want it running right after power-on (without typing
> a password), turn on *Settings → System → Users → Automatic Login*.

### 2. Phone

1. On the phone, open **[RCLin.apk](https://github.com/bagi002/daljinski/releases/latest/download/RCLin.apk)** and download it.
2. Open the downloaded file and install it. The phone will ask whether to allow installing from the browser: allow it.
3. Open **RCLin** and allow Bluetooth. The app finds the computer running RCLin and connects (if there are several, you pick one).

Done! 🎉

---

## ❓ FAQ and troubleshooting

<details>
<summary><b>My computer doesn't show up in the app's list</b></summary>

The list shows only paired devices. Pair the phone again:

```bash
~/.local/share/bt-remote/venv/bin/bt-remote-pair --add-to-config
systemctl --user restart bt-remote
```
</details>

<details>
<summary><b>The app keeps waiting for the computer</b></summary>

Check that the service is running:

```bash
systemctl --user status bt-remote
journalctl --user -u bt-remote -n 30
```

If the log says `odbijena veza ... nije u allowed_devices` (connection refused, not in allowed_devices), the phone isn't
on the allowed list. Pair it again (see above) or add its address to `allowed_devices` in `~/.config/bt-remote/config.toml`
(see addresses with `bluetoothctl devices Paired`), then `systemctl --user restart bt-remote`.
</details>

<details>
<summary><b>The phone was already paired with the computer before</b></summary>

Then you don't need to pair again: when the script asks "Upariti telefon sada?", answer `n`. The script lists the
paired devices and asks which phone may control the computer; type its number.
</details>

<details>
<summary><b>Shutting down says the system doesn't allow it without a password</b></summary>

Ubuntu asks for a password to shut down when another user is logged in on the computer. Log the other user out.
</details>

<details>
<summary><b>YouTube search or controls stop working</b></summary>

YouTube changes its page from time to time. Update RCLin (from the app, or by hand):

```bash
cd ~/daljinski && git pull && ./pc/install/install.sh
```
</details>

<details>
<summary><b>Mouse and keyboard don't work</b></summary>

They work only in the GNOME desktop (the default on Ubuntu). While you use them, GNOME may show a remote-control icon
in the top bar; it disappears a minute after the last movement. If accented letters don't come out, check that IBus is
enabled: *Settings → Keyboard* (on by default on Ubuntu).
</details>

<details>
<summary><b>I want to be signed in to my YouTube/Google account</b></summary>

RCLin uses a separate Chrome profile, so it isn't signed in at first. On the app's YouTube screen tap **Sign in**:
Google sign-in opens on the computer, and you type your e-mail and password from the phone. You only do it once;
it stays signed in. (You can also sign in directly in the Chrome window that RCLin opens.)
</details>

<details>
<summary><b>The app says "Connected over Bluetooth" even though I'm on Wi‑Fi</b></summary>

The phone and the computer must be on the same network (same router). The app tries to switch to Wi‑Fi every 15 seconds.
If you have a firewall enabled (`sudo ufw status`), open the port: `sudo ufw allow 8766/tcp`.
Guest networks and some public Wi‑Fi networks don't let devices see each other, so it stays on Bluetooth there.
</details>

<details>
<summary><b>The mouse stutters now and then</b></summary>

The usual cause is power saving on the computer's Wi‑Fi card: the card "dozes" and holds packets for up to a few hundred
milliseconds (check: `iw dev`, then `iw dev <name> get power_save`). Turn it off for your Wi‑Fi network:

```bash
nmcli connection modify "$(nmcli -g GENERAL.CONNECTION device show "$(nmcli -g DEVICE,TYPE device | grep ':wifi$' | cut -d: -f1 | head -1)")" 802-11-wireless.powersave 2
nmcli device reapply "$(nmcli -g DEVICE,TYPE device | grep ':wifi$' | cut -d: -f1 | head -1)"
```

A computer on a cable doesn't have this problem. On the phone, the app turns off Wi‑Fi power saving by itself while it's open.
</details>

<details>
<summary><b>Why doesn't the phone's audio play on the computer?</b></summary>

That's on purpose. When the phone connects for the remote, Android would otherwise also send music and calls to the
computer's speakers. So the installer stops the computer from acting as a Bluetooth speaker for phones. Speakers and
headphones connected *to* the computer keep working normally. If you want the old behavior back, delete
`~/.config/wireplumber/wireplumber.conf.d/51-daljinski-bez-zvuka-sa-telefona.conf` and run `systemctl --user restart wireplumber`.
</details>

<details>
<summary><b>How do I update or remove RCLin?</b></summary>

- **Automatically (version 0.10.0 and newer):** the computer checks GitHub every 5 minutes and tells the phone when there's a new version, for both the computer and the app. Bars with **Update** (computer) and **Download** (phone) buttons appear on the app's home screen.
- **Older versions:** [manual update guide](docs/UPDATE-OLD.md#english)
- **By hand, any time:** on the computer `cd ~/daljinski && git pull && ./pc/install/install.sh`; on the phone, download the APK from the link above and install it over the old one
- **Removing:** `~/daljinski/pc/install/uninstall.sh --purge`, then uninstall the app from the phone
</details>

---

## 🔒 Security

- Commands are accepted only from **paired** phones on the `allowed_devices` list (pairing adds your phone there automatically).
  An empty list lets nobody in; to allow every paired device, `allow_all_paired = true` must be set explicitly.
- **The Wi‑Fi connection** (port 8766) is encrypted (TLS). The phone must first be paired and connected over Bluetooth:
  only then does it get its key and the computer's certificate fingerprint. Without the key the computer refuses the
  connection (and closes it if the phone doesn't log in within 10 s), and it accepts only local network addresses. The key
  is valid only while the phone is on `allowed_devices` and paired: remove it from the list or unpair it and it loses
  Wi‑Fi access too. To issue all-new keys, delete `~/.local/share/bt-remote/wifi/` and restart the service (phones fetch
  new ones over Bluetooth by themselves). Wi‑Fi can be turned off in `~/.config/bt-remote/config.toml` (`[wifi] enabled = false`).
- **The terminal** gives the phone full access to the computer as your user (just like the mouse and keyboard). Each phone
  sees only its own terminal. If you don't want it, disable it in `config.toml`: `disabled_modules = ["terminal"]`.
- **Updating from the phone** downloads the source of the latest release only from this project's GitHub and only if it's
  newer than the current one, then runs its `install.sh` (log: `~/.local/share/bt-remote/update.log`).
  Disable it with `disabled_modules = ["update"]`.
- The service runs as your user, without `sudo`.
- Chrome runs with a separate profile, so your regular Chrome stays untouched.
- **Reports from the app** are created by the computer's `gh` login. Without `gh`, the app sends them itself with a
  key built into the APK that can only create issues in this repository (not stored in the source code).

---

## 🛠️ For developers

```
pc/        PC service (Python 3.12+, asyncio, BlueZ over D-Bus, Chrome DevTools Protocol)
android/   Android app (Kotlin, Jetpack Compose)
docs/      PLAN.md: architecture, protocol, all actions
```

- How it works and the protocol (JSON lines over RFCOMM): [docs/PLAN.md](docs/PLAN.md)
- PC service, tests, command-line tool and adding modules: [pc/README.md](pc/README.md)
- Android build and adding a new screen: [android/README.md](android/README.md)

The developer docs are in Serbian. The architecture is modular: a new feature is one Python file in
`pc/bt_remote/modules/` and one screen in `android/.../features/`. The phone shows a tile only for modules the computer reports.
