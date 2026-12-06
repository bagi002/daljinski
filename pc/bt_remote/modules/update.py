"""Modul update: ažuriranje servisa na najnovije izdanje sa GitHub-a, na zahtjev sa telefona.

check   -> koja verzija radi, koja je najnovija na GitHub-u i ima li novije; uz to i link
           na APK tog izdanja, da telefon zna ima li i za sebe novu verziju.
Računar sam provjerava GitHub svakih 5 minuta i spojenim telefonima šalje događaj
update.available (isti podaci kao check) kad se pojavi novo izdanje.
install -> preuzme izvorni kod tog izdanja i pokrene njegov install.sh (isto kao ručno
           ažuriranje). Skripta radi kao zaseban systemd posao, jer restartuje ovaj servis.

Ne instalira se ništa što nije novije od trenutne verzije, i samo iz repozitorija
iz config-a ([update] repo, podrazumijevano bagi002/daljinski).
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import tarfile
import time
import urllib.request
from pathlib import Path

from .. import __version__
from ..errors import ActionFailed, NotReady
from ..module import Module, action
from ..proc import run

DEFAULT_REPO = "bagi002/daljinski"
CHECK_CACHE_S = 120
WATCH_INTERVAL_S = 300
WATCH_FIRST_DELAY_S = 15
# Ime APK-a u izdanju: novo, pa staro (izdanja nose oba).
APK_ASSETS = ("RCLin.apk", "Daljinski.apk")
HTTP_TIMEOUT_S = 20
MAX_DOWNLOAD = 50 * 1024 * 1024
_TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = _TAG_RE.match(text.strip())
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def is_newer(latest: str, current: str) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def _data_dir() -> Path:
    import os

    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "bt-remote"


def _http_get(url: str, limit: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "daljinski-update", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise ActionFailed("preuzimanje je preveliko")
    return data


class UpdateModule(Module):
    name = "update"

    def __init__(self, ctx):
        super().__init__(ctx)
        section = ctx.config.section("update")
        repo = section.get("repo", DEFAULT_REPO)
        self.repo = repo if isinstance(repo, str) and _REPO_RE.match(repo) else DEFAULT_REPO
        self._cache: tuple[float, dict] | None = None
        self._installing = False
        self._announced: str | None = None
        self._watch_task: asyncio.Task | None = None
        self.data_dir = _data_dir()
        # zamjenjivo u testovima
        self.fetch = _http_get

    async def start(self) -> None:
        self._watch_task = asyncio.create_task(self._watch())

    async def stop(self) -> None:
        if self._watch_task:
            self._watch_task.cancel()

    async def _watch(self) -> None:
        await asyncio.sleep(WATCH_FIRST_DELAY_S)
        while True:
            try:
                await self.poll()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log.debug("provjera GitHub-a nije uspjela: %s", e)
            await asyncio.sleep(WATCH_INTERVAL_S)

    async def poll(self) -> None:
        """Svježa provjera GitHub-a; kad je izdanje novo, javi spojenim telefonima."""
        info = await self.check(force=True)
        tag = info["latest"]
        if tag != self._announced:
            self._announced = tag
            self.log.info("najnovije izdanje na GitHub-u: %s", tag)
            self.ctx.emit("update.available", info)

    def _apk_url(self, data: dict) -> str | None:
        assets = [a for a in data.get("assets") or [] if isinstance(a, dict)]
        prefix = f"https://github.com/{self.repo}/"
        for name in APK_ASSETS:
            for a in assets:
                url = a.get("browser_download_url")
                if a.get("name") == name and isinstance(url, str) and url.startswith(prefix):
                    return url
        return None

    async def latest_release(self, force: bool = False) -> dict:
        """{"tag": "v0.9.0", "notes": "...", "apk_url": ...} sa GitHub-a (pamti se 2 min)."""
        now = time.monotonic()
        if not force and self._cache and now - self._cache[0] < CHECK_CACHE_S:
            return self._cache[1]
        url = f"https://api.github.com/repos/{self.repo}/releases/latest"
        try:
            raw = await asyncio.to_thread(self.fetch, url, 2 * 1024 * 1024)
            data = json.loads(raw)
        except ActionFailed:
            raise
        except Exception as e:
            raise ActionFailed(f"ne mogu provjeriti GitHub: {e}") from None
        tag = data.get("tag_name") if isinstance(data, dict) else None
        if not isinstance(tag, str) or parse_version(tag) is None:
            raise ActionFailed("GitHub nije vratio ispravnu verziju")
        info = {"tag": tag, "notes": str(data.get("body") or "")[:2000], "apk_url": self._apk_url(data)}
        self._cache = (now, info)
        return info

    @action("check")
    async def check(self, force: bool = False) -> dict:
        latest = await self.latest_release(force)
        return {
            "current": __version__,
            "latest": latest["tag"].lstrip("v"),
            "available": is_newer(latest["tag"], __version__),
            "notes": latest["notes"],
            "installing": self._installing,
            "apk_url": latest["apk_url"],
        }

    @action("install")
    async def install(self) -> dict:
        """Preuzme i instalira najnovije izdanje. Servis se poslije restartuje (veza kratko pukne)."""
        if self._installing:
            raise NotReady("ažuriranje je već u toku")
        self._cache = None
        latest = await self.latest_release()
        tag = latest["tag"]
        if not is_newer(tag, __version__):
            raise NotReady(f"servis je već najnoviji ({__version__})")
        self._installing = True
        try:
            src = await self._download(tag)
            await self._start_installer(src, tag)
        except BaseException:
            self._installing = False
            raise
        self.log.info("ažuriranje na %s pokrenuto", tag)
        return {"version": tag.lstrip("v"), "started": True}

    async def _download(self, tag: str) -> Path:
        updates = self.data_dir / "updates"
        target = updates / tag
        url = f"https://github.com/{self.repo}/archive/refs/tags/{tag}.tar.gz"
        try:
            data = await asyncio.to_thread(self.fetch, url, MAX_DOWNLOAD)
        except ActionFailed:
            raise
        except Exception as e:
            raise ActionFailed(f"preuzimanje nije uspjelo: {e}") from None

        def unpack() -> Path:
            if updates.exists():
                shutil.rmtree(updates)  # stara preuzimanja ne trebaju
            target.mkdir(parents=True)
            archive = target / "src.tar.gz"
            archive.write_bytes(data)
            with tarfile.open(archive) as tar:
                tar.extractall(target, filter="data")  # bez putanja van foldera i bez linkova napolje
            archive.unlink()
            roots = [p for p in target.iterdir() if p.is_dir()]
            if len(roots) != 1 or not (roots[0] / "pc" / "install" / "install.sh").is_file():
                raise ActionFailed("u preuzetom izdanju nema pc/install/install.sh")
            return roots[0]

        return await asyncio.to_thread(unpack)

    async def _start_installer(self, src: Path, tag: str) -> None:
        log_file = self.data_dir / "update.log"
        script = src / "pc" / "install" / "install.sh"
        # Zaseban systemd posao: install.sh restartuje bt-remote, a to ne smije ugasiti i samu skriptu.
        await run(
            [
                "systemd-run", "--user", "--collect", "--quiet",
                f"--unit=bt-remote-update-{int(time.time())}",
                "--description=RCLin: ažuriranje na " + tag,
                "/bin/bash", "-c", 'exec bash "$0" > "$1" 2>&1 < /dev/null',
                str(script), str(log_file),
            ],
            timeout=15.0,
        )
