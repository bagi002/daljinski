"""Modul volume: jačina zvuka preko PipeWire-a (wpctl), na podrazumijevanom izlazu."""

from __future__ import annotations

import re

from ..errors import ActionFailed, BadArgs
from ..module import Module, action
from ..proc import run

SINK = "@DEFAULT_AUDIO_SINK@"
# Postavka „Pojačanje iznad 100%“ (Podešavanja -> Zvuk)
OVERAMP_CMD = ["gsettings", "get", "org.gnome.desktop.sound", "allow-volume-above-100-percent"]
OVERAMP_MAX = 150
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

    async def max_level(self) -> int:
        """150 ako je u Ubuntu-u uključeno pojačanje iznad 100%, inače 100."""
        try:
            out = await run(OVERAMP_CMD, timeout=3.0)
        except ActionFailed:
            return 100
        return OVERAMP_MAX if out.strip() == "true" else 100

    async def _state(self, top: int) -> dict:
        info = parse_wpctl_volume(await self._wpctl("get-volume", SINK))
        info["max"] = top
        return info

    @action("get")
    async def get(self) -> dict:
        """Trenutni nivo, najveći dozvoljeni (100 ili 150) i da li je zvuk isključen."""
        return await self._state(await self.max_level())

    @action("set")
    async def set(self, level: int) -> dict:
        top = await self.max_level()
        if not 0 <= level <= top:
            raise BadArgs(f"level mora biti 0-{top}")
        await self._wpctl("set-volume", SINK, f"{level / 100:.2f}")
        return await self._state(top)

    @action("up")
    async def up(self, step: int = 5) -> dict:
        """Pojačava (najviše do 100%, ili 150% ako je pojačanje uključeno) i uključuje zvuk."""
        _check_step(step)
        top = await self.max_level()
        await self._wpctl("set-volume", "-l", f"{top / 100:.1f}", SINK, f"{step}%+")
        await self._wpctl("set-mute", SINK, "0")
        return await self._state(top)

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
