"""Modul browser: otvaranje Chrome-a, Google pretraga i kucanje sa telefona."""

from __future__ import annotations

import urllib.parse

from ..errors import BadArgs, NotReady
from ..module import Module, action
from ..services.chrome import SPECIAL_KEYS, get_chrome

HOME_URL = "https://www.google.com"
MAX_TEXT = 2000

# Osigurava da je neko polje za unos u fokusu. Vraća {field, focused_now} ili null.
FOCUS_FIELD_JS = r"""
(() => {
  const editable = e => !!e && !e.disabled && !e.readOnly &&
    (e.isContentEditable || e.tagName === 'TEXTAREA' ||
     (e.tagName === 'INPUT' && /^(text|search|email|url|tel|password|number|)$/i.test(e.getAttribute('type') || '')));
  const visible = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 &&
    getComputedStyle(e).visibility !== 'hidden'; };
  const describe = e => e.getAttribute('aria-label') || e.name || e.placeholder || e.tagName.toLowerCase();
  let el = document.activeElement;
  if (editable(el)) return {field: describe(el), focused_now: false};
  const candidates = [...document.querySelectorAll(
    'input[type=search], textarea, input:not([type]), input[type=text], [contenteditable="true"]')];
  el = candidates.find(e => editable(e) && visible(e));
  if (!el) return null;
  el.focus();
  if (typeof el.select === 'function') el.select();
  return {field: describe(el), focused_now: true};
})()
"""


def normalize_url(url: str) -> str:
    """'youtube.com' -> 'https://youtube.com'; dozvoljeni su samo http(s)."""
    url = url.strip()
    if not url:
        raise BadArgs("url je prazan")
    if "://" not in url:
        url = "https://" + url
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise BadArgs(f"neispravan url: {url}")
    return url


def search_url(query: str) -> str:
    query = query.strip()
    if not query:
        raise BadArgs("upit za pretragu je prazan")
    if len(query) > MAX_TEXT:
        raise BadArgs(f"upit je duži od {MAX_TEXT} znakova")
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)


class BrowserModule(Module):
    name = "browser"

    @property
    def chrome(self):
        return get_chrome(self.ctx)

    async def _open_window(self, url: str | None) -> None:
        """Pokreće Chrome ako treba (sa url-om) ili navigira postojeći, i maksimizuje prozor."""
        launched = await self.chrome.ensure_running(url)
        if url and not launched:
            await self.chrome.navigate(url)
        await self.chrome.set_window_state("maximized")
        await self.chrome.bring_to_front()

    @action("open")
    async def open(self, url: str | None = None) -> dict:
        """Otvara Chrome. Sa url-om ide na tu stranicu; bez njega na Google ako je Chrome tek pokrenut."""
        if url is not None:
            target = normalize_url(url)
        elif not await self.chrome.is_running():
            target = HOME_URL
        else:
            target = None
        await self._open_window(target)
        return {"url": target or await self.chrome.current_url()}

    @action("search")
    async def search(self, query: str) -> dict:
        url = search_url(query)
        await self._open_window(url)
        return {"url": url}

    @action("type")
    async def type(self, text: str) -> dict:
        """Kuca tekst u polje u fokusu. Ako nijedno nije u fokusu, fokusira prvo vidljivo
        polje za unos (npr. pretragu) i označi njegov sadržaj, pa ga novi tekst zamijeni."""
        if not text:
            raise BadArgs("tekst je prazan")
        if len(text) > MAX_TEXT:
            raise BadArgs(f"tekst je duži od {MAX_TEXT} znakova")
        focus = await self.chrome.evaluate(FOCUS_FIELD_JS)
        if not focus:
            raise NotReady("na stranici nema polja za unos teksta")
        await self.chrome.insert_text(text)
        return {"field": focus["field"], "focused_now": focus["focused_now"]}

    @action("key")
    async def key(self, key: str) -> dict:
        if key not in SPECIAL_KEYS:
            raise BadArgs(f"nepodržan taster '{key}' (dozvoljeno: {', '.join(SPECIAL_KEYS)})")
        await self.chrome.press_key(key)
        return {}

    @action("back")
    async def back(self) -> dict:
        return {"went_back": await self.chrome.back()}

    @action("close")
    async def close(self) -> dict:
        return {"closed": await self.chrome.close_browser()}
