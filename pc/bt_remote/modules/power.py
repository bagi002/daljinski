"""Modul power: gašenje i restart računara, odmah ili sa odlaganjem (tajmer).

Odgovor se šalje odmah, a akcija se izvršava nakon pauze: kratke (power.delay_s,
podrazumijevano 1.5 s, da telefon stigne dobiti potvrdu) ili one koju je korisnik
izabrao (`delay_s`). Prije toga se kod logind-a provjeri da li je akcija dozvoljena,
da bi telefon odmah dobio grešku.

Zakazano gašenje se može otkazati (power.cancel). Kad se tajmer postavi, otkaže ili
istekne, šalje se događaj power.timer sa trenutnim stanjem, a minut prije gašenja
računar prikaže obavještenje na ekranu.

Napomena: tajmer živi u servisu; ako se servis restartuje, zakazano gašenje se gubi.
"""

from __future__ import annotations

import asyncio
import time

from ..errors import ActionFailed, BadArgs, NotReady
from ..module import Module, action
from ..proc import run

_LOGIND = ["busctl", "--system", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
           "org.freedesktop.login1.Manager"]

# akcija -> (logind provjera, systemctl komanda, opis)
_ACTIONS = {
    "shutdown": ("CanPowerOff", "poweroff", "gašenje"),
    "restart": ("CanReboot", "reboot", "restart"),
}

MAX_DELAY_S = 24 * 3600
WARN_BEFORE_S = 60


def describe_delay(seconds: float) -> str:
    """125 -> '2 min', 3600 -> '1 h', 5400 -> '1 h 30 min', 30 -> '30 s'"""
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    hours, minutes = divmod(round(seconds / 60), 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


class PowerModule(Module):
    name = "power"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.delay_s = float(ctx.config.section("power").get("delay_s", 1.5))
        self._pending: asyncio.Task[None] | None = None
        self._kind: str | None = None
        self._at: float = 0.0  # time.monotonic() trenutka izvršavanja

    async def stop(self) -> None:
        if self._pending is not None:
            self._pending.cancel()

    @action("shutdown")
    async def shutdown(self, delay_s: int = 0) -> dict:
        """Gasi računar; delay_s > 0 = tajmer (do 24 h)."""
        return await self._schedule("shutdown", delay_s)

    @action("restart")
    async def restart(self, delay_s: int = 0) -> dict:
        return await self._schedule("restart", delay_s)

    @action("cancel")
    async def cancel(self) -> dict:
        """Otkazuje zakazano gašenje/restart."""
        if not self._is_pending():
            raise NotReady("nema zakazanog gašenja")
        assert self._pending is not None
        self._pending.cancel()
        self.log.warning("zakazano %s otkazano sa telefona", _ACTIONS[self._kind or "shutdown"][2])
        self._pending, self._kind = None, None
        await self._notify("Gašenje računara je otkazano.")
        status = self._status()
        self.ctx.emit("power.timer", status)
        return status

    @action("status")
    async def status(self) -> dict:
        """{"pending": "shutdown"|"restart"|null, "remaining_s": broj|null}"""
        return self._status()

    def _is_pending(self) -> bool:
        return self._pending is not None and not self._pending.done()

    def _status(self) -> dict:
        if not self._is_pending():
            return {"pending": None, "remaining_s": None}
        return {"pending": self._kind, "remaining_s": max(0, round(self._at - time.monotonic()))}

    async def _schedule(self, kind: str, delay_s: int) -> dict:
        check, command, label = _ACTIONS[kind]
        if not 0 <= delay_s <= MAX_DELAY_S:
            raise BadArgs("odlaganje mora biti 0 do 24 h")
        if self._is_pending():
            raise NotReady("gašenje ili restart je već zakazan; prvo ga otkaži")
        answer = await run([*_LOGIND, check], timeout=5.0)
        # busctl ispisuje npr.: s "yes"
        if '"yes"' not in answer:
            raise ActionFailed(f"sistem ne dozvoljava {label} bez lozinke (logind kaže: {answer.strip()})")
        # Ponovna provjera poslije čekanja na logind: drugi zahtjev je možda u
        # međuvremenu zakazao svoj tajmer. Od ove provjere do upisa nema čekanja,
        # pa dva tajmera ne mogu postojati istovremeno.
        if self._is_pending():
            raise NotReady("gašenje ili restart je već zakazan; prvo ga otkaži")
        wait = max(float(delay_s), self.delay_s)
        self.log.warning("%s za %.1f s, na zahtjev sa telefona", label, wait)
        self._kind, self._at = kind, time.monotonic() + wait
        self._pending = asyncio.create_task(self._execute(command, label, wait))
        status = self._status()
        if delay_s > 0:
            verb = "ugasiti" if kind == "shutdown" else "restartovati"
            await self._notify(f"Računar će se {verb} za {describe_delay(wait)}.")
            self.ctx.emit("power.timer", status)
        return {"in_s": wait, **status}

    async def _execute(self, command: str, label: str, wait: float) -> None:
        try:
            if wait > 2 * WARN_BEFORE_S:
                await asyncio.sleep(wait - WARN_BEFORE_S)
                verb = "ugasiti" if command == "poweroff" else "restartovati"
                await self._notify(f"Računar će se {verb} za 1 minut.", urgent=True)
                await asyncio.sleep(WARN_BEFORE_S)
            else:
                await asyncio.sleep(wait)
            await run(["systemctl", command], timeout=15.0)
        except ActionFailed as e:
            self.log.error("%s nije uspio: %s", label, e.message)
            self._kind = None
            self.ctx.emit("power.failed", {"message": e.message})
            self.ctx.emit("power.timer", {"pending": None, "remaining_s": None})

    async def _notify(self, text: str, urgent: bool = False) -> None:
        """Obavještenje na ekranu računara (ako ne uspije, nije bitno)."""
        cmd = ["notify-send", "--app-name=Daljinski", "--icon=system-shutdown"]
        if urgent:
            cmd.append("--urgency=critical")
        try:
            await run([*cmd, "Daljinski", text], timeout=5.0)
        except Exception as e:
            self.log.debug("notify-send nije uspio: %s", e)
