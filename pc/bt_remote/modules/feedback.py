"""Modul feedback: prijava greške, poboljšanja ili nove funkcije sa telefona, kao issue na GitHub-u.

report -> napravi issue (preko `gh`, ako je na računaru prijavljen na GitHub) sa opisom,
          podacima o telefonu i računaru i, po želji, logovima aplikacije i servisa.
          Ako `gh` ne radi, vrati gotov naslov i opis (sa logovima), pa ga telefon pošalje
          sam svojim ključem; uz to i link na formular (bez logova) ako ni to ne može, a
          cijelu prijavu sačuva u ~/.local/share/bt-remote/reports/.

Issue je javan, pa se iz logova uklanjaju Bluetooth adrese (ostaju zadnja dva bajta),
ime računara i korisničko ime.
"""

from __future__ import annotations

import asyncio
import getpass
import platform
import re
import socket
import tempfile
import time
import urllib.parse
from pathlib import Path

from .. import __version__
from ..errors import ActionFailed, BadArgs
from ..module import Module, action
from ..proc import run
from .update import DEFAULT_REPO, _REPO_RE, _data_dir

KINDS = {
    "bug": ("Bug", "bug"),
    "improvement": ("Poboljšanje", "improvement"),
    "feature": ("Nova funkcija", "feature"),
}
FROM_APP_LABEL = "from-app"
MAX_TITLE = 200
MAX_DESCRIPTION = 20_000
MAX_APP_LOG = 40_000
PC_LOG_LINES = 300
# GitHub prima do 65536 znakova u opisu issue-a.
MAX_BODY = 60_000
MAX_URL_BODY = 6_000
# Opis koji se vraća telefonu (poruka sa računara mora ostati ispod ~64 KB).
FALLBACK_BODY = 40_000
_MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){4}([0-9A-Fa-f]{2}:[0-9A-Fa-f]{2})\b")
_ISSUE_URL_RE = re.compile(r"https://github\.com/\S+/issues/(\d+)")


def redact(text: str, names: list[tuple[str, str]] | None = None) -> str:
    """Skloni lične podatke iz logova koji idu u javni issue."""
    text = _MAC_RE.sub(r"XX:XX:XX:XX:\1", text)
    for name, replacement in names or []:
        if name and len(name) >= 3:
            text = re.sub(rf"\b{re.escape(name)}\b", replacement, text)
    return text


def _fence(text: str) -> str:
    """Kod-blok koji se ne može „zatvoriti“ iznutra."""
    return "```text\n" + text.replace("```", "'''") + "\n```"


def _tail(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return "…(skraćeno)…\n" + text[-limit:]


def _os_name() -> str:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip('"')
    except OSError:
        pass
    return platform.platform()


class FeedbackModule(Module):
    name = "feedback"

    def __init__(self, ctx):
        super().__init__(ctx)
        repo = ctx.config.section("update").get("repo", DEFAULT_REPO)
        self.repo = repo if isinstance(repo, str) and _REPO_RE.match(repo) else DEFAULT_REPO
        self.reports_dir = _data_dir() / "reports"
        self._names = [(socket.gethostname(), "<računar>"), (getpass.getuser(), "<korisnik>")]

    async def pc_logs(self) -> str:
        parts = []
        try:
            parts.append(await run(
                ["journalctl", "--user", "-u", "bt-remote", "-n", str(PC_LOG_LINES), "--no-pager", "-o", "short-iso"],
                timeout=10.0,
            ))
        except ActionFailed as e:
            parts.append(f"(journalctl: {e.message})")
        update_log = _data_dir() / "update.log"
        if update_log.is_file():
            parts.append("--- update.log ---\n" + _tail(update_log.read_text(errors="replace"), 4_000))
        return "\n".join(parts)

    def body(self, kind: str, description: str, app_info: dict, app_log: str, pc_log: str, limit: int = MAX_BODY) -> str:
        label, _ = KINDS[kind]
        info = [
            ("Vrsta", label),
            ("Servis na računaru", __version__),
            ("Sistem računara", _os_name()),
        ] + [(str(k), str(v)) for k, v in app_info.items()]
        lines = [description.strip() or "(bez opisa)", "", "---", "_Prijavljeno iz aplikacije RCLin._", ""]
        lines += ["| | |", "|---|---|"] + [f"| {k} | {str(v).replace('|', '/')} |" for k, v in info]
        text = "\n".join(lines)
        room = limit - len(text) - 400
        logs = []
        for title, log in (("Log aplikacije (telefon)", app_log), ("Log servisa (računar)", pc_log)):
            if log.strip():
                logs.append((title, redact(log, self._names)))
        if logs:
            share = max(room // len(logs), 1_000)
            for title, log in logs:
                text += f"\n\n<details><summary>{title}</summary>\n\n{_fence(_tail(log, share))}\n\n</details>"
        return text

    @action("report")
    async def report(
        self,
        kind: str,
        title: str,
        description: str = "",
        app_info: dict | None = None,
        app_log: str = "",
        include_logs: bool = True,
    ) -> dict:
        if kind not in KINDS:
            raise BadArgs("vrsta mora biti bug, improvement ili feature")
        title = " ".join(title.split())
        if not 3 <= len(title) <= MAX_TITLE:
            raise BadArgs(f"naslov mora imati 3 do {MAX_TITLE} znakova")
        description = description[:MAX_DESCRIPTION]
        label, gh_label = KINDS[kind]
        pc_log = await self.pc_logs() if include_logs else ""
        body = self.body(kind, description, app_info or {}, app_log[-MAX_APP_LOG:] if include_logs else "", pc_log)
        full_title = f"[{label}] {title}"
        try:
            url = await self._create_issue(full_title, body, [gh_label, FROM_APP_LABEL])
        except ActionFailed as e:
            self.log.warning("issue nije napravljen preko gh: %s", e.message)
            saved = await asyncio.to_thread(self._save, full_title, body)
            short = self.body(kind, description, app_info or {}, "", "")[:MAX_URL_BODY]
            query = urllib.parse.urlencode({"title": full_title, "body": short, "labels": gh_label})
            return {
                "created": False,
                "url": f"https://github.com/{self.repo}/issues/new?{query}",
                "saved": str(saved),
                "reason": e.message,
                # Gotov opis sa logovima: telefon ga može sam poslati na GitHub (svojim ključem).
                "title": full_title,
                "labels": [gh_label, FROM_APP_LABEL],
                "body": self.body(
                    kind, description, app_info or {}, app_log[-MAX_APP_LOG:] if include_logs else "", pc_log, FALLBACK_BODY,
                ),
            }
        m = _ISSUE_URL_RE.search(url)
        self.log.info("prijava poslana: %s", url)
        return {"created": True, "url": url, "number": int(m.group(1)) if m else None}

    async def _create_issue(self, title: str, body: str, labels: list[str]) -> str:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write(body)
            path = f.name
        try:
            base = ["gh", "issue", "create", "--repo", self.repo, "--title", title, "--body-file", path]
            try:
                out = await run(base + [arg for lb in labels for arg in ("--label", lb)], timeout=25.0)
            except ActionFailed as e:
                if "label" not in e.message.lower():
                    raise
                out = await run(base, timeout=25.0)  # oznake ne postoje u repou: bez njih
        finally:
            Path(path).unlink(missing_ok=True)
        url = out.strip().splitlines()[-1] if out.strip() else ""
        if not _ISSUE_URL_RE.search(url):
            raise ActionFailed(f"gh nije vratio link na issue: {out.strip()[:200]}")
        return url

    def _save(self, title: str, body: str) -> Path:
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        path = self.reports_dir / f"{time.strftime('%Y%m%d-%H%M%S')}.md"
        path.write_text(f"# {title}\n\n{body}\n")
        return path
