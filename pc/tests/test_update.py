"""Modul update sa lažnim GitHub-om i lažnim systemd-run-om (ništa se stvarno ne instalira)."""

import io
import json
import tarfile

import pytest

from bt_remote import __version__
from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.errors import ActionFailed, NotReady
from bt_remote.modules import update as update_mod
from bt_remote.modules.update import UpdateModule, is_newer, parse_version


def make_tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class FakeGitHub:
    def __init__(self, tag, tar=None, assets=()):
        self.tag, self.tar, self.urls, self.assets = tag, tar, [], list(assets)

    def __call__(self, url, limit):
        self.urls.append(url)
        if url.startswith("https://api.github.com/"):
            return json.dumps({"tag_name": self.tag, "body": "novo", "assets": self.assets}).encode()
        if url.endswith(".tar.gz"):
            return self.tar
        raise AssertionError(url)


def bump(v: str) -> str:
    a, b, c = parse_version(v)
    return f"v{a}.{b + 1}.0"


@pytest.fixture
def mod(tmp_path, monkeypatch):
    m = UpdateModule(Context(Config()))
    m.data_dir = tmp_path
    calls = []

    async def fake_run(cmd, timeout=10.0):
        calls.append(cmd)
        return ""

    monkeypatch.setattr(update_mod, "run", fake_run)
    return m, calls


def test_versions():
    assert is_newer("v0.9.0", "0.8.1")
    assert is_newer("1.0.0", "0.99.99")
    assert not is_newer("v0.8.1", "0.8.1")
    assert not is_newer("v0.8.0", "0.8.1")
    assert not is_newer("latest", "0.8.1")


async def test_check(mod):
    m, _ = mod
    m.fetch = FakeGitHub(bump(__version__))
    r = await m.check()
    assert r["available"] and r["current"] == __version__ and r["latest"] == bump(__version__)[1:]
    m._cache = None
    m.fetch = FakeGitHub("v" + __version__)
    assert (await m.check())["available"] is False


async def test_install_newer_release(mod):
    m, calls = mod
    tag = bump(__version__)
    m.fetch = FakeGitHub(tag, make_tar({"daljinski-x/pc/install/install.sh": b"echo hi\n", "daljinski-x/README.md": b"x"}))
    r = await m.install()
    assert r == {"version": tag[1:], "started": True}
    assert f"https://github.com/bagi002/daljinski/archive/refs/tags/{tag}.tar.gz" in m.fetch.urls
    cmd = calls[-1]
    assert cmd[:2] == ["systemd-run", "--user"]
    assert cmd[-2] == str(m.data_dir / "updates" / tag / "daljinski-x" / "pc" / "install" / "install.sh")
    with pytest.raises(NotReady):  # već u toku
        await m.install()


async def test_install_refuses_same_or_older(mod):
    m, calls = mod
    m.fetch = FakeGitHub("v" + __version__)
    with pytest.raises(NotReady):
        await m.install()
    assert calls == []


async def test_install_rejects_bad_archive(mod):
    m, calls = mod
    m.fetch = FakeGitHub(bump(__version__), make_tar({"../../izvan.sh": b"x"}))
    with pytest.raises(Exception):
        await m.install()
    assert calls == []
    assert not (m.data_dir.parent / "izvan.sh").exists()
    assert m._installing is False


async def test_bad_tag_from_github(mod):
    m, _ = mod
    m.fetch = FakeGitHub("najnovije")
    with pytest.raises(ActionFailed):
        await m.check()


def test_repo_from_config():
    assert UpdateModule(Context(Config.from_dict({"update": {"repo": "neko/drugi"}}))).repo == "neko/drugi"
    assert UpdateModule(Context(Config.from_dict({"update": {"repo": "x; rm -rf /"}}))).repo == "bagi002/daljinski"


def asset(name, url):
    return {"name": name, "browser_download_url": url}


async def test_check_gives_apk_url(mod):
    m, _ = mod
    base = "https://github.com/bagi002/daljinski/releases/download/v9.0.0/"
    m.fetch = FakeGitHub("v9.0.0", assets=[asset("Daljinski.apk", base + "Daljinski.apk"), asset("RCLin.apk", base + "RCLin.apk")])
    assert (await m.check())["apk_url"] == base + "RCLin.apk"
    m.fetch = FakeGitHub("v9.0.0", assets=[asset("Daljinski.apk", base + "Daljinski.apk")])
    assert (await m.check(force=True))["apk_url"] == base + "Daljinski.apk"
    m.fetch = FakeGitHub("v9.0.0", assets=[asset("RCLin.apk", "https://zlo.example/RCLin.apk")])
    assert (await m.check(force=True))["apk_url"] is None


async def test_poll_announces_new_release_once(mod):
    m, _ = mod
    events = []
    m.ctx.bind_hub(lambda name, data: events.append((name, data)), lambda: 1)
    m.fetch = FakeGitHub("v9.0.0")
    await m.poll()
    await m.poll()
    assert [(n, d["latest"]) for n, d in events] == [("update.available", "9.0.0")]
    m.fetch = FakeGitHub("v9.1.0")
    await m.poll()  # poll ne koristi zapamćen odgovor
    assert [d["latest"] for _, d in events] == ["9.0.0", "9.1.0"]
