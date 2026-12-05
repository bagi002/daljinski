"""Modul volume: jačina zvuka preko PipeWire-a (wpctl), na podrazumijevanom izlazu."""

from __future__ import annotations

import re

from ..errors import ActionFailed, BadArgs
from ..module import Module, action
from ..proc import run

SINK = "@DEFAULT_AUDIO_SINK@"
_VOLUME_RE = re.compile(r"Volume:\s*([0-9]*\.?[0-9]+)(.*)")


def parse_wpctl_volume(output: str) -> dict:
    """'Volume: 0.45 [MUTED]' -> {"level": 45, "muted": True}"""
    m = _VOLUME_RE.search(output)
    if not m:
        raise ActionFailed(f"ne razumijem izlaz wpctl-a: {output.strip()!r}")
    return {"level": round(float(m.group(1)) * 100), "muted": "[MUTED]" in m.group(2)}


class VolumeModule(Module):
    name = "volume"

    async def _wpctl(self, *args: str) -> str:
        return await run(["wpctl", *args], timeout=5.0)

    @action("get")
    async def get(self) -> dict:
        """Trenutni nivo (0-150, iznad 100 je pojačanje) i da li je zvuk isključen."""
        return parse_wpctl_volume(await self._wpctl("get-volume", SINK))

    @action("set")
    async def set(self, level: int) -> dict:
        if not 0 <= level <= 100:
            raise BadArgs("level mora biti 0-100")
        await self._wpctl("set-volume", SINK, f"{level / 100:.2f}")
        return await self.get()

    @action("up")
    async def up(self, step: int = 5) -> dict:
        """Pojačava (najviše do 100%) i uključuje zvuk ako je bio isključen."""
        _check_step(step)
        await self._wpctl("set-volume", "-l", "1.0", SINK, f"{step}%+")
        await self._wpctl("set-mute", SINK, "0")
        return await self.get()

    @action("down")
    async def down(self, step: int = 5) -> dict:
        _check_step(step)
        await self._wpctl("set-volume", SINK, f"{step}%-")
        return await self.get()

    @action("mute")
    async def mute(self, muted: bool | None = None) -> dict:
        """muted=true/false postavlja stanje; bez argumenta prebacuje."""
        value = "toggle" if muted is None else ("1" if muted else "0")
        await self._wpctl("set-mute", SINK, value)
        return await self.get()


def _check_step(step: int) -> None:
    if not 1 <= step <= 100:
        raise BadArgs("step mora biti 1-100")
