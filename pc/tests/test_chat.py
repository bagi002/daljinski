"""Modul chat: lažni agent koji govori stream-json kao Claude Code."""

import asyncio
import json
import sys
import textwrap

import pytest

from bt_remote.config import Config
from bt_remote.context import Context, current_device
from bt_remote.errors import BadArgs, NotReady
from bt_remote.modules import chat as chat_mod
from bt_remote.modules import projects
from bt_remote.modules.chat import ChatModule

PHONE = "AA:BB:CC:DD:EE:FF"

FAKE_AGENT = textwrap.dedent('''\
    import json, sys
    args = sys.argv[1:]
    if "--resume" in args and args[args.index("--resume") + 1] == "nema":
        print("No conversation found", file=sys.stderr); sys.exit(1)
    def out(o): print(json.dumps(o), flush=True)
    session = args[args.index("--resume") + 1] if "--resume" in args else "s-1"
    n = 0
    for line in sys.stdin:
        o = json.loads(line)
        if o["type"] == "control_request":
            continue
        if o["type"] != "user":
            continue
        text = o["message"]["content"]
        n += 1
        out({"type": "system", "subtype": "init", "session_id": session})
        if text == "pukni":
            sys.exit(3)
        out({"type": "assistant", "message": {"id": f"m1-{n}", "content": [{"type": "tool_use", "id": f"t{n}", "name": "Write",
             "input": {"file_path": sys.argv[0] + "/x.txt", "content": "hi"}}]}})
        out({"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "Write",
             "input": {"file_path": "x.txt", "content": "hi"}, "tool_use_id": f"t{n}",
             "permission_suggestions": [{"type": "setMode", "mode": "acceptEdits"}]}})
        answer = json.loads(sys.stdin.readline())
        r = answer["response"]["response"]
        ok = r["behavior"] == "allow"
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{n}",
             "content": "napisano" if ok else "odbijeno", "is_error": not ok}]}})
        out({"type": "assistant", "message": {"id": f"m2-{n}", "content": [{"type": "text",
             "text": "gotovo: " + text + (" (uvijek)" if "updatedPermissions" in r else "")}]}})
        out({"type": "result", "subtype": "success", "is_error": False})
''')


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
    agent = tmp_path / "agent.py"
    agent.write_text(FAKE_AGENT)
    monkeypatch.setattr(projects, "HOME", home)
    monkeypatch.setattr(projects, "_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(projects, "find_agent", lambda a: "fake")
    monkeypatch.setattr(chat_mod.ClaudeAdapter, "command", lambda self, b, resume: [sys.executable, str(agent)] + (["--resume", resume] if resume else []))
    ctx = Context(Config())
    events = Events()
    ctx.bind_hub(lambda n, d: None, lambda: 1, events.emit_to)
    mod = ChatModule(ctx)
    await mod.start()
    token = current_device.set(PHONE)
    yield mod, events, str(folder)
    current_device.reset(token)
    await mod.stop()


async def wait_for(cond, timeout=10.0):
    end = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > end:
            raise AssertionError("uslov nije ispunjen")
        await asyncio.sleep(0.02)


def last(events):
    return events.sent[-1][2]


async def test_conversation_with_approval(chat):
    mod, ev, folder = chat
    snap = await mod.open(agent="claude", path=folder)
    assert snap["items"] == [] and snap["state"] == "idle"
    await mod.send(agent="claude", path=folder, text="napravi fajl")
    await wait_for(lambda: ev.sent and last(ev)["approvals"])
    appr = last(ev)["approvals"][0]
    assert appr["tool"] == "Write" and appr["always"] is True and "hi" in appr["detail"]
    assert "input" not in appr
    await mod.answer(agent="claude", path=folder, request_id=appr["id"], allow=True, always=True)
    await wait_for(lambda: last(ev)["state"] == "idle")
    snap = await mod.open(agent="claude", path=folder)
    kinds = [(i["kind"], i.get("status")) for i in snap["items"]]
    assert kinds == [("user", None), ("tool", "done"), ("text", None)]
    assert snap["items"][1]["output"] == "napisano"
    assert snap["items"][2]["text"] == "gotovo: napravi fajl (uvijek)"
    assert snap["session"] == "s-1"
    seqs = [d["seq"] for _, n, d in ev.sent if n == "chat.event"]
    assert seqs == sorted(seqs)
    # druga poruka ide istom procesu
    await mod.send(agent="claude", path=folder, text="opet")
    await wait_for(lambda: last(ev)["approvals"])
    await mod.answer(agent="claude", path=folder, request_id="r1", allow=False)
    await wait_for(lambda: last(ev)["state"] == "idle")
    items = (await mod.open(agent="claude", path=folder))["items"]
    assert items[-2]["status"] == "denied" and items[-1]["text"] == "gotovo: opet"


async def test_resume_after_restart(chat, tmp_path):
    mod, ev, folder = chat
    await mod.send(agent="claude", path=folder, text="x")
    await wait_for(lambda: ev.sent and last(ev)["approvals"])
    await mod.answer(agent="claude", path=folder, request_id="r1", allow=True)
    await wait_for(lambda: last(ev)["state"] == "idle")
    saved = json.loads((tmp_path / "data" / "chats.json").read_text())
    assert list(saved.values())[0]["session"] == "s-1"
    # „restart servisa“: novi modul nastavlja istu sesiju
    mod2 = ChatModule(mod.ctx)
    try:
        assert (await mod2.open(agent="claude", path=folder))["session"] == "s-1"
    finally:
        await mod2.stop()


async def test_crash_and_lost_session(chat, tmp_path):
    mod, ev, folder = chat
    await mod.send(agent="claude", path=folder, text="pukni")
    await wait_for(lambda: any(i.get("kind") == "error" for i in [d.get("item", {}) for _, _, d in ev.sent]))
    assert "izlaz 3" in [d["item"]["text"] for _, _, d in ev.sent if d.get("item", {}).get("kind") == "error"][0]
    # sačuvana sesija koja više ne postoji -> zaboravi je
    c = mod._chat("claude", folder)
    c.session = "nema"
    await mod.send(agent="claude", path=folder, text="zdravo")
    await wait_for(lambda: c.session is None)
    assert any("ne može nastaviti" in d.get("item", {}).get("text", "") for _, _, d in ev.sent)


async def test_checks(chat):
    mod, _, folder = chat
    with pytest.raises(BadArgs):
        await mod.open(agent="codex", path=folder)
    with pytest.raises(BadArgs):
        await mod.open(agent="claude", path="/etc")
    with pytest.raises(BadArgs):
        await mod.send(agent="claude", path=folder, text="   ")
    with pytest.raises(NotReady):
        await mod.answer(agent="claude", path=folder, request_id="nema", allow=True)


def test_transcript_history(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "HOME", tmp_path)
    t = tmp_path / ".claude/projects/-x/abc.jsonl"
    t.parent.mkdir(parents=True)
    lines = [
        {"type": "user", "isMeta": True, "message": {"content": "<meta>"}},
        {"type": "user", "uuid": "u1", "message": {"content": "zdravo"}},
        {"type": "assistant", "message": {"id": "m", "content": [{"type": "thinking", "thinking": ""}, {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": [{"type": "text", "text": "a.txt"}]}]}},
        {"type": "assistant", "message": {"id": "m2", "content": [{"type": "text", "text": "Ima a.txt"}]}},
        {"type": "user", "message": {"content": "<command-name>/clear</command-name>"}},
    ]
    t.write_text("\n".join(json.dumps(x) for x in lines) + "\nnije json\n")
    mod = ChatModule(Context(Config()))
    c = chat_mod.Chat(mod, "claude", tmp_path, "abc")
    c.load_history()
    assert [(i["kind"], i.get("text") or i.get("summary")) for i in c.items] == [("user", "zdravo"), ("tool", "ls"), ("text", "Ima a.txt")]
    assert c.items[1]["output"] == "a.txt" and c.items[1]["status"] == "done"


def test_tool_summary():
    from pathlib import Path
    f = Path("/home/x/p")
    assert chat_mod.tool_summary("Read", {"file_path": "/home/x/p/src/a.py"}, f) == "src/a.py"
    assert chat_mod.tool_summary("Bash", {"command": "ls -la"}, f) == "ls -la"
    assert chat_mod.tool_detail("Edit", {"old_string": "a", "new_string": "b"}) == "- a\n+ b"
