"""Modul projects: folderi unutar home-a, nedavni projekti iz VS Code-a, agenti."""

import json
import sqlite3

import pytest

from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.errors import BadArgs, NotReady
from bt_remote.modules import projects
from bt_remote.modules.projects import ProjectsModule


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    (h / "kod" / "app" / ".git").mkdir(parents=True)
    (h / "kod" / "biljeske").mkdir()
    (h / "kod" / ".skriveno").mkdir()
    monkeypatch.setattr(projects, "HOME", h)
    monkeypatch.setattr(projects, "_data_dir", lambda: tmp_path / "data")
    return h


def mod():
    return ProjectsModule(Context(Config()))


async def test_list(home):
    r = await mod().list(str(home / "kod"))
    assert r["dirs"] == [{"name": "app", "git": True}, {"name": "biljeske", "git": False}]
    assert r["parent"] == str(home)
    assert (await mod().list())["path"] == str(home) and (await mod().list())["parent"] is None


async def test_list_refuses_outside_home(home):
    with pytest.raises(BadArgs):
        await mod().list("/etc")
    with pytest.raises(BadArgs):
        await mod().list(str(home / ".." ))
    with pytest.raises(NotReady):
        await mod().list(str(home / "nema"))


def test_vscode_recent(tmp_path):
    db = tmp_path / "state.vscdb"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE ItemTable (key TEXT, value TEXT)")
    entries = {"entries": [{"folderUri": "file:///home/x/moj%20projekat"}, {"fileUri": "file:///home/x/a.txt"}]}
    con.execute("INSERT INTO ItemTable VALUES (?, ?)", ("history.recentlyOpenedPathsList", json.dumps(entries)))
    con.commit()
    con.close()
    ws = tmp_path / "ws"
    for name, folder in (("a", "file:///home/x/stari"), ("b", "file:///home/x/novi"), ("c", None)):
        (ws / name).mkdir(parents=True)
        if folder:
            (ws / name / "workspace.json").write_text(json.dumps({"folder": folder}))
    import os
    os.utime(ws / "a", (1, 1))
    assert projects.vscode_recent(db, ws) == ["/home/x/moj projekat", "/home/x/novi", "/home/x/stari"]
    assert projects.vscode_recent(tmp_path / "nema", tmp_path / "nema") == []


async def test_recent_merges_ours_first(home, monkeypatch):
    (home / ".skriveno" / "x").mkdir(parents=True)
    monkeypatch.setattr(projects, "vscode_recent", lambda: [str(home / "kod" / "biljeske"), "/etc", str(home / "obrisano"), str(home / ".skriveno" / "x")])
    projects.remember_recent(home / "kod" / "app")
    r = await mod().recent()
    assert [f["name"] for f in r["folders"]] == ["app", "biljeske"]


def test_agent_command(monkeypatch):
    monkeypatch.setattr(projects, "find_agent", lambda a: None)
    with pytest.raises(NotReady):
        projects.agent_command("codex")
    with pytest.raises(BadArgs):
        projects.agent_command("rm")


def test_agent_command_codex_from_vscode(monkeypatch):
    monkeypatch.setattr(projects, "find_agent", lambda a: "/home/x/.vscode/extensions/openai.chatgpt-1/bin/linux-x86_64/codex")
    cmd = projects.agent_command("codex")
    assert cmd[:2] == ["sh", "-c"] and cmd[-2:] == ["/home/x/.vscode/extensions/openai.chatgpt-1/bin/linux-x86_64/codex", "--no-daemon"]
    monkeypatch.setattr(projects, "find_agent", lambda a: "/usr/bin/codex")
    assert projects.agent_command("codex")[-1] == "/usr/bin/codex"


def test_agent_error_stays_visible(tmp_path):
    import subprocess

    cmd = projects._KEEP_ERROR
    out = subprocess.run(["sh", "-c", cmd, "Codex", "sh", "-c", "echo pukao; exit 3"], input="\n", capture_output=True, text=True)
    assert out.returncode == 3
    assert "pukao" in out.stdout and "Codex je izašao sa greškom 3" in out.stdout
    ok = subprocess.run(["sh", "-c", cmd, "Codex", "true"], capture_output=True, text=True)
    assert ok.returncode == 0 and ok.stdout == ""


async def test_open_editor_checks(home, monkeypatch):
    calls = []

    async def fake_run(cmd, timeout=0):
        calls.append(cmd)
        return ""

    monkeypatch.setattr(projects, "run", fake_run)
    monkeypatch.setattr(projects.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "cursor" else None)
    r = await mod().open_editor(str(home / "kod" / "app"), "cursor")
    assert r["editor"] == "cursor" and calls[0][-2:] == ["/usr/bin/cursor", str(home / "kod" / "app")]
    with pytest.raises(NotReady):
        await mod().open_vscode(str(home / "kod" / "app"))
    with pytest.raises(BadArgs):
        await mod().open_editor(str(home / "kod"), "vim")
    agents = await mod().agents()
    assert {e["id"]: e["available"] for e in agents["editors"]} == {"code": False, "cursor": True}
    assert [a["id"] for a in agents["agents"]] == ["claude", "codex", "copilot", "cursor"]
