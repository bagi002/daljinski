"""Modul chat: pogled na agenta u tmux-u (lažni tmux, pravi ekrani agenata u tests/screens)."""

import asyncio
import json
import os
from pathlib import Path

import pytest

from bt_remote.config import Config
from bt_remote.context import Context, current_device
from bt_remote.errors import BadArgs, NotReady
from bt_remote.modules import chat as chat_mod
from bt_remote.modules import projects
from bt_remote.modules.chat import ChatModule, input_ready, parse_prompt, screen_activity, screen_footer

PHONE = "AA:BB:CC:DD:EE:FF"
SCREENS = Path(__file__).parent / "screens"


def screen(name: str) -> list[str]:
    return (SCREENS / f"{name}.txt").read_text().split("\n")


# --- ekran --------------------------------------------------------------------------


def test_claude_permission_prompt():
    p = parse_prompt(screen("claude-prompt"))
    assert p["options"] == [
        "Yes",
        "Yes, and switch to accept edits (auto-approve file edits and common file commands) for this session",
        "No",
    ]
    assert p["selected"] == 0
    assert p["text"].endswith("Do you want to create d.txt?") and "1 hi" in p["text"]
    assert not input_ready(screen("claude-prompt"))


def test_claude_trust_menu_without_numbers():
    p = parse_prompt(screen("claude-trust"))
    assert p["options"] == ["No, exit", "Yes, I trust this folder"] and p["selected"] == 0
    assert p["text"].startswith("Accessing workspace:")


def test_codex_approval():
    p = parse_prompt(screen("codex-prompt"))
    assert p["options"][0] == "Yes, proceed" and p["options"][2] == "No, and tell Codex what to do differently"
    assert p["text"].startswith("Would you like to run the following command?")
    assert "$ printf" in p["text"]


def test_idle_screens():
    for name in ("claude-idle", "codex-idle"):
        lines = screen(name)
        assert parse_prompt(lines) is None
        assert input_ready(lines)
    assert screen_footer(screen("claude-idle")).startswith("⏸ manual mode on")
    assert screen_footer(screen("codex-idle")).startswith("GPT-6.2-Sol medium")


def test_activity_line():
    lines = [
        "● Gotovo.",
        "",
        "✻ Doodling… (15m 1s · ↓ 54.1k tokens)",
        "  ⎿  Tip: Use /btw to ask a side question",
        "─" * 40,
        "❯ ",
        "─" * 40,
        "  ⏵⏵ auto mode on · esc to interrupt",
    ]
    assert screen_activity(lines) == "✻ Doodling… (15m 1s · ↓ 54.1k tokens)"
    assert screen_activity(["• date je ispisao (petak)", "─" * 40, "› Ask", "─" * 40]) == ""
    assert screen_activity(["• Working (3s • esc to interrupt)", "", "─" * 40, "› Ask", "─" * 40]).startswith("• Working")


def test_not_a_menu():
    assert parse_prompt(["Napisao sam:", "1. prvo", "2. drugo", "", "─" * 40, "❯ ", "─" * 40, "  ? for shortcuts"]) is None


# --- zapisi agenata -------------------------------------------------------------------


def _chat(tmp_path, agent="claude"):
    mod = ChatModule(Context(Config()))
    return chat_mod.Chat(mod, agent, tmp_path)


def test_claude_transcript(tmp_path):
    c = _chat(tmp_path)
    lines = [
        {"type": "user", "isMeta": True, "message": {"content": "<meta>"}},
        {"type": "user", "uuid": "u1", "message": {"content": "zdravo"}},
        {"type": "assistant", "message": {"id": "m", "content": [{"type": "thinking", "thinking": ""}, {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}]}},
        {"type": "assistant", "isSidechain": True, "message": {"id": "s", "content": [{"type": "text", "text": "podagent"}]}},
    ]
    for o in lines:
        c.kind.handle(o)
    assert c.items[-1]["status"] == "running"
    for o in [
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": [{"type": "text", "text": "a.txt"}]}]}},
        {"type": "assistant", "message": {"id": "m2", "content": [{"type": "text", "text": "Ima a.txt"}]}},
        {"type": "user", "uuid": "u2", "message": {"content": "<command-name>/compact</command-name>\n<command-args>kratko</command-args>"}},
        {"type": "user", "uuid": "u3", "message": {"content": "<local-command-stdout>x</local-command-stdout>"}},
    ]:
        c.kind.handle(o)
    assert [(i["kind"], i.get("text") or i.get("summary")) for i in c.items] == [
        ("user", "zdravo"), ("tool", "ls"), ("text", "Ima a.txt"), ("user", "/compact kratko"),
    ]
    assert c.items[1]["output"] == "a.txt" and c.items[1]["status"] == "done"


def test_codex_rollout(tmp_path):
    c = _chat(tmp_path, "codex")
    ev = lambda **p: {"type": "event_msg", "payload": p}  # noqa: E731
    for o in [
        {"type": "response_item", "payload": {"type": "message", "role": "developer"}},
        ev(type="task_started"),
        ev(type="item_completed", item={"type": "UserMessage", "id": "u", "content": [{"type": "text", "text": "napravi b.txt"}]}),
        ev(type="item_completed", item={"type": "Reasoning", "id": "r"}),
        ev(type="item_completed", item={"type": "CommandExecution", "id": "e", "command": ["/bin/bash", "-lc", "date"],
                                         "status": "completed", "aggregated_output": "petak\n", "exit_code": 0}),
        ev(type="item_completed", item={"type": "CommandExecution", "id": "e2", "command": ["/bin/bash", "-lc", "false"],
                                         "status": "completed", "aggregated_output": "", "exit_code": 1}),
        ev(type="item_completed", item={"type": "FileChange", "id": "f", "status": "completed",
                                         "changes": [{"path": str(tmp_path / "b.txt"), "diff": "+hi"}]}),
        ev(type="item_completed", item={"type": "AgentMessage", "id": "a", "content": [{"type": "Text", "text": "Gotovo."}]}),
    ]:
        c.kind.handle(o)
    assert c.kind.busy() is True
    c.kind.handle(ev(type="task_complete"))
    assert c.kind.busy() is False
    got = [(i["kind"], i.get("text") or i.get("summary"), i.get("status")) for i in c.items]
    assert got == [
        ("user", "napravi b.txt", None), ("tool", "date", "done"), ("tool", "false", "error"),
        ("tool", "b.txt", "done"), ("text", "Gotovo.", None),
    ]
    assert c.items[1]["output"] == "petak\n" and c.items[3]["output"] == "+hi"


# --- cijeli tok sa lažnim tmux-om -----------------------------------------------------


class FakeTmux:
    def __init__(self):
        self.running = False
        self.screen: list[str] = []
        self.typed: list[str] = []
        self.keys_sent: list[str] = []
        self.started: list[tuple] = []

    async def exists(self, name):
        return self.running

    async def pane_pid(self, name):
        return os.getpid() if self.running else None

    async def capture(self, name):
        return list(self.screen)

    async def start(self, name, folder, command):
        self.started.append((name, str(folder), command))
        self.running = True
        self.screen = screen("claude-trust")

    async def paste(self, name, text):
        self.typed.append(text)

    async def keys(self, name, *keys):
        self.keys_sent.extend(keys)

    async def kill(self, name):
        self.running = False


class Events:
    def __init__(self):
        self.sent = []

    def emit_to(self, device, name, data):
        self.sent.append((device, name, json.loads(json.dumps(data))))
        return True


@pytest.fixture
async def chat(tmp_path, monkeypatch):
    home = tmp_path / "home"
    folder = home / "projekat"
    folder.mkdir(parents=True)
    monkeypatch.setattr(projects, "HOME", home)
    monkeypatch.setattr(projects, "find_agent", lambda a: "/usr/bin/" + a)
    monkeypatch.setattr(chat_mod, "POLL_S", 0.02)
    ctx = Context(Config())
    events = Events()
    ctx.bind_hub(lambda n, d: None, lambda: 1, events.emit_to)
    mod = ChatModule(ctx)
    mod.tmux = FakeTmux()
    await mod.start()
    token = current_device.set(PHONE)
    yield mod, events, str(folder), home
    current_device.reset(token)
    await mod.stop()


async def wait_for(cond, timeout=5.0):
    end = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > end:
            raise AssertionError("uslov nije ispunjen")
        await asyncio.sleep(0.02)


async def test_start_trust_send_and_answer(chat):
    mod, ev, folder, home = chat
    tmux = mod.tmux
    snap = await mod.open(agent="claude", path=folder)
    assert snap["state"] == "stopped" and snap["items"] == []

    # Agent ne radi: send ga pokrene, poruka čeka dok se ne odgovori na pitanje o folderu.
    await mod.send(agent="claude", path=folder, text="napravi fajl")
    assert tmux.started and tmux.started[0][0].startswith("rclin-claude-")
    c = mod._chat("claude", folder)
    await wait_for(lambda: c.prompt is not None)
    assert c.prompt["options"][1] == "Yes, I trust this folder" and tmux.typed == []
    with pytest.raises(NotReady):
        await mod.send(agent="claude", path=folder, text="druga")
    await mod.choose(agent="claude", path=folder, index=1)
    assert tmux.keys_sent == ["Down", "Enter"]

    # Agent spreman: poruka se otkuca, zapis razgovora se čita kako raste.
    sessions = home / ".claude/sessions"
    sessions.mkdir(parents=True)
    (sessions / f"{os.getpid()}.json").write_text(json.dumps({"sessionId": "s1", "status": "busy"}))
    transcript = home / ".claude/projects/-p/s1.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(json.dumps({"type": "user", "uuid": "u1", "message": {"content": "napravi fajl"}}) + "\n")
    tmux.screen = screen("claude-idle")
    await wait_for(lambda: tmux.typed == ["napravi fajl"])
    await wait_for(lambda: c.state == "working" and c.items and c.items[0]["text"] == "napravi fajl")

    with transcript.open("a") as f:
        f.write(json.dumps({"type": "assistant", "message": {"id": "m", "content": [{"type": "tool_use", "id": "t", "name": "Write", "input": {"file_path": folder + "/x.txt"}}]}}) + "\n")
        f.write('{"type": "assistant", "message": {"id": "m2", "con')  # pola reda: čeka ostatak
    tmux.screen = screen("claude-prompt")
    await wait_for(lambda: c.prompt is not None and c.prompt["options"][0] == "Yes")
    assert c.items[-1]["summary"] == "x.txt" and c.items[-1]["status"] == "running"
    await mod.choose(agent="claude", path=folder, index=0)
    assert tmux.keys_sent[-1] == "Enter"

    with transcript.open("a") as f:
        f.write('tent": [{"type": "text", "text": "Gotovo."}]}}\n')
    (sessions / f"{os.getpid()}.json").write_text(json.dumps({"sessionId": "s1", "status": "idle"}))
    tmux.screen = screen("claude-idle")
    await wait_for(lambda: c.state == "idle" and c.items[-1].get("text") == "Gotovo.")
    assert c.items[1]["status"] == "done"
    seqs = [d["seq"] for _, n, d in ev.sent if n == "chat.event"]
    assert seqs == sorted(seqs)
    assert ev.sent[-1][2]["footer"].startswith("⏸ manual mode on")

    # Nova sesija (/clear): razgovor kreće iz početka.
    await mod.new(agent="claude", path=folder)
    assert tmux.typed[-1] == "/clear"
    (sessions / f"{os.getpid()}.json").write_text(json.dumps({"sessionId": "s2", "status": "idle"}))
    await wait_for(lambda: c.session == "s2" and c.items == [])

    await mod.key(agent="claude", path=folder, key="mode")
    assert tmux.keys_sent[-1] == "BTab"
    await mod.stop_agent(agent="claude", path=folder)
    assert c.state == "stopped"


async def test_agent_dies_before_message(chat):
    mod, ev, folder, _ = chat
    tmux = mod.tmux

    async def start(name, folder, command):
        tmux.started.append(name)  # agent odmah izađe

    tmux.start = start
    t0 = asyncio.get_running_loop().time()
    await mod.open(agent="codex", path=folder)
    await mod.send(agent="codex", path=folder, text="zdravo")
    c = mod._chat("codex", folder)
    await wait_for(lambda: c.state == "stopped" and c.items, timeout=6)
    assert c.items[-1]["kind"] == "error" and asyncio.get_running_loop().time() - t0 < 6


async def test_checks(chat):
    mod, _, folder, _ = chat
    with pytest.raises(BadArgs):
        await mod.open(agent="copilot", path=folder)
    with pytest.raises(BadArgs):
        await mod.open(agent="claude", path="/etc")
    with pytest.raises(BadArgs):
        await mod.send(agent="claude", path=folder, text="   ")
    with pytest.raises(NotReady):
        await mod.choose(agent="claude", path=folder, index=0)
    with pytest.raises(BadArgs):
        await mod.key(agent="claude", path=folder, key="rm")
    cmds = (await mod.commands(agent="codex", path=folder))["commands"]
    assert {"name": "/model", "description": "choose what model and reasoning effort to use", "hint": ""} in cmds


def test_start_command_runs_outside_service(monkeypatch):
    monkeypatch.setattr(chat_mod.shutil, "which", lambda x: "/usr/bin/" + x)
    cmd = chat_mod.tmux_start_command("rclin-codex-1", Path("/home/x/p"), ["codex"], detached=True)
    assert cmd[:4] == ["systemd-run", "--user", "--scope", "--quiet"]
    assert cmd[cmd.index("tmux"):][:3] == ["tmux", "new-session", "-d"]
    assert "-A" in chat_mod.tmux_start_command("s", Path("/p"), ["c"])


def test_tool_summary():
    f = Path("/home/x/p")
    assert chat_mod.tool_summary("Read", {"file_path": "/home/x/p/src/a.py"}, f) == "src/a.py"
    assert chat_mod.tool_summary("Bash", {"command": "ls -la"}, f) == "ls -la"
    assert chat_mod.tool_detail("Edit", {"old_string": "a", "new_string": "b"}) == "- a\n+ b"
