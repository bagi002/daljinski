"""Modul terminal: ljuska (bash) na računaru kojom se upravlja sa telefona.

Ljuska radi u pseudo-terminalu (PTY). Izlaz se ovdje „iscrtava“ (pyte, emulator
terminala), pa telefon dobija gotove redove ekrana sa bojama i samo ih prikazuje:
događaj "terminal.screen" ide samo telefonu koji je otvorio terminal i nosi samo
promijenjene redove.

Svaki telefon ima svoj terminal. Kad se telefon odspoji, ljuska ostaje živa
DETACH_KEEP_S sekundi, pa se pri ponovnom spajanju nastavlja tamo gdje je stao.
Isključuje se kao i svaki modul: disabled_modules = ["terminal"] u config.toml.
"""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import os
import pwd
import re
import signal
import struct
import termios
from typing import Any

import pyte
import pyte.modes

from ..context import current_device
from ..errors import ActionFailed, BadArgs, NotReady
from ..module import Module, action
from ..proc import run

MIN_COLS, MAX_COLS = 20, 300
MIN_ROWS, MAX_ROWS = 5, 200
MAX_WRITE = 8192
FLUSH_DELAY_S = 0.03  # skuplja izlaz ovoliko prije slanja (manje poruka, glatkije)
DETACH_KEEP_S = 15 * 60
HISTORY_LINES = 1000

DECCKM = 1 << 5  # strelice u „aplikacijskom“ režimu (vim, less...)
_ALT_SCREEN_MODES = {47 << 5, 1047 << 5, 1049 << 5}

# Boje 0-15 (Tango, kao GNOME Terminal); pyte ih daje po imenu.
_NAMED = {
    "black": "000000", "red": "cc0000", "green": "4e9a06", "brown": "c4a000",
    "blue": "3465a4", "magenta": "75507b", "cyan": "06989a", "white": "d3d7cf",
    "brightblack": "555753", "brightred": "ef2929", "brightgreen": "8ae234",
    "brightbrown": "fce94f", "brightblue": "729fcf", "brightmagenta": "ad7fa8",
    "bfightmagenta": "ad7fa8", "brightcyan": "34e2e2", "brightwhite": "eeeeec",
}

BOLD, ITALIC, UNDERLINE, REVERSE = 1, 2, 4, 8


def _color(value: str) -> str:
    """'default' -> '', ime -> hex, hex ostaje (bez #)."""
    if value == "default":
        return ""
    if value in _NAMED:
        return _NAMED[value]
    if len(value) == 6:
        try:
            int(value, 16)
            return value.lower()
        except ValueError:
            pass
    return ""


def line_runs(line: dict[int, Any], cols: int, default: Any) -> list[list[Any]]:
    """Red ekrana -> [[tekst, fg, bg, flags], ...] (susjedna slova istog stila spojena)."""
    runs: list[list[Any]] = []
    for x in range(cols):
        ch = line.get(x, default)
        flags = (
            (BOLD if ch.bold else 0)
            | (ITALIC if ch.italics else 0)
            | (UNDERLINE if ch.underscore else 0)
            | (REVERSE if ch.reverse else 0)
        )
        style = (_color(ch.fg), _color(ch.bg), flags)
        if runs and (runs[-1][1], runs[-1][2], runs[-1][3]) == style:
            runs[-1][0] += ch.data
        else:
            runs.append([ch.data, *style])
    # prazan kraj reda bez stila ne treba slati
    if runs and runs[-1][1:] == ["", "", 0]:
        runs[-1][0] = runs[-1][0].rstrip(" ")
        if not runs[-1][0]:
            runs.pop()
    return runs


class TermScreen(pyte.Screen):
    """pyte ekran sa: odgovorima programu (npr. položaj kursora), redovima koji odu sa
    vrha ekrana (historija za skrolovanje na telefonu) i alternativnim ekranom (vim, htop)."""

    def __init__(self, cols: int, rows: int, reply):
        self._reply = reply
        self.scrolled_off: list[dict[int, Any]] = []
        self._saved_main: tuple[dict[int, dict[int, Any]], int, int] | None = None
        super().__init__(cols, rows)

    def write_process_input(self, data: str) -> None:
        self._reply(data)

    def index(self) -> None:
        top, bottom = self.margins or pyte.screens.Margins(0, self.lines - 1)
        if self.cursor.y == bottom and top == 0 and self._saved_main is None:
            self.scrolled_off.append(dict(self.buffer[0]))
            if len(self.scrolled_off) > HISTORY_LINES:
                del self.scrolled_off[: -HISTORY_LINES]
        super().index()

    @property
    def alternate(self) -> bool:
        return self._saved_main is not None

    def set_mode(self, *modes: int, **kwargs: Any) -> None:
        if kwargs.get("private") and any((m << 5) in _ALT_SCREEN_MODES for m in modes) and self._saved_main is None:
            self._saved_main = (
                {y: dict(line) for y, line in self.buffer.items()},
                self.cursor.x,
                self.cursor.y,
            )
            self.erase_in_display(2)
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes: int, **kwargs: Any) -> None:
        if kwargs.get("private") and any((m << 5) in _ALT_SCREEN_MODES for m in modes) and self._saved_main:
            saved, x, y = self._saved_main
            self._saved_main = None
            self.buffer.clear()
            for row, line in saved.items():
                if row < self.lines:
                    self.buffer[row].update(line)
            self.cursor.x, self.cursor.y = min(x, self.columns - 1), min(y, self.lines - 1)
            self.dirty.update(range(self.lines))
        super().reset_mode(*modes, **kwargs)


def session_pids(sid: int) -> list[int]:
    """Svi procesi u sesiji ljuske (i oni pokrenuti u pozadini sa &)."""
    pids = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "rb") as f:
                stat = f.read()
        except OSError:
            continue
        # polja poslije "(ime)": stanje, ppid, pgrp, session
        fields = stat[stat.rfind(b")") + 2 :].split()
        if len(fields) > 3 and int(fields[3]) == sid:
            pids.append(int(name))
    return pids


def _signal_session(sid: int, sig: int) -> bool:
    """Šalje signal svim procesima sesije. False ako ih više nema."""
    pids = session_pids(sid)
    for pid in pids:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass
    return bool(pids)


def _alive(pid: int) -> bool:
    """Proces postoji i nije zombi (zombi samo čeka da ga roditelj pokupi)."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            stat = f.read()
    except OSError:
        return False
    return stat[stat.rfind(b")") + 2 : stat.rfind(b")") + 3] != b"Z"


def _set_winsize(fd: int, cols: int, rows: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def _check_size(cols: int, rows: int) -> None:
    if not MIN_COLS <= cols <= MAX_COLS or not MIN_ROWS <= rows <= MAX_ROWS:
        raise BadArgs(f"veličina mora biti {MIN_COLS}-{MAX_COLS} kolona i {MIN_ROWS}-{MAX_ROWS} redova")


class Terminal:
    """Jedna ljuska u PTY-u i njen ekran."""

    def __init__(self, module: TerminalModule, device: str, cols: int, rows: int, sid: str = "shell", tmux: str | None = None):
        self.module = module
        self.device = device
        self.sid = sid
        # Agent radi u tmux sesiji: preživi odlazak telefona i gašenje ovog PTY-a.
        self.tmux = tmux
        self.screen = TermScreen(cols, rows, self.write)
        self.stream = pyte.ByteStream(self.screen)
        self.proc: asyncio.subprocess.Process | None = None
        self.master = -1
        self.alive = False
        self.seq = 0
        self._full = True
        self._flush: asyncio.TimerHandle | None = None
        self._pending_out = b""
        self._detach_timer: asyncio.TimerHandle | None = None
        self.hidden = False  # telefon je spojen, ali ne gleda ovaj terminal
        self._wait_task: asyncio.Task[None] | None = None

    async def start(self, shell: list[str], cwd: str, env: dict[str, str]) -> None:
        master, slave = os.openpty()
        try:
            _set_winsize(slave, self.screen.columns, self.screen.lines)
            # setsid -c: ljuska dobija svoju sesiju i ovaj PTY kao kontrolni terminal
            # (Ctrl+C, Ctrl+Z i poslovi u pozadini rade kao u pravom terminalu).
            self.proc = await asyncio.create_subprocess_exec(
                "setsid", "-c", *shell, stdin=slave, stdout=slave, stderr=slave, cwd=cwd, env=env,
            )
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        self.master = master
        self.alive = True
        loop = asyncio.get_running_loop()
        loop.add_reader(master, self._on_output)
        self._wait_task = asyncio.create_task(self._wait())

    # --- izlaz ljuske -> ekran -> telefon ---

    def _on_output(self) -> None:
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return
        except OSError:  # EIO: ljuska je zatvorila terminal
            data = b""
        if not data:
            self._stop_reading()
            return
        self.stream.feed(data)
        self._schedule_flush()

    def _stop_reading(self) -> None:
        if self.master >= 0:
            try:
                asyncio.get_running_loop().remove_reader(self.master)
                asyncio.get_running_loop().remove_writer(self.master)
            except RuntimeError:
                pass

    async def _wait(self) -> None:
        assert self.proc is not None
        await self.proc.wait()
        # pokupi zadnji izlaz koji je možda ostao u PTY-u
        while self.master >= 0:
            try:
                data = os.read(self.master, 65536)
            except OSError:
                break
            if not data:
                break
            self.stream.feed(data)
        self.alive = False
        self._close_fd()
        self.module.log.info("terminal se zatvorio (%s, izlaz %s)", self.device, self.proc.returncode)
        self._full = True
        self.flush()

    def _schedule_flush(self) -> None:
        if self._flush is None:
            self._flush = asyncio.get_running_loop().call_later(FLUSH_DELAY_S, self.flush)

    def request_full(self) -> None:
        self._full = True
        self._schedule_flush()

    def snapshot(self) -> dict[str, Any]:
        """Promjene od zadnjeg slanja (ili cijeli ekran), za događaj terminal.screen."""
        s = self.screen
        full = self._full
        rows = range(s.lines) if full else sorted(y for y in s.dirty if y < s.lines)
        self.seq += 1
        data = {
            "seq": self.seq,
            "full": full,
            "cols": s.columns,
            "rows": s.lines,
            "lines": [[y, line_runs(s.buffer[y], s.columns, s.default_char)] for y in rows],
            "history": [line_runs(line, s.columns, s.default_char) for line in s.scrolled_off],
            "cursor": [s.cursor.x, s.cursor.y],
            "cursor_visible": not s.cursor.hidden and self.alive,
            "app_cursor": DECCKM in s.mode,
            "alternate": s.alternate,
            "title": s.title,
            "alive": self.alive,
        }
        s.dirty.clear()
        s.scrolled_off.clear()
        self._full = False
        return data

    def flush(self) -> None:
        self._flush = None
        if self._detach_timer is not None or self.hidden:
            return  # niko ne gleda; pri ponovnom spajanju ide cijeli ekran
        data = self.snapshot()
        data["sid"] = self.sid
        if not self.module.ctx.emit_to(self.device, "terminal.screen", data):
            # događaj nije stigao u red (telefon ne stiže čitati): sljedeći put cijeli ekran
            self._full = True

    # --- telefon -> ljuska ---

    def write(self, text: str) -> None:
        if not self.alive:
            return
        self._pending_out += text.encode("utf-8", "replace")
        self._drain()

    def _drain(self) -> None:
        loop = asyncio.get_running_loop()
        while self._pending_out and self.master >= 0:
            try:
                n = os.write(self.master, self._pending_out)
            except BlockingIOError:
                loop.add_writer(self.master, self._drain)
                return
            except OSError:
                self._pending_out = b""
                return
            self._pending_out = self._pending_out[n:]
        if self.master >= 0:
            loop.remove_writer(self.master)

    def resize(self, cols: int, rows: int) -> None:
        if (cols, rows) == (self.screen.columns, self.screen.lines):
            return
        self.screen.resize(rows, cols)
        if self.master >= 0:
            _set_winsize(self.master, cols, rows)  # kernel šalje SIGWINCH ljusci
        self.request_full()

    # --- odspajanje i gašenje ---

    def detach(self) -> None:
        if self._detach_timer is None:
            self._detach_timer = asyncio.get_running_loop().call_later(
                DETACH_KEEP_S, self.module.forget, (self.device, self.sid),
            )

    def attach(self) -> None:
        self.hidden = False
        if self._detach_timer is not None:
            self._detach_timer.cancel()
            self._detach_timer = None

    def _close_fd(self) -> None:
        if self.master >= 0:
            self._stop_reading()
            os.close(self.master)
            self.master = -1

    async def kill(self) -> None:
        self.attach()
        if self._flush is not None:
            self._flush.cancel()
            self._flush = None
        if self.proc is not None:
            # Ljuska je vođa svoje sesije (setsid): gasi se ona i sve pokrenuto iz nje,
            # prvo lijepo (SIGHUP, kao zatvaranje prozora terminala), pa na silu.
            sid = self.proc.pid
            if _signal_session(sid, signal.SIGHUP):
                for _ in range(40):
                    await asyncio.sleep(0.05)
                    if not any(_alive(p) for p in session_pids(sid)):
                        break
                else:
                    _signal_session(sid, signal.SIGKILL)
            if self.proc.returncode is None:
                try:
                    await asyncio.wait_for(asyncio.shield(self.proc.wait()), 2.0)
                except TimeoutError:
                    pass
        if self._wait_task is not None:
            self._wait_task.cancel()
        self.alive = False
        self._close_fd()


class TerminalModule(Module):
    """Terminali po telefonu: "shell" (obična ljuska) i sesije AI agenata u folderu projekta
    (sid po izboru telefona, npr. "agent-claude-…"), koje rade u tmux-u."""

    name = "terminal"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.terminals: dict[tuple[str, str], Terminal] = {}

    async def start(self) -> None:
        self.ctx.device_gone_listeners.append(self._on_device_gone)

    async def stop(self) -> None:
        for term in list(self.terminals.values()):
            await term.kill()
        self.terminals.clear()

    def _on_device_gone(self, device: str) -> None:
        for (dev, _), term in self.terminals.items():
            if dev == device:
                term.detach()

    def forget(self, key: tuple[str, str]) -> None:
        term = self.terminals.pop(key, None)
        if term is not None:
            self.log.info("terminal %s ugašen jer se telefon nije vratio (%s)", key[1], key[0])
            asyncio.get_running_loop().create_task(term.kill())

    def _env(self) -> tuple[str, str, dict[str, str]]:
        user = pwd.getpwuid(os.getuid())
        shell = os.environ.get("SHELL") or user.pw_shell or "/bin/bash"
        env = dict(os.environ)
        env.update(TERM="xterm-256color", COLORTERM="truecolor", SHELL=shell, HOME=user.pw_dir)
        env.pop("INVOCATION_ID", None)
        env.pop("JOURNAL_STREAM", None)
        return shell, user.pw_dir, env

    def _shell(self) -> tuple[list[str], str, dict[str, str]]:
        shell, home, env = self._env()
        return [shell, "-l"], home, env

    def _key(self, sid: str) -> tuple[str, str]:
        if not _SID_RE.match(sid):
            raise BadArgs("neispravan sid")
        return current_device.get(), sid

    def _mine(self, sid: str) -> Terminal:
        term = self.terminals.get(self._key(sid))
        if term is None:
            raise NotReady("terminal nije otvoren")
        return term

    @action("open")
    async def open(self, cols: int, rows: int, sid: str = "shell", cwd: str | None = None, agent: str | None = None) -> dict:
        """Otvara terminal (ili se vraća u već otvoren) i šalje cijeli ekran.

        Sa `agent` (claude, codex, copilot) i `cwd`: AI agent u tom folderu, u tmux sesiji
        koja radi i dok telefon ne gleda (ponovni open se samo zakači na nju).
        """
        _check_size(cols, rows)
        key = self._key(sid)
        term = self.terminals.get(key)
        if term is not None and not term.alive:
            await term.kill()
            term = None
        reattached = term is not None
        if term is None:
            if agent is not None:
                from .projects import agent_command, check_folder, remember_recent

                folder = check_folder(cwd)
                command = agent_command(agent)
                session = tmux_session(agent, folder)
                _, home, env = self._env()
                cmd = [
                    "tmux", "new-session", "-A", "-s", session, "-c", str(folder), *command,
                    ";", "set-option", "-t", session, "status", "off",
                ]
                term = Terminal(self, key[0], cols, rows, sid, tmux=session)
                await term.start(cmd, str(folder), env)
                remember_recent(folder)
                self.log.info("agent %s u %s za %s", agent, folder, key[0])
            else:
                term = Terminal(self, key[0], cols, rows, sid)
                await term.start(*self._shell())
                self.log.info("otvoren terminal za %s (%dx%d)", key[0], cols, rows)
            self.terminals[key] = term
        term.attach()
        term.resize(cols, rows)
        term.request_full()
        return {"reattached": reattached}

    @action("write", quiet=True)
    async def write(self, data: str, sid: str = "shell") -> None:
        """Tekst i tipke (npr. "\\x03" za Ctrl+C) idu ljusci kao da su otkucani."""
        if len(data) > MAX_WRITE:
            raise BadArgs(f"najviše {MAX_WRITE} znakova odjednom")
        term = self._mine(sid)
        if not term.alive:
            raise NotReady("terminal je zatvoren")
        term.write(data)

    @action("resize", quiet=True)
    async def resize(self, cols: int, rows: int, sid: str = "shell") -> None:
        _check_size(cols, rows)
        self._mine(sid).resize(cols, rows)

    @action("refresh", quiet=True)
    async def refresh(self, sid: str = "shell") -> None:
        """Ponovo pošalji cijeli ekran (telefon je propustio neki događaj)."""
        self._mine(sid).request_full()

    @action("detach", quiet=True)
    async def detach(self, sid: str = "shell") -> None:
        """Telefon je napustio ekran terminala: bez događaja dok ga opet ne otvori (terminal radi dalje)."""
        term = self.terminals.get(self._key(sid))
        if term is not None:
            term.hidden = True

    @action("close")
    async def close(self, sid: str = "shell") -> None:
        """Gasi ljusku (ili agenta i njegovu tmux sesiju) i sve što je pokrenuto iz nje."""
        term = self.terminals.pop(self._key(sid), None)
        if term is not None:
            await term.kill()
            if term.tmux:
                try:
                    await run(["tmux", "kill-session", "-t", term.tmux], timeout=5.0)
                except ActionFailed:
                    pass
            self.log.info("terminal %s zatvoren sa telefona", sid)


_SID_RE = re.compile(r"^[a-z0-9-]{1,64}$")


def tmux_session(agent: str, folder) -> str:
    """Ime tmux sesije: isti agent u istom folderu je uvijek ista sesija."""
    digest = hashlib.sha1(str(folder).encode()).hexdigest()[:8]
    return f"rclin-{agent}-{digest}"
