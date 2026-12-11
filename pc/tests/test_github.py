"""Modul github: adrese repozitorija i kloniranje (lokalni repozitorij umjesto GitHub-a)."""

import asyncio
import shutil
import subprocess

import pytest

from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.errors import BadArgs, NotReady
from bt_remote.modules import github as gh_mod
from bt_remote.modules import projects
from bt_remote.modules.github import GithubModule, parse_repo


@pytest.mark.parametrize(
    "spec, url, name",
    [
        ("torvalds/linux", "https://github.com/torvalds/linux.git", "linux"),
        (" bagi002/daljinski.git ", "https://github.com/bagi002/daljinski.git", "daljinski"),
        ("https://github.com/a/b", "https://github.com/a/b.git", "b"),
        ("https://github.com/a/b/tree/main/src", "https://github.com/a/b.git", "b"),
        ("github.com/a/b", "https://github.com/a/b.git", "b"),
        ("https://gitlab.com/grupa/pod/proj.git", "https://gitlab.com/grupa/pod/proj.git", "proj"),
        ("git@github.com:a/b.git", "git@github.com:a/b.git", "b"),
    ],
)
def test_parse_repo(spec, url, name):
    assert parse_repo(spec) == (url, name)


@pytest.mark.parametrize("spec", ["", "linux", "--upload-pack=x", "http://github.com/a/b", "file:///etc", "a/b c", "https://github.com/"])
def test_parse_repo_rejects(spec):
    with pytest.raises(BadArgs):
        parse_repo(spec)


def test_desktop_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "HOME", tmp_path)
    assert gh_mod.desktop_dir() == tmp_path / "Desktop"
    (tmp_path / "Radna").mkdir()
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config/user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Radna"\n')
    assert gh_mod.desktop_dir() == tmp_path / "Radna"


class Events:
    def __init__(self):
        self.sent = []

    def emit(self, name, data):
        self.sent.append((name, dict(data)))


@pytest.fixture
def mod(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(projects, "HOME", home)
    monkeypatch.setattr(projects, "_data_dir", lambda: tmp_path / "data")
    ctx = Context(Config())
    events = Events()
    ctx.bind_hub(events.emit, lambda: 1, lambda d, n, x: True)
    m = GithubModule(ctx)

    async def no_token():
        return None

    m._gh_token = no_token
    return m, events, home


async def wait_done(m, job_id):
    for _ in range(500):
        if m.jobs[job_id]["state"] != "running":
            return m.jobs[job_id]
        await asyncio.sleep(0.02)
    raise AssertionError("kloniranje nije završilo")


@pytest.mark.skipif(shutil.which("git") is None, reason="nema git-a")
async def test_clone_local_repo(mod, tmp_path, monkeypatch):
    m, ev, home = mod
    src = tmp_path / "izvor"
    src.mkdir()
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(src)]
    subprocess.run(["git", "init", "-q", str(src)], check=True)
    (src / "a.txt").write_text("hi")
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "x"], check=True)
    monkeypatch.setattr(gh_mod, "parse_repo", lambda spec: (str(src), "proj"))

    job = await m.clone("neko/proj")
    assert job["state"] == "running" and job["path"] == str(home / "Desktop/proj")
    done = await wait_done(m, job["id"])
    assert done["state"] == "done" and (home / "Desktop/proj/a.txt").read_text() == "hi"
    assert ev.sent[-1][0] == "github.clone" and ev.sent[-1][1]["state"] == "done"
    assert str(home / "Desktop/proj") in projects._recent_file().read_text()

    # isti repozitorij ponovo: već postoji, ne klonira se
    again = await m.clone("neko/proj")
    assert again["state"] == "done" and again["existed"]
    # obični folder sa istim imenom: greška
    (home / "Desktop/proj2").mkdir()
    monkeypatch.setattr(gh_mod, "parse_repo", lambda spec: (str(src), "proj2"))
    with pytest.raises(NotReady):
        await m.clone("neko/proj2")
    assert len((await m.clones())["clones"]) == 2


@pytest.mark.skipif(shutil.which("git") is None, reason="nema git-a")
async def test_clone_failure_cleans_up(mod, tmp_path, monkeypatch):
    m, ev, home = mod
    monkeypatch.setattr(gh_mod, "parse_repo", lambda spec: (str(tmp_path / "nema"), "nema"))
    job = await m.clone("neko/nema")
    done = await wait_done(m, job["id"])
    assert done["state"] == "error" and done["error"]
    assert not (home / "Desktop/nema").exists()


async def test_checks(mod):
    m, _, _ = mod
    with pytest.raises(BadArgs):
        await m.search("   ")
    with pytest.raises(NotReady):
        await m.mine()
    with pytest.raises(NotReady):
        await m.cancel("nema")
    with pytest.raises(BadArgs):
        await m.open("https://gitlab.com/a/b")
