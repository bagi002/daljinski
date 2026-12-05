"""Integracioni testovi: pravi servis (bez Bluetooth-a) preko TCP-a."""

import asyncio
import json
import socket
import textwrap

import pytest

from bt_remote.app import App
from bt_remote.config import Config
from bt_remote.module import Module, action
from bt_remote.protocol import MAX_LINE_BYTES
from bt_remote.transport.tcp import TcpTransport


class HelperModule(Module):
    name = "test"

    @action("boom")
    async def boom(self) -> dict:
        raise RuntimeError("namjerna greška")

    @action("slow")
    async def slow(self, seconds: float) -> dict:
        await asyncio.sleep(seconds)
        return {"slept": seconds}

    @action("emit")
    async def emit(self) -> dict:
        self.ctx.emit("test.event", {"n": self.ctx.client_count})
        return {}


@pytest.fixture
async def service():
    app = App(Config(action_timeout_s=0.5))
    app.registry.add(HelperModule(app.ctx))
    tcp = TcpTransport(app.hub, port=0)
    app.transports.append(tcp)
    await app.start()
    yield app, tcp.port
    await app.stop()


class Conn:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer

    @classmethod
    async def open(cls, port):
        return cls(*await asyncio.open_connection("127.0.0.1", port))

    async def send_raw(self, data: bytes):
        self.writer.write(data)
        await self.writer.drain()

    async def send(self, action, args=None, id=1):
        msg = {"v": 1, "type": "req", "id": id, "action": action, "args": args or {}}
        await self.send_raw((json.dumps(msg) + "\n").encode())

    async def recv(self):
        line = await asyncio.wait_for(self.reader.readline(), 3)
        assert line, "veza zatvorena"
        return json.loads(line)

    async def call(self, action, args=None, id=1):
        await self.send(action, args, id)
        return await self.recv()

    def close(self):
        self.writer.close()


async def test_hello_lists_modules(service):
    _, port = service
    c = await Conn.open(port)
    res = await c.call("system.hello", {"client": "test", "app_version": "0"})
    assert res["ok"] and res["id"] == 1
    assert res["data"]["protocol"] == 1
    assert res["data"]["hostname"] == socket.gethostname()
    assert res["data"]["modules"]["system"] == ["hello", "ping", "wifi"]
    assert res["data"]["modules"]["test"] == ["boom", "emit", "slow"]
    c.close()


async def test_ping(service):
    _, port = service
    c = await Conn.open(port)
    assert await c.call("system.ping", id=42) == {"v": 1, "type": "res", "id": 42, "ok": True, "data": {"pong": True}}
    c.close()


async def test_errors_keep_connection_open(service):
    _, port = service
    c = await Conn.open(port)

    await c.send_raw(b"ovo nije json\n")
    assert (await c.recv())["error"]["code"] == "bad_request"

    assert (await c.call("nema.akcije", id=2))["error"]["code"] == "unknown_action"
    assert (await c.call("system.ping", {"x": 1}, id=3))["error"]["code"] == "bad_args"

    res = await c.call("test.boom", id=4)
    assert res["error"]["code"] == "internal" and "namjerna greška" in res["error"]["message"]

    res = await c.call("test.slow", {"seconds": 5}, id=5)
    assert res["error"]["code"] == "failed" and res["id"] == 5

    await c.send_raw(b"x" * (MAX_LINE_BYTES + 10) + b"\n")
    assert (await c.recv())["error"]["code"] == "bad_request"

    assert (await c.call("system.ping", id=6))["ok"]
    c.close()


async def test_requests_run_concurrently(service):
    _, port = service
    c = await Conn.open(port)
    await c.send("test.slow", {"seconds": 0.3}, id="spor")
    await c.send("system.ping", id="brz")
    first, second = await c.recv(), await c.recv()
    assert (first["id"], second["id"]) == ("brz", "spor")
    c.close()


async def test_events_reach_all_clients(service):
    _, port = service
    a, b = await Conn.open(port), await Conn.open(port)
    assert (await b.call("system.ping"))["ok"]  # b je sigurno registrovan
    await a.send("test.emit")
    msgs_a = [await a.recv(), await a.recv()]
    event_b = await b.recv()
    assert {m["type"] for m in msgs_a} == {"res", "event"}
    assert event_b == {"v": 1, "type": "event", "name": "test.event", "data": {"n": 2}}
    a.close()
    b.close()


async def test_disconnect_and_reconnect(service):
    app, port = service
    c = await Conn.open(port)
    assert (await c.call("system.ping"))["ok"]
    c.close()
    for _ in range(50):
        if app.hub.client_count() == 0:
            break
        await asyncio.sleep(0.02)
    assert app.hub.client_count() == 0
    c2 = await Conn.open(port)
    assert (await c2.call("system.ping"))["ok"]
    c2.close()


async def test_new_module_file_appears_in_hello(tmp_path, monkeypatch):
    pkg = tmp_path / "extra_mods"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "system.py").write_text("from bt_remote.modules.system import SystemModule as _S\n"
                                    "class SystemModule(_S):\n    pass\n")
    (pkg / "dodatni.py").write_text(textwrap.dedent("""
        from bt_remote.module import Module, action

        class Dodatni(Module):
            name = "dodatni"

            @action("zdravo")
            async def zdravo(self, ime: str) -> dict:
                return {"poruka": f"zdravo {ime}"}
    """))
    monkeypatch.syspath_prepend(str(tmp_path))

    app = App(Config(), module_package="extra_mods")
    tcp = TcpTransport(app.hub, port=0)
    app.transports.append(tcp)
    await app.start()
    try:
        c = await Conn.open(tcp.port)
        hello = await c.call("system.hello")
        assert hello["data"]["modules"]["dodatni"] == ["zdravo"]
        res = await c.call("dodatni.zdravo", {"ime": "Marko"}, id=2)
        assert res["data"] == {"poruka": "zdravo Marko"}
        c.close()
    finally:
        await app.stop()


async def test_requests_in_flight_per_connection_are_capped(monkeypatch):
    """Klijent koji zasipa zahtjevima: obrađuje se najviše MAX_IN_FLIGHT u isto vrijeme."""
    from bt_remote import server as server_mod

    monkeypatch.setattr(server_mod, "MAX_IN_FLIGHT", 2)
    running = {"now": 0, "max": 0}

    class Busy(Module):
        name = "busy"

        @action("work")
        async def work(self) -> dict:
            running["now"] += 1
            running["max"] = max(running["max"], running["now"])
            await asyncio.sleep(0.05)
            running["now"] -= 1
            return {}

    app = App(Config())
    app.registry.add(Busy(app.ctx))
    tcp = TcpTransport(app.hub, port=0)
    app.transports.append(tcp)
    await app.start()
    try:
        c = await Conn.open(tcp.port)
        for i in range(6):
            await c.send("busy.work", id=i + 1)
        replies = [await c.recv() for _ in range(6)]
        assert all(r["ok"] for r in replies)
        assert running["max"] == 2
        c.close()
    finally:
        await app.stop()
