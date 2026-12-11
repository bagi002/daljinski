"""Modul github: GitHub u pregledaču na računaru, pretraga repozitorija i kloniranje na radnu površinu.

open    -> otvori github.com (ili dati repozitorij) u Chrome-u na računaru
search  -> repozitoriji sa GitHub-a po upitu (GitHub API; sa `gh` prijavom i privatni)
mine    -> repozitoriji prijavljenog korisnika (treba `gh auth login`)
clone   -> kloniraj repozitorij na radnu površinu, u pozadini; napredak ide događajem github.clone
clones  -> kloniranja od pokretanja servisa (radi, gotovo, greška)
cancel  -> prekini kloniranje

Događaj github.clone: {"id","repo","path","state":"running"|"done"|"error"|"cancelled","progress","percent"?,"error"?}
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from ..errors import ActionFailed, BadArgs, NotReady
from ..module import Module, action
from ..services.chrome import get_chrome
from . import projects

API = "https://api.github.com"
MAX_QUERY = 200
MAX_RESULTS = 30
CLONE_TIMEOUT_S = 30 * 60
EVENT_INTERVAL_S = 0.3

# owner/repo (GitHub), https://host/putanja(.git) ili git@host:putanja(.git)
_SHORT = re.compile(r"^([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})$")
_HTTPS = re.compile(r"^https://[A-Za-z0-9.-]+(?::\d+)?/[A-Za-z0-9._~/-]+$")
_SSH = re.compile(r"^git@[A-Za-z0-9.-]+:[A-Za-z0-9._~/-]+$")
_PERCENT = re.compile(r"(\d{1,3})%")


def parse_repo(spec: str) -> tuple[str, str]:
    """(url za git clone, ime foldera) iz „owner/repo“, https ili ssh adrese."""
    spec = spec.strip()
    if spec.startswith("github.com/"):
        spec = "https://" + spec
    m = _SHORT.match(spec)
    if m:
        name = m.group(2).removesuffix(".git")
        return f"https://github.com/{m.group(1)}/{name}.git", name
    if _HTTPS.match(spec) or _SSH.match(spec):
        path = spec.split(":", 1)[1] if spec.startswith("git@") else urllib.parse.urlsplit(spec).path
        parts = [p for p in path.split("/") if p]
        if not parts:
            raise BadArgs("u adresi nema imena repozitorija")
        # https://github.com/owner/repo/tree/main -> owner/repo
        if "github.com" in spec and len(parts) > 2 and not spec.startswith("git@"):
            parts = parts[:2]
            spec = f"https://github.com/{parts[0]}/{parts[1]}"
        name = parts[-1].removesuffix(".git")
        if not name or name.startswith(".") or name.startswith("-"):
            raise BadArgs("neispravno ime repozitorija")
        url = spec if spec.endswith(".git") or spec.startswith("git@") else spec.rstrip("/") + ".git"
        return url, name
    raise BadArgs("upiši vlasnik/repozitorij (npr. torvalds/linux) ili adresu repozitorija")


def desktop_dir() -> Path:
    """Radna površina (XDG_DESKTOP_DIR), inače ~/Desktop."""
    home = projects.HOME
    try:
        for line in (home / ".config/user-dirs.dirs").read_text().splitlines():
            if line.startswith("XDG_DESKTOP_DIR="):
                value = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home))
                path = Path(value)
                if path.is_dir() and (path == home or home in path.parents):
                    return path
    except OSError:
        pass
    return home / "Desktop"


def _repo_item(r: dict) -> dict:
    return {
        "full_name": str(r.get("full_name", "")),
        "description": str(r.get("description") or "")[:300],
        "stars": int(r.get("stargazers_count") or 0),
        "language": str(r.get("language") or ""),
        "private": bool(r.get("private")),
        "url": str(r.get("html_url", "")),
        "updated": str(r.get("pushed_at") or r.get("updated_at") or ""),
    }


class GithubModule(Module):
    name = "github"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.jobs: dict[str, dict] = {}
        self._procs: dict[str, asyncio.subprocess.Process] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._token: tuple[float, str | None] | None = None

    async def stop(self) -> None:
        for job_id in list(self._procs):
            await self.cancel(job_id)

    # --- GitHub API ---------------------------------------------------------------

    async def _gh_token(self) -> str | None:
        """Token prijave iz `gh` (ako je korisnik prijavljen); pamti se 5 min."""
        if self._token and time.monotonic() - self._token[0] < 300:
            return self._token[1]
        token = None
        if shutil.which("gh"):
            try:
                proc = await asyncio.create_subprocess_exec(
                    "gh", "auth", "token", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                )
                out, _ = await asyncio.wait_for(proc.communicate(), 10)
                if proc.returncode == 0 and out.strip():
                    token = out.decode().strip()
            except (OSError, asyncio.TimeoutError):
                pass
        self._token = (time.monotonic(), token)
        return token

    async def _api(self, path: str) -> Any:
        token = await self._gh_token()

        def get() -> Any:
            req = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "rclin"})
            if token:
                req.add_header("Authorization", f"Bearer {token}")
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read())

        try:
            return await asyncio.to_thread(get)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise NotReady("GitHub je privremeno ograničio pretrage; pokušaj za minut (ili se prijavi: gh auth login)") from None
            if e.code == 401:
                raise NotReady("prijava na GitHub nije važeća (gh auth login)") from None
            raise ActionFailed(f"GitHub je vratio grešku {e.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ActionFailed(f"GitHub nije dostupan: {getattr(e, 'reason', e)}") from None

    # --- akcije -------------------------------------------------------------------

    @action("open")
    async def open(self, repo: str | None = None) -> dict:
        """github.com u Chrome-u na računaru; sa `repo` (owner/repo ili adresa) ta stranica."""
        url = "https://github.com"
        if repo:
            clone_url, _ = parse_repo(repo)
            if not clone_url.startswith("https://github.com/"):
                raise BadArgs("to nije GitHub repozitorij")
            url = clone_url.removesuffix(".git")
        chrome = get_chrome(self.ctx)
        launched = await chrome.ensure_running(url)
        if not launched:
            await chrome.navigate(url)
        await chrome.set_window_state("maximized")
        await chrome.bring_to_front()
        return {"url": url}

    @action("search")
    async def search(self, query: str) -> dict:
        query = query.strip()
        if not query:
            raise BadArgs("upit je prazan")
        if len(query) > MAX_QUERY:
            raise BadArgs(f"upit je duži od {MAX_QUERY} znakova")
        data = await self._api(f"/search/repositories?q={urllib.parse.quote(query)}&per_page={MAX_RESULTS}")
        return {"repos": [_repo_item(r) for r in (data.get("items") or []) if isinstance(r, dict)]}

    @action("mine")
    async def mine(self) -> dict:
        if await self._gh_token() is None:
            raise NotReady("na računaru nisi prijavljen na GitHub (u terminalu: gh auth login)")
        data = await self._api(f"/user/repos?sort=pushed&per_page={MAX_RESULTS}")
        return {"repos": [_repo_item(r) for r in data if isinstance(r, dict)]}

    @action("clones")
    async def clones(self) -> dict:
        return {"clones": list(self.jobs.values())[-20:], "desktop": str(desktop_dir())}

    @action("clone")
    async def clone(self, repo: str) -> dict:
        url, name = parse_repo(repo)
        target = desktop_dir() / name
        if target.exists():
            if (target / ".git").exists():
                job = {"id": uuid.uuid4().hex[:8], "repo": repo.strip(), "path": str(target), "state": "done",
                       "progress": "već postoji na radnoj površini", "existed": True}
                self.jobs[job["id"]] = job
                projects.remember_recent(target)
                self.ctx.emit("github.clone", job)
                return job
            raise NotReady(f"na radnoj površini već postoji folder {name}")
        if any(j["state"] == "running" and j["path"] == str(target) for j in self.jobs.values()):
            raise NotReady(f"{name} se već klonira")
        if shutil.which("git") is None:
            raise NotReady("git nije instaliran na računaru")
        target.parent.mkdir(parents=True, exist_ok=True)
        job = {"id": uuid.uuid4().hex[:8], "repo": repo.strip(), "path": str(target), "state": "running", "progress": "počinjem…"}
        self.jobs[job["id"]] = job
        self._tasks[job["id"]] = asyncio.get_running_loop().create_task(self._run_clone(job, url, target))
        self.log.info("kloniram %s u %s", url, target)
        self.ctx.emit("github.clone", job)
        return job

    @action("cancel")
    async def cancel(self, id: str) -> None:
        proc = self._procs.get(id)
        job = self.jobs.get(id)
        if proc is None or job is None:
            raise NotReady("to kloniranje više ne radi")
        job["state"] = "cancelled"
        if proc.returncode is None:
            proc.kill()

    async def _run_clone(self, job: dict, url: str, target: Path) -> None:
        cmd = ["git"]
        if url.startswith("https://github.com/") and await self._gh_token():
            # Privatni repozitoriji: git uzima prijavu iz gh-a.
            cmd += ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
        cmd += ["clone", "--progress", "--", url, str(target)]
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND="ssh -o BatchMode=yes")
        last_emit = 0.0
        tail: list[str] = []
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE, env=env,
            )
            self._procs[job["id"]] = proc
            assert proc.stderr is not None
            buf = b""

            async def read() -> None:
                nonlocal buf, last_emit
                while True:
                    chunk = await proc.stderr.read(4096)
                    if not chunk:
                        return
                    buf += chunk
                    parts = re.split(rb"[\r\n]", buf)
                    buf = parts.pop()
                    for raw in parts:
                        line = raw.decode(errors="replace").strip()
                        if not line:
                            continue
                        tail.append(line)
                        del tail[:-20]
                        job["progress"] = line[:200]
                        m = _PERCENT.search(line)
                        if m:
                            job["percent"] = min(100, int(m.group(1)))
                    if time.monotonic() - last_emit > EVENT_INTERVAL_S:
                        last_emit = time.monotonic()
                        self.ctx.emit("github.clone", job)

            await asyncio.wait_for(read(), CLONE_TIMEOUT_S)
            code = await proc.wait()
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            code = -1
            tail.append(f"kloniranje nije završeno za {CLONE_TIMEOUT_S // 60} min")
        except OSError as e:
            code = -1
            tail.append(str(e))
        finally:
            self._procs.pop(job["id"], None)
            self._tasks.pop(job["id"], None)
        if job["state"] == "cancelled" or code != 0:
            if job["state"] != "cancelled":
                job["state"] = "error"
                err = [x for x in tail if x.lower().startswith(("fatal", "error", "remote:"))] or tail[-3:]
                job["error"] = "\n".join(err)[:1000] or f"git je izašao sa greškom {code}"
            shutil.rmtree(target, ignore_errors=True)
            self.log.info("kloniranje %s: %s", url, job["state"])
        else:
            job["state"] = "done"
            job["progress"] = "gotovo"
            job["percent"] = 100
            projects.remember_recent(target)
            self.log.info("kloniran %s u %s", url, target)
        self.ctx.emit("github.clone", job)
