"""Modul terminal: prava ljuska (sh) u PTY-u, događaji idu u lažni hub."""

import asyncio
import os

import pytest

from bt_remote.config import Config
from bt_remote.context import Context, current_device
from bt_remote.errors import BadArgs, NotReady
from bt_remote.modules import terminal as term_mod
from bt_remote.modules.terminal import TermScreen, TerminalModule, line_runs

PHONE = "AA:BB:CC:DD:EE:01"


class Events:
    def __init__(self):
        self.sent: list[tuple[str, dict]] = []
        self.accept = True

    def emit_to(self, device, name, data):
        if self.accept:
            self.sent.append((device, data))
        return self.accept

    def screen(self, device=PHONE) -> list[str]:
        """Ekran kakav bi telefon složio iz svih događaja."""
        rows: list[str] = []
        for dev, d in self.sent:
            if dev != device:
                continue
            if d["full"] or len(rows) != d["rows"]:
                rows = [""] * d["rows"]
            for y, runs in d["lines"]:
                rows[y] = "".join(r[0] for r in runs)
        return rows

    def history(self) -> list[str]:
        return ["".join(r[0] for r in line) for _, d in self.sent for line in d["history"]]


@pytest.fixture
async def term(monkeypatch):
    ctx = Context(Config())
    events = Events()
    ctx.bind_hub(lambda n, d: None, lambda: 1, events.emit_to)
    mod = TerminalModule(ctx)

    def shell():
        env = {"PATH": os.environ["PATH"], "PS1": "$ ", "TERM": "xterm-256color", "HOME": "/tmp"}
        return ["/bin/sh"], "/tmp", env

    monkeypatch.setattr(mod, "_shell", shell)
    monkeypatch.setattr(term_mod, "FLUSH_DELAY_S", 0.005)
    await mod.start()
    token = current_device.set(PHONE)
    yield mod, events
    current_device.reset(token)
    await mod.stop()


async def ready(mod, ev, cols=40, rows=10):
    """Otvori terminal i sačekaj prvi prompt (inače otkucano stigne prije prompta)."""
    result = await mod.open(cols=cols, rows=rows)
    await wait_for(lambda: any(r.startswith("$") for r in ev.screen()))
    return result


async def wait_for(cond, timeout=5.0):
    for _ in range(int(timeout / 0.02)):
        if cond():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("nije se desilo na vrijeme")


async def test_runs_commands_and_shows_output(term):
    mod, ev = term
    assert await ready(mod, ev) == {"reattached": False}
    await mod.write(data="echo zdravo-$((2+3))\n")
    await wait_for(lambda: any("zdravo-5" in r and "echo" not in r for r in ev.screen()))
    first = ev.sent[0][1]
    assert first["full"] and first["cols"] == 40 and first["rows"] == 10 and first["alive"]


async def test_ctrl_c_interrupts(term):
    mod, ev = term
    await ready(mod, ev)
    await mod.write(data="sleep 30; echo kraj\n")
    await asyncio.sleep(0.3)
    await mod.write(data="\x03")
    await mod.write(data="echo prekinuto\n")
    await wait_for(lambda: any("prekinuto" in r and "echo" not in r for r in ev.screen()))
    assert not any("kraj" in r and "echo" not in r for r in ev.screen())


async def test_resize_reaches_programs(term):
    mod, ev = term
    await ready(mod, ev)
    await mod.resize(cols=55, rows=12)
    await mod.write(data="stty size\n")
    await wait_for(lambda: any(r.strip() == "12 55" for r in ev.screen()))


async def test_reattach_keeps_shell_and_sends_full_screen(term):
    mod, ev = term
    await mod.open(cols=40, rows=10)
    await mod.write(data="X=ostao\n")
    await asyncio.sleep(0.2)
    pid = mod.terminals[PHONE].proc.pid
    mod.ctx.device_gone(PHONE)
    ev.sent.clear()
    assert await mod.open(cols=40, rows=10) == {"reattached": True}
    assert mod.terminals[PHONE].proc.pid == pid
    await mod.write(data="echo $X\n")
    await wait_for(lambda: any(r.startswith("ostao") for r in ev.screen()))
    assert ev.sent[0][1]["full"]


async def test_forgotten_terminal_is_killed(term):
    mod, _ = term
    await mod.open(cols=40, rows=10)
    proc = mod.terminals[PHONE].proc
    mod.forget(PHONE)
    await asyncio.wait_for(proc.wait(), 5)
    assert PHONE not in mod.terminals


async def test_close_kills_children_too(term, tmp_path):
    mod, ev = term
    await ready(mod, ev)
    pidfile = tmp_path / "pid"
    await mod.write(data=f"sleep 60 & echo $! > {pidfile}\n")
    await wait_for(lambda: pidfile.exists() and pidfile.read_text().strip())
    child = int(pidfile.read_text())
    await mod.close()
    await wait_for(lambda: not os.path.exists(f"/proc/{child}") or open(f"/proc/{child}/stat").read().split()[2] == "Z")
    with pytest.raises(NotReady):
        await mod.write(data="ls\n")


async def test_exit_marks_terminal_closed_and_open_starts_new(term):
    mod, ev = term
    await mod.open(cols=40, rows=10)
    await mod.write(data="exit\n")
    await wait_for(lambda: ev.sent and not ev.sent[-1][1]["alive"])
    with pytest.raises(NotReady):
        await mod.write(data="ls\n")
    assert await mod.open(cols=40, rows=10) == {"reattached": False}
    assert mod.terminals[PHONE].alive


async def test_other_phone_has_no_access(term):
    mod, _ = term
    await mod.open(cols=40, rows=10)
    token = current_device.set("11:22:33:44:55:66")
    try:
        with pytest.raises(NotReady):
            await mod.write(data="ls\n")
    finally:
        current_device.reset(token)


async def test_dropped_event_resends_full_screen(term):
    mod, ev = term
    await mod.open(cols=40, rows=10)
    await asyncio.sleep(0.2)
    ev.accept = False
    await mod.write(data="echo a\n")
    await asyncio.sleep(0.2)
    ev.accept = True
    await mod.write(data="echo b\n")
    await wait_for(lambda: any(r.startswith("b") for r in ev.screen()))
    assert ev.sent[-1][1]["full"] or any(d["full"] for _, d in ev.sent[1:])


async def test_bad_args(term):
    mod, _ = term
    with pytest.raises(BadArgs):
        await mod.open(cols=5, rows=10)
    with pytest.raises(NotReady):
        await mod.write(data="ls")
    await mod.open(cols=40, rows=10)
    with pytest.raises(BadArgs):
        await mod.write(data="x" * 10000)


def test_line_runs_colors():
    s = TermScreen(10, 2, lambda _: None)
    import pyte

    pyte.Stream(s).feed("\x1b[1;31mAB\x1b[0m C\x1b[38;2;1;2;3mD")
    runs = line_runs(s.buffer[0], s.columns, s.default_char)
    assert runs == [["AB", "cc0000", "", 1], [" C", "", "", 0], ["D", "010203", "", 0]]
    assert line_runs(s.buffer[1], s.columns, s.default_char) == []


def test_history_and_alternate_screen():
    replies = []
    s = TermScreen(10, 3, replies.append)
    import pyte

    st = pyte.Stream(s)
    st.feed("1\r\n2\r\n3\r\n4")
    assert ["".join(c.data for c in line.values()).strip() for line in s.scrolled_off] == ["1"]
    s.scrolled_off.clear()
    st.feed("\x1b[?1049h")  # vim
    assert s.alternate and s.display[0].strip() == ""
    st.feed("\r\n\r\n\r\nvim")  # skrolovanje u vim-u ne ide u historiju
    assert s.scrolled_off == []
    st.feed("\x1b[?1049l")
    assert not s.alternate and [r.strip() for r in s.display] == ["2", "3", "4"]
    st.feed("\x1b[6n")  # program pita gdje je kursor
    assert replies and replies[-1].startswith("\x1b[")
