"""Virtuelni miš i tastatura preko GNOME-ovog (Mutter) RemoteDesktop D-Bus API-ja.

Radi na GNOME-u (Wayland i X11) bez root-a i bez /dev/uinput: isti API koristi
GNOME-ov ugrađeni „Remote Desktop“. Sesija se otvara pri prvom pokretu sa telefona
i sama zatvara poslije IDLE_S sekundi bez aktivnosti (dok je otvorena, GNOME može
prikazati ikonicu daljinskog upravljanja u gornjoj traci).
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from ..errors import NotReady

log = logging.getLogger(__name__)

BUS_NAME = "org.gnome.Mutter.RemoteDesktop"
OBJECT_PATH = "/org/gnome/Mutter/RemoteDesktop"
SESSION_IFACE = "org.gnome.Mutter.RemoteDesktop.Session"
IDLE_S = 60.0


class MutterInput:
    """Jedna RemoteDesktop sesija; metode odgovaraju Mutter-ovim Notify* pozivima."""

    def __init__(self, idle_s: float = IDLE_S):
        self.idle_s = idle_s
        self._bus: Any = None
        self._session: Any = None
        self._lock = asyncio.Lock()
        self._last_use = 0.0
        self._idle_task: asyncio.Task[None] | None = None

    async def _open(self) -> Any:
        from dbus_fast import BusType
        from dbus_fast.aio import MessageBus

        try:
            if self._bus is None or not self._bus.connected:
                self._bus = await MessageBus(bus_type=BusType.SESSION).connect()
            intro = await self._bus.introspect(BUS_NAME, OBJECT_PATH)
            rd = self._bus.get_proxy_object(BUS_NAME, OBJECT_PATH, intro).get_interface(BUS_NAME)
            path = await rd.call_create_session()
            s_intro = await self._bus.introspect(BUS_NAME, path)
            session = self._bus.get_proxy_object(BUS_NAME, path, s_intro).get_interface(SESSION_IFACE)
            # Signal vezan baš za ovu sesiju: zakašnjeli Closed stare sesije ne smije
            # poništiti novu.
            session.on_closed(lambda: self._on_closed(session))
            await session.call_start()
        except Exception as e:
            log.warning("ne mogu otvoriti RemoteDesktop sesiju: %s", e)
            raise NotReady("miš i tastatura rade samo na GNOME-u (Mutter RemoteDesktop nije dostupan)") from None
        log.info("otvorena sesija za miš i tastaturu (%s)", path)
        return session

    def _on_closed(self, session: Any) -> None:
        if self._session is session:
            log.info("GNOME je zatvorio sesiju za miš i tastaturu")
            self._session = None

    async def _get(self) -> Any:
        async with self._lock:
            if self._session is None:
                self._session = await self._open()
                if self._idle_task is None or self._idle_task.done():
                    self._idle_task = asyncio.create_task(self._idle_watch())
            self._last_use = time.monotonic()
            return self._session

    async def call(self, method: str, *args: Any) -> None:
        """Poziva Notify* metodu; ako je sesija u međuvremenu zatvorena, otvara novu jednom."""
        for attempt in (1, 2):
            session = await self._get()
            try:
                await getattr(session, f"call_{method}")(*args)
                return
            except Exception as e:
                if attempt == 2:
                    raise NotReady(f"miš/tastatura: {e}") from None
                log.info("sesija za miš i tastaturu ne radi (%s), otvaram novu", e)
                if self._session is session:  # možda ju je paralelni poziv već zamijenio
                    self._session = None

    async def _idle_watch(self) -> None:
        while self._session is not None:
            await asyncio.sleep(max(1.0, self._last_use + self.idle_s - time.monotonic()))
            if self._session is not None and time.monotonic() - self._last_use >= self.idle_s:
                await self.close()

    async def close(self) -> None:
        async with self._lock:
            session, self._session = self._session, None
        if session is not None:
            try:
                await session.call_stop()
            except Exception:
                pass
            log.info("zatvorena sesija za miš i tastaturu (neaktivnost)")

    async def aclose(self) -> None:
        if self._idle_task is not None:
            self._idle_task.cancel()
        await self.close()
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None

    # --- Notify* ---------------------------------------------------------------

    async def move(self, dx: float, dy: float) -> None:
        await self.call("notify_pointer_motion_relative", float(dx), float(dy))

    async def button(self, code: int, pressed: bool) -> None:
        await self.call("notify_pointer_button", int(code), bool(pressed))

    async def scroll(self, axis: int, steps: int) -> None:
        await self.call("notify_pointer_axis_discrete", int(axis), int(steps))

    async def keysym(self, keysym: int, pressed: bool) -> None:
        await self.call("notify_keyboard_keysym", int(keysym), bool(pressed))
