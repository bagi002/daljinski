"""Moduli volume i power sa lažnim pokretanjem komandi (ništa se stvarno ne mijenja/gasi)."""

import asyncio

import pytest

from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.errors import ActionFailed, BadArgs, NotReady
from bt_remote.modules import power as power_mod
from bt_remote.modules import volume as volume_mod
from bt_remote.modules.power import PowerModule
from bt_remote.modules.volume import VolumeModule, parse_wpctl_volume
from bt_remote.proc import run


@pytest.mark.parametrize(
    "out, expected",
    [
        ("Volume: 0.45\n", {"level": 45, "muted": False}),
        ("Volume: 0.91", {"level": 91, "muted": False}),
        ("Volume: 1.00 [MUTED]\n", {"level": 100, "muted": True}),
        ("Volume: 0.00", {"level": 0, "muted": False}),
        ("Volume: 1.25", {"level": 125, "muted": False}),
        ("Volume: 0.335 [MUTED]", {"level": 34, "muted": True}),
    ],
)
def test_parse_wpctl(out, expected):
    assert parse_wpctl_volume(out) == expected


def test_parse_wpctl_garbage():
    with pytest.raises(ActionFailed):
        parse_wpctl_volume("Error: nema uređaja")


class FakeWpctl:
    """Glumi wpctl: pamti jačinu i mute, bilježi pozive."""

    def __init__(self, volume=0.5, muted=False, overamp=False):
        self.volume, self.muted, self.overamp, self.calls = volume, muted, overamp, []

    async def __call__(self, cmd, timeout=10.0):
        if cmd[0] == "gsettings":
            assert cmd == volume_mod.OVERAMP_CMD
            if self.overamp is None:
                raise ActionFailed("komanda 'gsettings' nije instalirana")
            return "true\n" if self.overamp else "false\n"
        assert cmd[0] == "wpctl"
        self.calls.append(cmd[1:])
        args = cmd[1:]
        if args[0] == "get-volume":
            return f"Volume: {self.volume:.2f}" + (" [MUTED]" if self.muted else "")
        if args[0] == "set-volume":
            limit = float(args[2]) if args[1] == "-l" else None
            val = args[-1]
            if val.endswith("%+"):
                new = self.volume + float(val[:-2]) / 100
            elif val.endswith("%-"):
                new = self.volume - float(val[:-2]) / 100
            else:
                new = float(val)
            if limit is not None:
                new = min(new, limit)
            self.volume = max(0.0, new)
            return ""
        if args[0] == "set-mute":
            self.muted = {"1": True, "0": False, "toggle": not self.muted}[args[-1]]
            return ""
        raise AssertionError(args)


@pytest.fixture
def volume(monkeypatch):
    fake = FakeWpctl()
    monkeypatch.setattr(volume_mod, "run", fake)
    return VolumeModule(Context(Config())), fake


async def test_volume_up_down_set(volume):
    mod, fake = volume
    assert await mod.get() == {"level": 50, "muted": False, "max": 100}
    assert await mod.up(step=10) == {"level": 60, "muted": False, "max": 100}
    assert await mod.down() == {"level": 55, "muted": False, "max": 100}
    assert await mod.set(level=30) == {"level": 30, "muted": False, "max": 100}


async def test_volume_up_is_limited_to_100_and_unmutes(volume):
    mod, fake = volume
    fake.volume, fake.muted = 0.97, True
    assert await mod.up(step=10) == {"level": 100, "muted": False, "max": 100}
    assert ["set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "10%+"] in fake.calls


async def test_volume_above_100_when_ubuntu_allows_it(volume):
    mod, fake = volume
    fake.overamp = True
    fake.volume = 1.45
    assert await mod.up(step=10) == {"level": 150, "muted": False, "max": 150}
    assert ["set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SINK@", "10%+"] in fake.calls
    assert (await mod.set(level=120))["level"] == 120
    with pytest.raises(BadArgs):
        await mod.set(level=151)


async def test_volume_set_above_100_refused_without_overamp(volume):
    mod, fake = volume
    with pytest.raises(BadArgs):
        await mod.set(level=120)
    fake.overamp = None  # nema gsettings-a -> ponaša se kao 100%
    assert (await mod.get())["max"] == 100


async def test_volume_mute(volume):
    mod, _ = volume
    assert (await mod.mute())["muted"] is True
    assert (await mod.mute())["muted"] is False
    assert (await mod.mute(muted=False))["muted"] is False
    assert (await mod.mute(muted=True))["muted"] is True


@pytest.mark.parametrize("call", [lambda m: m.set(level=101), lambda m: m.set(level=-1),
                                  lambda m: m.up(step=0), lambda m: m.down(step=101)])
async def test_volume_bad_args(volume, call):
    with pytest.raises(BadArgs):
        await call(volume[0])


class FakeSystem:
    def __init__(self, allowed='s "yes"'):
        self.allowed, self.calls = allowed, []

    async def __call__(self, cmd, timeout=10.0):
        self.calls.append(cmd)
        if cmd[0] == "busctl":
            return self.allowed + "\n"
        if cmd[0] in ("systemctl", "notify-send"):
            return ""
        raise AssertionError(cmd)


def make_power(monkeypatch, allowed='s "yes"', delay=0.05):
    fake = FakeSystem(allowed)
    monkeypatch.setattr(power_mod, "run", fake)
    ctx = Context(Config.from_dict({"power": {"delay_s": delay}}))
    events = []
    ctx.bind_hub(lambda n, d: events.append((n, d)), lambda: 1)
    return PowerModule(ctx), fake, events


@pytest.mark.parametrize("action, check, command", [("shutdown", "CanPowerOff", "poweroff"),
                                                     ("restart", "CanReboot", "reboot")])
async def test_power_runs_after_delay(monkeypatch, action, check, command):
    mod, fake, _ = make_power(monkeypatch)
    assert await getattr(mod, action)() == {"in_s": 0.05, "pending": action, "remaining_s": 0}
    assert fake.calls[0][-1] == check
    assert not any(c[0] == "systemctl" for c in fake.calls)  # još nije izvršeno
    await asyncio.sleep(0.15)
    assert fake.calls[-1] == ["systemctl", command]


async def test_power_refused_by_logind(monkeypatch):
    mod, fake, _ = make_power(monkeypatch, allowed='s "challenge"')
    with pytest.raises(ActionFailed, match="ne dozvoljava"):
        await mod.shutdown()
    await asyncio.sleep(0.1)
    assert not any(c[0] == "systemctl" for c in fake.calls)


async def test_power_double_request_rejected(monkeypatch):
    mod, _, _ = make_power(monkeypatch, delay=1)
    await mod.restart()
    with pytest.raises(NotReady):
        await mod.shutdown()
    await mod.stop()  # otkazuje zakazani restart


async def test_power_failure_emits_event(monkeypatch):
    mod, fake, events = make_power(monkeypatch)

    async def failing(cmd, timeout=10.0):
        if cmd[0] == "systemctl":
            raise ActionFailed("odbijeno")
        return 's "yes"'

    monkeypatch.setattr(power_mod, "run", failing)
    await mod.shutdown()
    await asyncio.sleep(0.15)
    assert events == [("power.failed", {"message": "odbijeno"}),
                      ("power.timer", {"pending": None, "remaining_s": None})]
    assert await mod.status() == {"pending": None, "remaining_s": None}


async def test_power_timer_can_be_cancelled(monkeypatch):
    mod, fake, events = make_power(monkeypatch)
    out = await mod.shutdown(delay_s=1800)
    assert out == {"in_s": 1800.0, "pending": "shutdown", "remaining_s": 1800}
    assert (await mod.status())["pending"] == "shutdown"
    assert events == [("power.timer", {"pending": "shutdown", "remaining_s": 1800})]
    assert any(c[0] == "notify-send" and "30 min" in c[-1] for c in fake.calls)
    with pytest.raises(NotReady, match="već zakazan"):
        await mod.restart(delay_s=60)
    assert await mod.cancel() == {"pending": None, "remaining_s": None}
    assert events[-1] == ("power.timer", {"pending": None, "remaining_s": None})
    with pytest.raises(NotReady, match="nema zakazanog"):
        await mod.cancel()
    await asyncio.sleep(0.1)
    assert not any(c[0] == "systemctl" for c in fake.calls)


async def test_power_timer_warns_and_runs(monkeypatch):
    monkeypatch.setattr(power_mod, "WARN_BEFORE_S", 0.1)
    mod, fake, _ = make_power(monkeypatch)
    await mod.restart(delay_s=1)
    await asyncio.sleep(1.2)
    assert any(c[0] == "notify-send" and "1 minut" in c[-1] for c in fake.calls)
    assert fake.calls[-1] == ["systemctl", "reboot"]


@pytest.mark.parametrize("delay", [-1, 24 * 3600 + 1])
async def test_power_rejects_bad_delay(monkeypatch, delay):
    mod, _, _ = make_power(monkeypatch)
    with pytest.raises(BadArgs):
        await mod.shutdown(delay_s=delay)


@pytest.mark.parametrize("seconds, text", [(30, "30 s"), (125, "2 min"), (3600, "1 h"), (5400, "1 h 30 min")])
def test_describe_delay(seconds, text):
    assert power_mod.describe_delay(seconds) == text


async def test_run_helper_errors():
    assert (await run(["echo", "zdravo"])).strip() == "zdravo"
    with pytest.raises(ActionFailed, match="nije instalirana"):
        await run(["nepostojeca-komanda-xyz"])
    with pytest.raises(ActionFailed, match="kod 1"):
        await run(["false"])
    with pytest.raises(ActionFailed, match="nije završila"):
        await run(["sleep", "5"], timeout=0.1)


async def test_power_two_simultaneous_timers_cannot_both_start(monkeypatch):
    """Dva zahtjeva u isto vrijeme dok logind sporo odgovara: drugi mora biti odbijen."""
    mod, fake, _ = make_power(monkeypatch)

    async def slow(cmd, timeout=10.0):
        if cmd[0] == "busctl":
            await asyncio.sleep(0.05)
        return await fake(cmd, timeout)

    monkeypatch.setattr(power_mod, "run", slow)
    results = await asyncio.gather(mod.shutdown(delay_s=600), mod.shutdown(delay_s=900), return_exceptions=True)
    assert sum(isinstance(r, dict) for r in results) == 1
    assert sum(isinstance(r, NotReady) for r in results) == 1
    task = mod._pending
    await mod.cancel()
    await asyncio.sleep(0)
    assert task.done()
    assert (await mod.status())["pending"] is None
