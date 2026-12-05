"""ChromeController: upravljanje Chrome-om preko Chrome DevTools Protocol-a (CDP).

Chrome se pokreće sa posebnim profilom (CDP ne radi na glavnom profilu) i
--remote-debugging-port, koji sluša samo na 127.0.0.1. Servis drži jednu
WebSocket vezu prema pregledaču i "prikači" se na jedan tab (flatten sesija).

Zašto CDP: na Wayland-u se tastatura ne može simulirati (xdotool ne radi), a CDP
direktno otvara stranice, kuca tekst, šalje tastere i čita stanje stranice.

Modul dobija kontroler sa:  chrome = get_chrome(self.ctx)
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import os
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from ..errors import ActionFailed, BadArgs, NotReady

if TYPE_CHECKING:
    from ..context import Context

log = logging.getLogger(__name__)

WINDOW_STATES = ("normal", "maximized", "fullscreen", "minimized")

# Tasteri koje šaljemo preko Input.dispatchKeyEvent: ime -> (code, windowsVirtualKeyCode, text)
SPECIAL_KEYS: dict[str, tuple[str, int, str]] = {
    "Enter": ("Enter", 13, "\r"),
    "Backspace": ("Backspace", 8, ""),
    "Tab": ("Tab", 9, ""),
    "Escape": ("Escape", 27, ""),
    "Space": ("Space", 32, " "),
    "ArrowUp": ("ArrowUp", 38, ""),
    "ArrowDown": ("ArrowDown", 40, ""),
    "ArrowLeft": ("ArrowLeft", 37, ""),
    "ArrowRight": ("ArrowRight", 39, ""),
    "Home": ("Home", 36, ""),
    "End": ("End", 35, ""),
    "PageUp": ("PageUp", 33, ""),
    "PageDown": ("PageDown", 34, ""),
    "Delete": ("Delete", 46, ""),
    "F11": ("F11", 122, ""),
}


def key_event_params(key: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parametri za keyDown i keyUp. Podržava SPECIAL_KEYS i jedno slovo/cifru."""
    if key in SPECIAL_KEYS:
        code, vk, text = SPECIAL_KEYS[key]
        name = " " if key == "Space" else key
    elif len(key) == 1 and key.isascii() and key.isalnum():
        name, text = key, key
        if key.isdigit():
            code, vk = f"Digit{key}", ord(key)
        else:
            code, vk = f"Key{key.upper()}", ord(key.upper())
    else:
        raise BadArgs(f"nepodržan taster: {key!r}")
    base = {"key": name, "code": code, "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk}
    down = {"type": "keyDown", **base}
    if text:
        down.update(text=text, unmodifiedText=text)
    else:
        down["type"] = "rawKeyDown"
    return down, {"type": "keyUp", **base}


class CdpError(Exception):
    pass


class CdpConnection:
    """Jedna WebSocket veza prema Chrome-u: pozivi (id -> odgovor) i događaji."""

    def __init__(self, ws: ClientConnection):
        self._ws = ws
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._listeners: list[Any] = []
        self._reader = asyncio.create_task(self._read_loop())

    @classmethod
    async def open(cls, url: str) -> CdpConnection:
        ws = await connect(url, max_size=64 * 1024 * 1024, open_timeout=5, ping_interval=None)
        return cls(ws)

    @property
    def closed(self) -> bool:
        return self._reader.done()

    def add_listener(self, callback) -> None:
        """callback(method, params, session_id) za svaki CDP događaj."""
        self._listeners.append(callback)

    async def call(self, method: str, params: dict[str, Any] | None = None,
                   session_id: str | None = None, timeout: float = 10.0) -> dict[str, Any]:
        if self.closed:
            raise ConnectionError("veza sa Chrome-om je zatvorena")
        msg_id = next(self._ids)
        msg: dict[str, Any] = {"id": msg_id, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        try:
            await self._ws.send(json.dumps(msg))
            return await asyncio.wait_for(fut, timeout)
        except ConnectionClosed:
            raise ConnectionError("veza sa Chrome-om je prekinuta") from None
        except TimeoutError:
            raise CdpError(f"Chrome nije odgovorio na {method} za {timeout:g} s") from None
        finally:
            self._pending.pop(msg_id, None)

    async def _read_loop(self) -> None:
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self._pending.get(msg["id"])
                    if fut is not None and not fut.done():
                        if "error" in msg:
                            fut.set_exception(CdpError(msg["error"].get("message", str(msg["error"]))))
                        else:
                            fut.set_result(msg.get("result", {}))
                elif "method" in msg:
                    for cb in list(self._listeners):
                        try:
                            cb(msg["method"], msg.get("params", {}), msg.get("sessionId"))
                        except Exception:
                            log.exception("greška u CDP listener-u")
        except ConnectionClosed:
            pass
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("veza sa Chrome-om je prekinuta"))

    async def close(self) -> None:
        await self._ws.close()
        await asyncio.gather(self._reader, return_exceptions=True)


class ChromeController:
    def __init__(self, config: dict[str, Any]):
        self.binary = config.get("binary") or _find_chrome()
        default_profile = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "bt-remote/chrome-profile"
        self.profile_dir = Path(os.path.expanduser(config.get("profile_dir", default_profile)))
        self.port = int(config.get("debug_port", 9222))
        self.start_timeout_s = float(config.get("start_timeout_s", 15))
        self.extra_args: list[str] = list(config.get("extra_args", []))
        self._conn: CdpConnection | None = None
        self._session_id: str | None = None
        self._target_id: str | None = None
        self._lock = asyncio.Lock()
        self._listeners: list[Any] = []

    # --- pokretanje i veza ----------------------------------------------------

    def _version_info(self) -> dict[str, Any] | None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/version", timeout=1) as r:
                return json.load(r)
        except (urllib.error.URLError, OSError, ValueError):
            return None

    async def is_running(self) -> bool:
        return await asyncio.to_thread(self._version_info) is not None

    async def _launch(self, url: str | None) -> None:
        if not self.binary:
            raise ActionFailed("Google Chrome nije pronađen (podesi chrome.binary u config-u)")
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        args = [
            self.binary,
            f"--user-data-dir={self.profile_dir}",
            f"--remote-debugging-port={self.port}",
            "--remote-debugging-address=127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            "--ozone-platform-hint=auto",
            "--start-maximized",
            # video smije krenuti bez klika mišem (samo u ovom profilu)
            "--autoplay-policy=no-user-gesture-required",
            *self.extra_args,
        ]
        if url:
            args.append(url)
        log.info("pokrećem Chrome (profil %s, CDP port %d)", self.profile_dir, self.port)
        # Chrome pokreće systemd kao zaseban korisnički servis: nije dijete našeg
        # procesa, pa ga restart ili gašenje bt-remote servisa ne gasi.
        if shutil.which("systemd-run"):
            unit = f"bt-remote-chrome-{int(time.time())}"
            proc = await asyncio.create_subprocess_exec(
                "systemd-run", "--user", "--collect", "--quiet", f"--unit={unit}",
                "--property=KillMode=mixed", *args,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, err = await proc.communicate()
            if proc.returncode != 0:
                raise ActionFailed(f"ne mogu pokrenuti Chrome: {err.decode(errors='replace').strip()}")
        else:
            await asyncio.create_subprocess_exec(
                *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL, start_new_session=True,
            )
        deadline = time.monotonic() + self.start_timeout_s
        while time.monotonic() < deadline:
            if await self.is_running():
                return
            await asyncio.sleep(0.25)
        raise ActionFailed(f"Chrome se nije pokrenuo za {self.start_timeout_s:g} s")

    async def ensure_running(self, url: str | None = None) -> bool:
        """Pokreće Chrome ako ne radi i spaja se. Vraća True ako je Chrome upravo pokrenut."""
        async with self._lock:
            launched = False
            if self._conn is None or self._conn.closed:
                self._drop_connection()
                if not await self.is_running():
                    await self._launch(url)
                    launched = True
                await self._connect()
            await self._ensure_page()
            return launched

    async def require_running(self) -> None:
        """Kao ensure_running, ali ne pokreće Chrome: ako ne radi, NotReady."""
        if (self._conn is None or self._conn.closed) and not await self.is_running():
            raise NotReady("Chrome nije otvoren (prvo ga otvori)")
        await self.ensure_running()

    async def connect_if_running(self) -> bool:
        """Spaja se na Chrome samo ako je već otvoren (nikad ga ne pokreće)."""
        if self._conn is not None and not self._conn.closed and self._session_id is not None:
            return True
        if not await self.is_running():
            return False
        try:
            await self.ensure_running()
        except (ActionFailed, ConnectionError, CdpError):
            return False
        return True

    async def _connect(self) -> None:
        info = await asyncio.to_thread(self._version_info)
        if info is None:
            raise ActionFailed("Chrome ne odgovara na CDP portu")
        try:
            self._conn = await CdpConnection.open(info["webSocketDebuggerUrl"])
        except (OSError, KeyError) as e:
            raise ActionFailed(f"ne mogu se spojiti na Chrome: {e}") from None
        self._conn.add_listener(self._on_event)
        await self._conn.call("Target.setDiscoverTargets", {"discover": True})
        log.info("spojen na Chrome (%s)", info.get("Browser", "?"))

    def _drop_connection(self) -> None:
        self._conn = None
        self._session_id = None
        self._target_id = None

    async def _ensure_page(self) -> None:
        """Bira tab kojim upravljamo: naš prethodni, ili prvi obični tab, ili novi."""
        if self._session_id is not None:
            return
        assert self._conn is not None
        targets = (await self._conn.call("Target.getTargets"))["targetInfos"]
        pages = [t for t in targets if t["type"] == "page" and not t["url"].startswith(("devtools://", "chrome-extension://"))]
        if pages:
            target_id = pages[0]["targetId"]
        else:
            target_id = (await self._conn.call("Target.createTarget", {"url": "about:blank"}))["targetId"]
        res = await self._conn.call("Target.attachToTarget", {"targetId": target_id, "flatten": True})
        self._target_id, self._session_id = target_id, res["sessionId"]
        await self._page_call("Page.enable")
        await self._page_call("Runtime.enable")

    def _on_event(self, method: str, params: dict[str, Any], session_id: str | None) -> None:
        if method == "Target.detachedFromTarget" and params.get("sessionId") == self._session_id:
            log.info("naš tab je zatvoren")
            self._session_id = None
            self._target_id = None
        elif method == "Target.targetDestroyed" and params.get("targetId") == self._target_id:
            self._session_id = None
            self._target_id = None
        if session_id is not None and session_id == self._session_id:
            for cb in list(self._listeners):
                cb(method, params)

    def add_page_listener(self, callback) -> None:
        """callback(method, params) za CDP događaje našeg taba (npr. Page.loadEventFired)."""
        self._listeners.append(callback)

    async def _page_call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 10.0) -> dict[str, Any]:
        assert self._conn is not None
        return await self._conn.call(method, params, session_id=self._session_id, timeout=timeout)

    async def page_call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 10.0) -> dict[str, Any]:
        """CDP poziv na našem tabu, sa jednim ponovnim pokušajem ako je veza ili tab nestao."""
        for attempt in (1, 2):
            await self.require_running()
            try:
                return await self._page_call(method, params, timeout)
            except ConnectionError:
                if attempt == 2:
                    raise ActionFailed("veza sa Chrome-om je prekinuta") from None
                self._drop_connection()
            except CdpError as e:
                # tab je u međuvremenu zatvoren: zakači se na drugi i pokušaj ponovo
                if attempt == 1 and "session" in str(e).lower():
                    self._session_id = None
                    continue
                raise ActionFailed(f"Chrome: {e}") from None
        raise AssertionError("nedostižno")

    # --- radnje ------------------------------------------------------------------

    async def navigate(self, url: str) -> None:
        res = await self.page_call("Page.navigate", {"url": url})
        if res.get("errorText"):
            raise ActionFailed(f"ne mogu otvoriti {url}: {res['errorText']}")
        await self.bring_to_front()

    async def bring_to_front(self) -> None:
        await self.page_call("Page.bringToFront")

    async def insert_text(self, text: str) -> None:
        await self.page_call("Input.insertText", {"text": text})

    async def press_key(self, key: str) -> None:
        down, up = key_event_params(key)
        await self.page_call("Input.dispatchKeyEvent", down)
        await self.page_call("Input.dispatchKeyEvent", up)

    async def evaluate(self, expression: str, await_promise: bool = False, timeout: float = 10.0) -> Any:
        res = await self.page_call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": await_promise, "userGesture": True},
            timeout=timeout,
        )
        if "exceptionDetails" in res:
            details = res["exceptionDetails"]
            text = details.get("exception", {}).get("description") or details.get("text", "?")
            raise ActionFailed(f"greška u skripti na stranici: {text.splitlines()[0]}")
        return res.get("result", {}).get("value")

    async def current_url(self) -> str:
        return await self.evaluate("location.href") or ""

    async def back(self) -> bool:
        hist = await self.page_call("Page.getNavigationHistory")
        idx = hist["currentIndex"]
        if idx <= 0:
            return False
        await self.page_call("Page.navigateToHistoryEntry", {"entryId": hist["entries"][idx - 1]["id"]})
        return True

    async def window_state(self) -> str:
        await self.require_running()
        assert self._conn is not None
        win = await self._conn.call("Browser.getWindowForTarget", {"targetId": self._target_id})
        return win["bounds"].get("windowState", "normal")

    async def set_window_state(self, state: str) -> None:
        if state not in WINDOW_STATES:
            raise BadArgs(f"nepoznato stanje prozora: {state}")
        await self.require_running()
        assert self._conn is not None
        win = await self._conn.call("Browser.getWindowForTarget", {"targetId": self._target_id})
        current = win["bounds"].get("windowState", "normal")
        if current == state:
            return
        # Između maximized/fullscreen/minimized Chrome traži prelaz preko "normal".
        if current != "normal" and state != "normal":
            await self._conn.call("Browser.setWindowBounds", {"windowId": win["windowId"], "bounds": {"windowState": "normal"}})
        await self._conn.call("Browser.setWindowBounds", {"windowId": win["windowId"], "bounds": {"windowState": state}})

    async def close_browser(self) -> bool:
        """Zatvara Chrome (samo naš profil). Vraća False ako nije bio otvoren."""
        if (self._conn is None or self._conn.closed) and not await self.is_running():
            return False
        await self.ensure_running()
        assert self._conn is not None
        try:
            await self._conn.call("Browser.close", timeout=5)
        except (ConnectionError, CdpError):
            pass  # Chrome se gasi i prekida vezu, to je očekivano
        self._drop_connection()
        return True

    async def aclose(self) -> None:
        """Zatvara samo vezu (Chrome ostaje otvoren)."""
        if self._conn is not None:
            await self._conn.close()
        self._drop_connection()


def _find_chrome() -> str | None:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    return None


def get_chrome(ctx: Context) -> ChromeController:
    """Jedan zajednički ChromeController za sve module (browser, youtube...)."""
    chrome = ctx.services.get("chrome")
    if chrome is None:
        chrome = ChromeController(ctx.config.section("chrome"))
        ctx.services["chrome"] = chrome
    return chrome
