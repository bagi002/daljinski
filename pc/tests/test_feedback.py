"""Modul feedback sa lažnim gh/journalctl-om (ništa se stvarno ne šalje na GitHub)."""

import pytest

from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.errors import ActionFailed, BadArgs
from bt_remote.modules import feedback as fb
from bt_remote.modules.feedback import FeedbackModule, redact


@pytest.fixture
def mod(tmp_path, monkeypatch):
    m = FeedbackModule(Context(Config()))
    m.reports_dir = tmp_path / "reports"
    m._names = [("mojpc", "<računar>"), ("pera", "<korisnik>")]
    calls = []
    state = {"gh": "ok"}

    async def fake_run(cmd, timeout=10.0):
        calls.append(cmd)
        if cmd[0] == "journalctl":
            return "2026-12-06 mojpc bt-remote: klijent 18:67:EF:5A:DC:3A spojen, /home/pera/x\n"
        if cmd[0] == "gh":
            if state["gh"] == "fail":
                raise ActionFailed("gh: not logged in")
            if state["gh"] == "nolabel" and "--label" in cmd:
                raise ActionFailed("could not add label: 'from-app' not found")
            body = open(cmd[cmd.index("--body-file") + 1]).read()
            calls.append(("body", body))
            return "https://github.com/bagi002/daljinski/issues/42\n"
        raise AssertionError(cmd)

    monkeypatch.setattr(fb, "run", fake_run)
    return m, calls, state


def test_redact():
    out = redact("18:67:EF:5A:DC:3A na mojpc kao pera, /home/pera", [("mojpc", "<računar>"), ("pera", "<korisnik>")])
    assert out == "XX:XX:XX:XX:DC:3A na <računar> kao <korisnik>, /home/<korisnik>"


async def test_report_creates_issue_with_logs(mod):
    m, calls, _ = mod
    r = await m.report("bug", "  Pada   kod pretrage ", "opis", {"Telefon": "Pixel"}, "app log 18:67:EF:5A:DC:3A")
    assert r == {"created": True, "url": "https://github.com/bagi002/daljinski/issues/42", "number": 42}
    gh = next(c for c in calls if c[0] == "gh")
    assert gh[gh.index("--title") + 1] == "[Bug] Pada kod pretrage"
    assert ["--label", "bug"] == gh[gh.index("--label"):gh.index("--label") + 2]
    body = next(c[1] for c in calls if c[0] == "body")
    assert "| Telefon | Pixel |" in body and "Log aplikacije" in body and "Log servisa" in body
    assert "18:67:EF:5A" not in body and "mojpc" not in body and "/home/pera" not in body


async def test_report_without_logs(mod):
    m, calls, _ = mod
    await m.report("feature", "Nova stvar", "", None, "tajni log", include_logs=False)
    assert not any(c[0] == "journalctl" for c in calls)
    body = next(c[1] for c in calls if c[0] == "body")
    assert "tajni log" not in body and "<details>" not in body


async def test_missing_labels_retry(mod):
    m, calls, state = mod
    state["gh"] = "nolabel"
    r = await m.report("improvement", "Bolje", "x")
    assert r["created"] and "--label" not in calls[-1]


async def test_fallback_link_when_gh_fails(mod):
    m, _, state = mod
    state["gh"] = "fail"
    r = await m.report("improvement", "Bolje dugme", "opis")
    assert r["created"] is False
    assert r["url"].startswith("https://github.com/bagi002/daljinski/issues/new?")
    assert r["title"] == "[Poboljšanje] Bolje dugme" and r["labels"] == ["improvement", "from-app"]
    assert "Log servisa" in r["body"] and len(r["body"]) <= fb.FALLBACK_BODY
    saved = open(r["saved"]).read()
    assert "Bolje dugme" in saved and "Log servisa" in saved


async def test_bad_args(mod):
    m, _, _ = mod
    with pytest.raises(BadArgs):
        await m.report("pitanje", "Naslov")
    with pytest.raises(BadArgs):
        await m.report("bug", "x")


def test_long_logs_fit_github_limit(mod):
    m, _, _ = mod
    body = m.body("bug", "opis", {}, "a" * 100_000, "b" * 100_000)
    assert len(body) <= 65_536 and "skraćeno" in body
