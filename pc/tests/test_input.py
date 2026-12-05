"""Modul input sa lažnim backend-om (ništa se stvarno ne kuca ni ne pomjera)."""

import asyncio

import pytest

from bt_remote.config import Config
from bt_remote.context import Context, current_device
from bt_remote.errors import BadArgs
from bt_remote.module import ModuleRegistry
from bt_remote.modules.input import KEYS, InputModule, parse_combo, text_to_strokes


class FakeBackend:
    def __init__(self):
        self.calls = []

    async def move(self, dx, dy):
        self.calls.append(("move", dx, dy))

    async def button(self, code, pressed):
        self.calls.append(("button", code, pressed))

    async def scroll(self, axis, steps):
        self.calls.append(("scroll", axis, steps))

    async def keysym(self, keysym, pressed):
        self.calls.append(("key", keysym, pressed))

    async def aclose(self):
        self.calls.append(("close",))

    def typed(self):
        """Samo pritisnuti keysym-ovi."""
        return [c[1] for c in self.calls if c[0] == "key" and c[2]]


@pytest.fixture
def setup():
    backend = FakeBackend()
    registry = ModuleRegistry()
    registry.add(InputModule(Context(Config({})), backend))
    return registry, backend


def test_parse_combo():
    assert parse_combo("Ctrl+C") == [KEYS["ctrl"], ord("c")]
    assert parse_combo("alt+tab") == [KEYS["alt"], KEYS["tab"]]
    assert parse_combo("super") == [KEYS["super"]]
    assert parse_combo("f11") == [0xFFC8]
    for bad in ["", "ctrl+", "c+ctrl", "ctrl+nesto", "a+b", "č"]:
        with pytest.raises(BadArgs):
            parse_combo(bad)


def test_text_to_strokes():
    assert text_to_strokes("Ab\nč\r\x01") == [("key", ord("A")), ("key", ord("b")), ("key", KEYS["enter"]), ("unicode", "č")]


async def test_mouse(setup):
    registry, backend = setup
    await registry.get_action("input.move").call({"dx": 3, "dy": -2.5})
    await registry.get_action("input.move").call({"dx": 0, "dy": 0})
    await registry.get_action("input.click").call({"button": "right"})
    await registry.get_action("input.click").call({"double": True})
    await registry.get_action("input.scroll").call({"dy": -2})
    assert backend.calls == [
        ("move", 3.0, -2.5),
        ("button", 0x111, True), ("button", 0x111, False),
        ("button", 0x110, True), ("button", 0x110, False), ("button", 0x110, True), ("button", 0x110, False),
        ("scroll", 0, -2),
    ]
    assert registry.get_action("input.move").quiet and not registry.get_action("input.click").quiet
    with pytest.raises(BadArgs):
        await registry.get_action("input.click").call({"button": "srednji"})
    with pytest.raises(BadArgs):
        await registry.get_action("input.move").call({"dx": 1e6, "dy": 0})


async def test_key_combo_presses_and_releases_in_order(setup):
    registry, backend = setup
    await registry.get_action("input.key").call({"key": "ctrl+shift+t"})
    c, s = KEYS["ctrl"], KEYS["shift"]
    assert backend.calls == [("key", c, True), ("key", s, True), ("key", ord("t"), True),
                             ("key", ord("t"), False), ("key", s, False), ("key", c, False)]


async def test_text_uses_unicode_input_for_non_ascii(setup):
    registry, backend = setup
    out = await registry.get_action("input.text").call({"text": "a š"})
    assert out == {"typed": 3}
    c, s = KEYS["ctrl"], KEYS["shift"]
    assert backend.typed() == [ord("a"), 0x20, c, s, ord("u"), ord("1"), ord("6"), ord("1"), 0x20]
    # svaka pritisnuta tipka je i puštena
    pressed = [c[1] for c in backend.calls if c[2]]
    released = [c[1] for c in backend.calls if not c[2]]
    assert sorted(pressed) == sorted(released)


async def test_key_repeat(setup):
    registry, backend = setup
    await registry.get_action("input.key").call({"key": "backspace", "repeat": 3})
    assert backend.typed() == [KEYS["backspace"]] * 3
    with pytest.raises(BadArgs):
        await registry.get_action("input.key").call({"key": "backspace", "repeat": 0})


async def test_cancel_mid_combo_still_releases_keys(setup):
    """Telefon se odspoji usred Ctrl+C: Ctrl ne smije ostati pritisnut."""
    registry, backend = setup
    gate = asyncio.Event()
    orig = backend.keysym

    async def slow_keysym(sym, pressed):
        await orig(sym, pressed)
        if pressed and sym == ord("c"):
            await gate.wait()  # zapne poslije pritiska "c"

    backend.keysym = slow_keysym
    task = asyncio.create_task(registry.get_action("input.key").call({"key": "ctrl+c"}))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.01)
    pressed = [c[1] for c in backend.calls if c[0] == "key" and c[2]]
    released = [c[1] for c in backend.calls if c[0] == "key" and not c[2]]
    assert sorted(pressed) == sorted(released) == sorted([KEYS["ctrl"], ord("c")])


async def test_held_button_released_when_phone_leaves():
    backend = FakeBackend()
    ctx = Context(Config({}))
    mod = InputModule(ctx, backend)
    await mod.start()
    token = current_device.set("AA:BB:CC:DD:EE:01")
    try:
        await mod.button("left", True)
    finally:
        current_device.reset(token)
    ctx.device_gone("AA:BB:CC:DD:EE:02")  # drugi uređaj: ništa
    await asyncio.sleep(0.01)
    assert backend.calls == [("button", 0x110, True)]
    ctx.device_gone("AA:BB:CC:DD:EE:01")
    await asyncio.sleep(0.01)
    assert backend.calls[-1] == ("button", 0x110, False)


async def test_late_closed_signal_of_old_session_keeps_new_one():
    """Zakašnjeli Closed stare Mutter sesije ne smije poništiti novu."""
    from bt_remote.services.remote_input import MutterInput

    class S:
        def __init__(self):
            self.cb = None

        def on_closed(self, cb):
            self.cb = cb

    m = MutterInput()
    old, new = S(), S()
    for s in (old, new):
        s.on_closed(lambda s=s: m._on_closed(s))
    m._session = new
    old.cb()
    assert m._session is new
    new.cb()
    assert m._session is None
