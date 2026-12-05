"""Modul input: miš (touchpad na telefonu) i tastatura za cijeli računar.

Za razliku od modula browser (koji kuca samo u Chrome preko CDP-a), ovo šalje
prave pokrete miša i tipke u prozor koji je u fokusu, preko GNOME-a
(services/remote_input.py).

Tekst: ASCII znakovi idu kao obične tipke. Ostali (č, ć, š, đ, ž, ćirilica…)
idu preko Ctrl+Shift+U <hex> razmak (IBus, podrazumijevan na Ubuntu-u), pa rade bez
obzira na raspored tastature.
"""

from __future__ import annotations

import asyncio

from ..errors import BadArgs
from ..module import Module, action
from ..services.remote_input import MutterInput

MAX_TEXT = 2000
MAX_MOVE = 2000.0
MAX_SCROLL = 50
MAX_REPEAT = 200
CHAR_DELAY_S = 0.004
# IBus obrađuje Ctrl+Shift+U asinhrono; bez pauza se znakovi izmiješaju.
UNICODE_DELAY_S = 0.03

# linux/input-event-codes.h
BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112}

# Imena tipki (mala slova) -> X keysym
KEYS: dict[str, int] = {
    "enter": 0xFF0D, "backspace": 0xFF08, "tab": 0xFF09, "escape": 0xFF1B, "esc": 0xFF1B,
    "delete": 0xFFFF, "insert": 0xFF63, "home": 0xFF50, "end": 0xFF57,
    "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54,
    "pageup": 0xFF55, "pagedown": 0xFF56, "space": 0x20, "menu": 0xFF67, "print": 0xFF61,
    "ctrl": 0xFFE3, "shift": 0xFFE1, "alt": 0xFFE9, "super": 0xFFEB, "altgr": 0xFE03,
    **{f"f{n}": 0xFFBE + n - 1 for n in range(1, 13)},
}
MODIFIERS = {"ctrl", "shift", "alt", "super", "altgr"}
_CTRL, _SHIFT, _SPACE = KEYS["ctrl"], KEYS["shift"], KEYS["space"]


def parse_combo(combo: str) -> list[int]:
    """'ctrl+shift+t' -> keysym-ovi redom pritiskanja. Zadnja tipka ne smije biti modifikator
    (osim kad je sama, npr. 'super')."""
    parts = [p.strip().lower() for p in combo.split("+")]
    if not combo.strip() or any(not p for p in parts):
        raise BadArgs(f"neispravna kombinacija tipki: {combo!r}")
    result = []
    for p in parts:
        if p in KEYS:
            result.append(KEYS[p])
        elif len(p) == 1 and 0x21 <= ord(p) <= 0x7E:
            result.append(ord(p))
        else:
            raise BadArgs(f"nepoznata tipka: {p!r}")
    if len(parts) > 1 and (parts[-1] in MODIFIERS or any(p not in MODIFIERS for p in parts[:-1])):
        raise BadArgs(f"kombinacija mora biti modifikatori + jedna tipka: {combo!r}")
    return result


def text_to_strokes(text: str) -> list[tuple[str, int | str]]:
    """Tekst -> koraci: ("key", keysym) za ASCII/Enter/Tab, ("unicode", znak) za ostalo."""
    strokes: list[tuple[str, int | str]] = []
    for ch in text:
        if ch == "\n":
            strokes.append(("key", KEYS["enter"]))
        elif ch == "\t":
            strokes.append(("key", KEYS["tab"]))
        elif 0x20 <= ord(ch) <= 0x7E:
            strokes.append(("key", ord(ch)))
        elif ch == "\r" or ord(ch) < 0x20 or 0x7F <= ord(ch) < 0xA0:
            continue  # kontrolni znakovi
        else:
            strokes.append(("unicode", ch))
    return strokes


class InputModule(Module):
    name = "input"

    def __init__(self, ctx, backend: MutterInput | None = None):
        super().__init__(ctx)
        self.backend = backend or MutterInput()
        self._keys = asyncio.Lock()  # tipke iz više zahtjeva se ne smiju ispreplitati

    async def stop(self) -> None:
        await self.backend.aclose()

    # --- miš ---------------------------------------------------------------------

    @action("move", quiet=True)
    async def move(self, dx: float, dy: float) -> None:
        """Relativni pomak kursora u pikselima."""
        if abs(dx) > MAX_MOVE or abs(dy) > MAX_MOVE:
            raise BadArgs("prevelik pomak")
        if dx or dy:
            await self.backend.move(dx, dy)

    @action("click")
    async def click(self, button: str = "left", double: bool = False) -> None:
        code = _button(button)
        for _ in range(2 if double else 1):
            await self.backend.button(code, True)
            await self.backend.button(code, False)

    @action("button")
    async def button(self, button: str, pressed: bool) -> None:
        """Drži/pušta dugme (za prevlačenje)."""
        await self.backend.button(_button(button), pressed)

    @action("scroll", quiet=True)
    async def scroll(self, dy: int = 0, dx: int = 0) -> None:
        """Koraci točkića: dy > 0 = dolje, dx > 0 = desno."""
        if abs(dy) > MAX_SCROLL or abs(dx) > MAX_SCROLL:
            raise BadArgs("previše koraka skrolovanja")
        if dy:
            await self.backend.scroll(0, dy)
        if dx:
            await self.backend.scroll(1, dx)

    # --- tastatura -----------------------------------------------------------------

    @action("key")
    async def key(self, key: str, repeat: int = 1) -> None:
        """Tipka ili kombinacija: 'enter', 'ctrl+c', 'alt+tab', 'super'; repeat = koliko puta."""
        syms = parse_combo(key)
        if not 1 <= repeat <= MAX_REPEAT:
            raise BadArgs(f"repeat mora biti 1-{MAX_REPEAT}")
        async with self._keys:
            for _ in range(repeat):
                for s in syms:
                    await self.backend.keysym(s, True)
                for s in reversed(syms):
                    await self.backend.keysym(s, False)
                if repeat > 1:
                    await asyncio.sleep(CHAR_DELAY_S)

    @action("text")
    async def text(self, text: str) -> dict:
        """Kuca tekst u prozor koji je u fokusu."""
        if len(text) > MAX_TEXT:
            raise BadArgs(f"tekst je duži od {MAX_TEXT} znakova")
        strokes = text_to_strokes(text)
        async with self._keys:
            for kind, value in strokes:
                if kind == "key":
                    assert isinstance(value, int)
                    await self._tap(value)
                else:
                    assert isinstance(value, str)
                    await self._unicode(value)
                await asyncio.sleep(CHAR_DELAY_S)
        return {"typed": len(strokes)}

    async def _tap(self, keysym: int) -> None:
        await self.backend.keysym(keysym, True)
        await self.backend.keysym(keysym, False)

    async def _unicode(self, ch: str) -> None:
        await self.backend.keysym(_CTRL, True)
        await self.backend.keysym(_SHIFT, True)
        await self._tap(ord("u"))
        await self.backend.keysym(_SHIFT, False)
        await self.backend.keysym(_CTRL, False)
        await asyncio.sleep(UNICODE_DELAY_S)
        for digit in format(ord(ch), "x"):
            await self._tap(ord(digit))
        await self._tap(_SPACE)
        await asyncio.sleep(UNICODE_DELAY_S)


def _button(name: str) -> int:
    try:
        return BUTTONS[name]
    except KeyError:
        raise BadArgs(f"nepoznato dugme miša: {name!r} (left, right, middle)") from None
