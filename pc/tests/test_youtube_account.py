"""youtube.account bez pokrenutog Chrome-a: čita imena kolačića iz profila."""

import sqlite3
import time

from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.modules.youtube import YoutubeModule


def make_profile(tmp_path, cookies):
    (tmp_path / "Default").mkdir()
    con = sqlite3.connect(tmp_path / "Default" / "Cookies")
    con.execute("CREATE TABLE cookies (host_key TEXT, name TEXT, expires_utc INTEGER)")
    con.executemany("INSERT INTO cookies VALUES (?, ?, ?)", cookies)
    con.commit()
    con.close()


def module(tmp_path):
    m = YoutubeModule(Context(Config()))
    m.chrome.profile_dir = tmp_path
    return m


def future():
    return int((time.time() + 11644473600 + 3600) * 1_000_000)


def test_signed_in(tmp_path):
    make_profile(tmp_path, [(".youtube.com", "PREF", 0), (".youtube.com", "LOGIN_INFO", future())])
    assert module(tmp_path)._signed_in_on_disk() is True


def test_not_signed_in(tmp_path):
    make_profile(tmp_path, [(".youtube.com", "PREF", 0), (".google.com", "SID", future()), (".youtube.com", "SID", 1)])
    assert module(tmp_path)._signed_in_on_disk() is False


def test_no_profile(tmp_path):
    assert module(tmp_path)._signed_in_on_disk() is False
