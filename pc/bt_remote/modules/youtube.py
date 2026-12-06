"""Modul youtube: YouTube preko cijelog ekrana, pretraga sa telefona, puštanje i kontrola videa.

Pretraga ide preko yt-dlp (bez API ključa), pa telefon dobija čistu listu, a Chrome
paralelno prikaže iste rezultate na ekranu. Video se kontroliše preko standardnog
<video> elementa na stranici, a sva JS logika je ovdje u konstantama, da se lako
popravi kad YouTube promijeni stranicu.

Dok je neki klijent spojen i otvoren je video, svake ~1 s se šalje događaj youtube.state.
"""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
import urllib.parse
from typing import Any

from ..errors import ActionFailed, BadArgs, NotReady
from ..module import Module, action
from ..services.chrome import get_chrome

HOME_URL = "https://www.youtube.com"
# Google prijava koja se poslije vrati na YouTube.
SIGN_IN_URL = "https://accounts.google.com/ServiceLogin?service=youtube&passive=true&continue=" + urllib.parse.quote(
    "https://www.youtube.com/signin?action_handle_signin=true&next=%2F", safe=""
)
# Kolačići koje YouTube ima samo kad je neko prijavljen.
SIGNED_IN_COOKIES = ("LOGIN_INFO", "SID", "__Secure-3PSID")
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
MAX_QUERY = 200

# Stanje videa ili null ako nije otvorena watch stranica.
STATE_JS = r"""
(() => {
  if (!location.pathname.startsWith('/watch')) return null;
  const v = document.querySelector('#movie_player video') || document.querySelector('video');
  if (!v) return null;
  const player = document.querySelector('#movie_player');
  const h1 = document.querySelector('h1.ytd-watch-metadata, #title h1, h1.title');
  const title = (h1 && h1.textContent.trim()) || document.title.replace(/ - YouTube$/, '');
  return {
    video_id: new URLSearchParams(location.search).get('v'),
    title: title,
    position_s: Math.round(v.currentTime * 10) / 10,
    duration_s: isFinite(v.duration) ? Math.round(v.duration * 10) / 10 : null,
    paused: v.paused,
    ended: v.ended,
    fullscreen: !!document.fullscreenElement,
    ad: !!(player && player.classList.contains('ad-showing')),
    quality: (player && player.getPlaybackQualityLabel && player.getPlaybackQualityLabel()) || null,
  };
})()
"""

TOGGLE_PAUSE_JS = r"""
(async () => {
  const v = document.querySelector('#movie_player video') || document.querySelector('video');
  if (!v) return false;
  if (v.paused || v.ended) { await v.play(); } else { v.pause(); }
  return true;
})()
"""

PLAY_JS = r"""
(async () => {
  const v = document.querySelector('#movie_player video') || document.querySelector('video');
  if (!v) return false;
  if (v.paused) { try { await v.play(); } catch (e) { return false; } }
  return true;
})()
"""

# %s = nova pozicija u sekundama (već ograničena u Python-u)
SEEK_JS = r"""
(() => {
  const v = document.querySelector('#movie_player video') || document.querySelector('video');
  if (!v) return false;
  v.currentTime = %s;
  return true;
})()
"""

# Klik na dugme za fullscreen u plejeru (YouTube tako ažurira i svoj UI).
FULLSCREEN_BUTTON_JS = r"""
(() => {
  const b = document.querySelector('#movie_player .ytp-fullscreen-button');
  if (!b) return false;
  b.click();
  return true;
})()
"""

# Rezultati pretrage iz podataka od kojih YouTube pravi stranicu (window.ytInitialData).
# Tako telefon dobija tačno ono što je na ekranu računara, istim redoslijedom.
# Vraća null dok stranica za traženi upit nije učitana.
RESULTS_DATA_JS = r"""
((expected) => {
  if (!location.pathname.startsWith('/results')) return null;
  if (new URLSearchParams(location.search).get('search_query') !== expected) return null;
  const d = window.ytInitialData;
  if (!d || !d.contents) return null;
  const text = t => t ? (t.simpleText || (t.runs || []).map(r => r.text).join('')) : '';
  const videos = []; let corrected = null, showingCorrected = false;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 40) return;
    if (Array.isArray(o)) { for (const x of o) walk(x, depth + 1); return; }
    for (const [k, v] of Object.entries(o)) {
      if (k === 'videoRenderer' && v && v.videoId) {
        const overlays = JSON.stringify(v.thumbnailOverlays || []) + JSON.stringify(v.badges || []);
        videos.push({
          id: v.videoId,
          title: text(v.title),
          channel: text(v.ownerText || v.longBylineText),
          duration: text(v.lengthText),
          live: /LIVE_NOW|"style":"LIVE"/.test(overlays),
        });
        continue;
      }
      if (k === 'showingResultsForRenderer' && v) { corrected = text(v.correctedQuery); showingCorrected = true; }
      if (k === 'didYouMeanRenderer' && v && !corrected) { corrected = text(v.correctedQuery); }
      walk(v, depth + 1);
    }
  };
  walk(d.contents, 0);
  return {corrected: corrected || null, showing_corrected: showingCorrected, videos: videos};
})(%s)
"""

# Preskakanje reklame: dugme "Preskoči" ako postoji, inače se reklama premota do kraja.
# Vraća "button", "seek" ili null (nema reklame).
SKIP_AD_JS = r"""
(() => {
  const player = document.querySelector('#movie_player');
  if (!player || !player.classList.contains('ad-showing')) return null;
  const sel = '.ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern, .ytp-ad-skip-button-slot button';
  const btn = [...player.querySelectorAll(sel)].find(b => b.offsetParent !== null);
  if (btn) { btn.click(); return 'button'; }
  const v = player.querySelector('video');
  if (v && isFinite(v.duration) && v.duration > 0) { v.currentTime = v.duration; return 'seek'; }
  return null;
})()
"""

# Sljedeći video (isto kao Shift+N): dugme u plejeru. Vraća false ako ga nema.
NEXT_JS = r"""
(() => {
  const b = document.querySelector('#movie_player .ytp-next-button');
  if (b && b.getAttribute('aria-disabled') !== 'true') { b.click(); return true; }
  const p = document.querySelector('#movie_player');
  if (p && p.nextVideo) { p.nextVideo(); return true; }
  return false;
})()
"""

# Ponuđeni kvaliteti: [{id, label}], trenutni i izabrani ("auto" ili id).
QUALITY_JS = r"""
(() => {
  const p = document.querySelector('#movie_player');
  if (!p || !p.getAvailableQualityData) return null;
  const list = p.getAvailableQualityData().filter(q => q.isPlayable !== false)
    .map(q => ({id: q.quality, label: q.qualityLabel}));
  return {
    current: p.getPlaybackQuality(),
    current_label: p.getPlaybackQualityLabel ? p.getPlaybackQualityLabel() : null,
    preferred: p.getPreferredQuality ? p.getPreferredQuality() : 'auto',
    available: list,
  };
})()
"""

# %s = id kvaliteta kao JSON string ('auto', 'hd1080', ...). YouTube ga pamti i za sljedeće videe.
SET_QUALITY_JS = r"""
((q) => {
  const p = document.querySelector('#movie_player');
  if (!p || !p.setPlaybackQualityRange) return false;
  p.setPlaybackQualityRange(q, q);
  if (q !== 'auto' && p.setPlaybackQuality) p.setPlaybackQuality(q);
  return true;
})(%s)
"""

QUALITY_ID_RE = re.compile(r"^(auto|hd\d{3,4}|highres|large|medium|small|tiny)$")

EXIT_FULLSCREEN_JS = "document.fullscreenElement ? (document.exitFullscreen(), true) : false"

BLUR_JS = "document.activeElement && document.activeElement.blur && document.activeElement.blur(), true"


def clamp_position(position: float, duration: float | None) -> float:
    position = max(0.0, position)
    if duration:
        position = min(position, max(0.0, duration - 0.5))
    return round(position, 1)


def parse_duration(text: str) -> int | None:
    """'1:02:05' -> 3725, '4:05' -> 245, ostalo (npr. 'UŽIVO') -> None"""
    parts = text.strip().split(":")
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def convert_page_videos(videos: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Videi pročitani sa YouTube stranice -> isti format kao convert_results."""
    results, seen = [], set()
    for v in videos:
        vid = v.get("id") or ""
        if not VIDEO_ID_RE.match(vid) or vid in seen:
            continue
        seen.add(vid)
        results.append({
            "id": vid,
            "title": v.get("title") or "",
            "channel": v.get("channel") or "",
            "duration_s": parse_duration(v.get("duration") or ""),
            "live": bool(v.get("live")),
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
        })
        if len(results) >= limit:
            break
    return results


def search_youtube(query: str, limit: int) -> list[dict[str, Any]]:
    """Blokirajući poziv (ide u thread): pretraga preko yt-dlp."""
    from yt_dlp import YoutubeDL

    opts = {"extract_flat": "in_playlist", "quiet": True, "no_warnings": True, "skip_download": True}
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    return convert_results(info.get("entries") or [])


def convert_results(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """yt-dlp rezultati -> format za telefon. Preskače kanale, playliste i sl."""
    results = []
    for e in entries:
        vid = e.get("id")
        if not vid or not VIDEO_ID_RE.match(vid) or e.get("ie_key", "Youtube") != "Youtube":
            continue
        duration = e.get("duration")
        results.append({
            "id": vid,
            "title": e.get("title") or "",
            "channel": e.get("channel") or e.get("uploader") or "",
            "duration_s": int(duration) if duration else None,
            "live": e.get("live_status") == "is_live",
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
        })
    return results


class YoutubeModule(Module):
    name = "youtube"

    def __init__(self, ctx):
        super().__init__(ctx)
        cfg = ctx.config.section("youtube")
        self.search_timeout_s = float(cfg.get("search_timeout_s", 15))
        self.state_interval_s = float(cfg.get("state_interval_s", 1.0))
        self.video_wait_s = float(cfg.get("video_wait_s", 15))
        self._state_task: asyncio.Task[None] | None = None

    @property
    def chrome(self):
        return get_chrome(self.ctx)

    async def start(self) -> None:
        self._state_task = asyncio.create_task(self._state_loop())

    async def stop(self) -> None:
        if self._state_task is not None:
            self._state_task.cancel()
            await asyncio.gather(self._state_task, return_exceptions=True)

    # --- pomoćno -------------------------------------------------------------

    async def _show_youtube(self, url: str) -> None:
        """Otvara url u Chrome-u (pokreće ga ako treba), prozor preko cijelog ekrana."""
        launched = await self.chrome.ensure_running(url)
        if not launched:
            await self.chrome.navigate(url)
        await self.chrome.set_window_state("fullscreen")
        await self.chrome.bring_to_front()

    async def _read_state(self) -> dict[str, Any] | None:
        return await self.chrome.evaluate(STATE_JS)

    async def _require_video(self) -> dict[str, Any]:
        state = await self._read_state()
        if state is None:
            raise NotReady("nijedan video nije otvoren")
        return state

    async def _wait_for_video(self, video_id: str) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + self.video_wait_s
        while True:
            state = await self._read_state()
            if state and state.get("video_id") == video_id and state.get("duration_s"):
                return state
            if asyncio.get_running_loop().time() > deadline:
                raise ActionFailed(f"video se nije učitao za {self.video_wait_s:g} s")
            await asyncio.sleep(0.3)

    async def _set_player_fullscreen(self, on: bool) -> None:
        state = await self._require_video()
        if state["fullscreen"] == on:
            return
        if not on:
            await self.chrome.evaluate(EXIT_FULLSCREEN_JS)
        elif not await self.chrome.evaluate(FULLSCREEN_BUTTON_JS):
            # rezerva: YouTube prečica "f" (fokus ne smije biti u polju za pretragu)
            await self.chrome.evaluate(BLUR_JS)
            await self.chrome.press_key("f")
        for _ in range(10):
            await asyncio.sleep(0.15)
            if (await self._require_video())["fullscreen"] == on:
                return
        self.log.warning("plejer nije prešao u traženo fullscreen stanje (%s)", on)

    async def _state_loop(self) -> None:
        """Šalje youtube.state dok je neko spojen i otvoren je video. Ne pokreće Chrome."""
        last_error = None
        while True:
            await asyncio.sleep(self.state_interval_s)
            if self.ctx.client_count == 0:
                continue
            try:
                if not await self.chrome.connect_if_running():
                    continue
                state = await self._read_state()
                if state is not None:
                    self.ctx.emit("youtube.state", state)
                last_error = None
            except asyncio.CancelledError:
                raise
            except Exception as e:  # stanje je "best effort", ne smije srušiti petlju
                if str(e) != last_error:
                    self.log.debug("youtube.state nije pročitano: %s", e)
                    last_error = str(e)

    # --- akcije --------------------------------------------------------------

    @action("open")
    async def open(self) -> dict:
        """YouTube početna stranica preko cijelog ekrana."""
        await self._show_youtube(HOME_URL)
        return {"url": HOME_URL}

    @action("search")
    async def search(self, query: str, limit: int = 15) -> dict:
        query = query.strip()
        if not query:
            raise BadArgs("upit za pretragu je prazan")
        if len(query) > MAX_QUERY:
            raise BadArgs(f"upit je duži od {MAX_QUERY} znakova")
        if not 1 <= limit <= 50:
            raise BadArgs("limit mora biti 1-50")

        results_url = f"{HOME_URL}/results?search_query={urllib.parse.quote_plus(query)}"
        corrected = None
        results: list[dict[str, Any]] = []
        page = None
        try:
            await self._show_youtube(results_url)
            page = await self._read_results_page(query)
        except Exception as e:
            self.log.warning("ne mogu pročitati YouTube stranicu, koristim yt-dlp: %s", e)
        if page:
            results = convert_page_videos(page.get("videos") or [], limit)
            if page.get("showing_corrected"):
                corrected = page.get("corrected")  # YouTube prikazuje rezultate za ispravljen upit
        if not results:
            # Rezerva: yt-dlp (radi i kad Chrome ne može); za pogrešno napisan upit
            # pokušaj i sa ispravkom koju je YouTube ponudio.
            results = await self._ytdlp_search(query, limit)
            suggestion = (page or {}).get("corrected")
            if not results and suggestion and suggestion.lower() != query.lower():
                results = await self._ytdlp_search(suggestion, limit)
                if results:
                    corrected = suggestion
                    try:  # i na računaru prikaži rezultate za ispravljen upit
                        await self.chrome.navigate(f"{HOME_URL}/results?search_query={urllib.parse.quote_plus(suggestion)}")
                    except Exception as e:
                        self.log.warning("ne mogu otvoriti ispravljenu pretragu: %s", e)
            self.log.info("pretraga '%s': rezultati preko yt-dlp (%d)", query, len(results))
        return {"query": query, "corrected_query": corrected, "results": results}

    async def _ytdlp_search(self, query: str, limit: int) -> list[dict[str, Any]]:
        try:
            return await asyncio.wait_for(asyncio.to_thread(search_youtube, query, limit), self.search_timeout_s)
        except TimeoutError:
            raise ActionFailed(f"YouTube pretraga nije završena za {self.search_timeout_s:g} s") from None
        except Exception as e:
            raise ActionFailed(f"YouTube pretraga nije uspjela: {e}") from None

    async def _read_results_page(self, query: str) -> dict[str, Any] | None:
        """Čeka da se stranica sa rezultatima za `query` učita (do ~8 s) i čita listu."""
        script = RESULTS_DATA_JS % json.dumps(query)
        for _ in range(32):
            page = await self.chrome.evaluate(script)
            if page is not None:
                return page
            await asyncio.sleep(0.25)
        return None

    @action("play")
    async def play(self, id: str, start_s: int = 0) -> dict:
        """start_s: početak u sekundama (iz linka ?t=). Ide u URL, pa ga YouTube primijeni
        i kad prije videa krene reklama."""
        if not VIDEO_ID_RE.match(id):
            raise BadArgs("neispravan id videa")
        if not 0 <= start_s <= 7 * 24 * 3600:
            raise BadArgs("start_s mora biti 0 ili više sekundi")
        url = f"{HOME_URL}/watch?v={id}" + (f"&t={start_s}s" if start_s else "")
        await self._show_youtube(url)
        await self._wait_for_video(id)
        await self.chrome.evaluate(PLAY_JS, await_promise=True)
        await self._set_player_fullscreen(True)
        return await self._require_video()

    @action("toggle_pause")
    async def toggle_pause(self) -> dict:
        await self._require_video()
        await self.chrome.evaluate(TOGGLE_PAUSE_JS, await_promise=True)
        await asyncio.sleep(0.1)
        return await self._require_video()

    @action("seek")
    async def seek(self, delta_s: float) -> dict:
        state = await self._require_video()
        return await self._seek_to(state, state["position_s"] + delta_s)

    @action("seek_to")
    async def seek_to(self, position_s: float) -> dict:
        state = await self._require_video()
        return await self._seek_to(state, position_s)

    async def _seek_to(self, state: dict[str, Any], position: float) -> dict:
        if state.get("ad"):
            raise NotReady("reklama je u toku, premotavanje nije moguće")
        target = clamp_position(position, state.get("duration_s"))
        await self.chrome.evaluate(SEEK_JS % repr(target))
        await asyncio.sleep(0.1)
        return await self._require_video()

    @action("fullscreen")
    async def fullscreen(self, on: bool) -> dict:
        await self._set_player_fullscreen(on)
        return await self._require_video()

    @action("skip_ad")
    async def skip_ad(self) -> dict:
        """Preskače reklamu koja je u toku."""
        await self._require_video()
        method = await self.chrome.evaluate(SKIP_AD_JS)
        if method is None:
            raise NotReady("trenutno nema reklame")
        self.log.info("reklama preskočena (%s)", method)
        await asyncio.sleep(0.5)
        return {"method": method, **await self._require_video()}

    @action("next")
    async def next(self) -> dict:
        """Sljedeći video (kao Shift+N na YouTube-u)."""
        state = await self._require_video()
        if not await self.chrome.evaluate(NEXT_JS):
            raise NotReady("YouTube ne nudi sljedeći video")
        new = await self._wait_for_change(state["video_id"])
        if new is None:
            raise ActionFailed("sljedeći video se nije otvorio")
        await self.chrome.evaluate(PLAY_JS, await_promise=True)
        if state.get("fullscreen") and not new.get("fullscreen"):
            await self._set_player_fullscreen(True)
        return await self._require_video()

    async def _wait_for_change(self, old_id: str | None) -> dict[str, Any] | None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.video_wait_s
        while loop.time() < deadline:
            await asyncio.sleep(0.3)
            state = await self._read_state()
            if state and state.get("video_id") and state["video_id"] != old_id:
                return state
        return None

    @action("quality")
    async def quality(self) -> dict:
        """Kvaliteti koje trenutni video nudi i koji je izabran."""
        await self._require_video()
        data = await self.chrome.evaluate(QUALITY_JS)
        if not data:
            raise NotReady("plejer još nije spreman")
        return data

    @action("set_quality")
    async def set_quality(self, quality: str) -> dict:
        """'auto' ili id iz youtube.quality (npr. 'hd1080'); YouTube ga pamti za sljedeće videe."""
        if not QUALITY_ID_RE.match(quality):
            raise BadArgs("neispravan kvalitet")
        await self._require_video()
        data = await self.chrome.evaluate(QUALITY_JS)
        if not data:
            raise NotReady("plejer još nije spreman")
        if quality != "auto" and quality not in {q["id"] for q in data["available"]}:
            raise BadArgs("ovaj video nema taj kvalitet")
        await self.chrome.evaluate(SET_QUALITY_JS % json.dumps(quality))
        await asyncio.sleep(0.3)
        return await self.chrome.evaluate(QUALITY_JS) or data

    @action("close")
    async def close(self) -> dict:
        """Zatvara YouTube na računaru (Chrome prozor daljinskog; obični Chrome se ne dira)."""
        return {"closed": await self.chrome.close_browser()}

    @action("account")
    async def account(self) -> dict:
        """Da li je Chrome daljinskog prijavljen na Google nalog (YouTube kolačići)."""
        if await self.chrome.connect_if_running():
            res = await self.chrome.page_call("Network.getCookies", {"urls": ["https://www.youtube.com/"]})
            names = {c.get("name") for c in res.get("cookies", [])}
            return {"signed_in": any(n in names for n in SIGNED_IN_COOKIES)}
        return {"signed_in": await asyncio.to_thread(self._signed_in_on_disk)}

    def _signed_in_on_disk(self) -> bool:
        """Chrome ne radi: pogledaj kolačiće u profilu (imena nisu šifrovana)."""
        db = self.chrome.profile_dir / "Default" / "Cookies"
        if not db.is_file():
            return False
        # Chrome vrijeme: mikrosekunde od 1601-01-01
        now = int((time.time() + 11644473600) * 1_000_000)
        try:
            con = sqlite3.connect(f"file:{db}?immutable=1", uri=True)
            try:
                row = con.execute(
                    "SELECT 1 FROM cookies WHERE host_key LIKE '%youtube.com' AND name IN (?, ?, ?)"
                    " AND (expires_utc = 0 OR expires_utc > ?) LIMIT 1",
                    (*SIGNED_IN_COOKIES, now),
                ).fetchone()
            finally:
                con.close()
        except sqlite3.Error as e:
            self.log.debug("ne mogu pročitati kolačiće: %s", e)
            return False
        return row is not None

    @action("sign_in")
    async def sign_in(self) -> dict:
        """Otvara Google prijavu u Chrome-u daljinskog (običan prozor, da se vidi šta se kuca).
        Telefon onda kuca preko browser.type; prijava ostaje zapamćena u profilu."""
        launched = await self.chrome.ensure_running(SIGN_IN_URL)
        if not launched:
            await self.chrome.navigate(SIGN_IN_URL)
        await self.chrome.set_window_state("maximized")
        await self.chrome.bring_to_front()
        return {"url": SIGN_IN_URL}

    @action("state")
    async def state(self) -> dict:
        """Stanje videa; {"video_id": null} ako nijedan video nije otvoren."""
        if not await self.chrome.connect_if_running():
            return {"video_id": None}
        return await self._read_state() or {"video_id": None}
