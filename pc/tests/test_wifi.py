"""Wi-Fi transport: TLS, ključ, i da se podaci za Wi-Fi daju samo preko Bluetooth-a/lokalnog TCP-a."""

import asyncio
import hashlib
import json
import ssl

import pytest

from bt_remote.app import App
from bt_remote.config import Config
from bt_remote.transport.tcp import TcpTransport
from bt_remote.transport.wifi import WifiCredentials, WifiTransport, is_local_peer


@pytest.fixture
async def service(tmp_path):
    app = App(Config())
    wifi = WifiTransport(app.hub, port=0, credentials=WifiCredentials(tmp_path / "wifi"), host="127.0.0.1")
    tcp = TcpTransport(app.hub, port=0)
    app.transports += [wifi, tcp]
    app.ctx.services["wifi"] = wifi
    await app.start()
    yield app, wifi, tcp
    await app.stop()


class Conn:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.n = 0

    @classmethod
    async def tls(cls, port):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # telefon umjesto ovoga provjerava otisak
        return cls(*await asyncio.open_connection("127.0.0.1", port, ssl=ctx))

    @classmethod
    async def plain(cls, port):
        return cls(*await asyncio.open_connection("127.0.0.1", port))

    async def call(self, action, args=None):
        self.n += 1
        msg = {"v": 1, "type": "req", "id": self.n, "action": action, "args": args or {}}
        self.writer.write((json.dumps(msg) + "\n").encode())
        await self.writer.drain()
        line = await asyncio.wait_for(self.reader.readline(), 3)
        assert line, "veza zatvorena"
        return json.loads(line)

    async def closed(self):
        return await asyncio.wait_for(self.reader.read(), 3) == b""

    def server_cert_sha256(self):
        der = self.writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
        return hashlib.sha256(der).hexdigest()


def test_is_local_peer():
    for ok in ["192.168.0.5", "10.1.2.3", "172.16.0.1", "127.0.0.1", "fe80::1", "::ffff:192.168.1.2"]:
        assert is_local_peer(ok), ok
    for bad in ["8.8.8.8", "2a00:1450::1", "", "nije-ip"]:
        assert not is_local_peer(bad), bad


async def test_wifi_info_only_over_local_tcp_and_matches_cert(service):
    app, wifi, tcp = service
    local = await Conn.plain(tcp.port)
    info = (await local.call("system.wifi"))["data"]
    assert info["enabled"] and info["port"] == wifi.port and len(info["token"]) >= 40

    c = await Conn.tls(wifi.port)
    assert c.server_cert_sha256() == info["cert_sha256"]
    hello = await c.call("system.hello", {"client": "test", "token": info["token"]})
    assert hello["ok"] and hello["data"]["transport"] == "wifi"
    assert (await c.call("system.ping"))["data"] == {"pong": True}
    # preko same Wi-Fi veze ključ se ne daje
    res = await c.call("system.wifi")
    assert res["ok"] is False and res["error"]["code"] == "unauthorized"


async def test_wifi_rejects_wrong_or_missing_token(service):
    app, wifi, tcp = service
    c = await Conn.tls(wifi.port)
    res = await c.call("system.ping")
    assert res["error"]["code"] == "unauthorized"
    assert await c.closed()

    c = await Conn.tls(wifi.port)
    res = await c.call("system.hello", {"token": "pogresan"})
    assert res["error"]["code"] == "unauthorized"
    assert await c.closed()


def test_credentials_are_created_once(tmp_path):
    c = WifiCredentials(tmp_path / "w")
    c.ensure()
    token, fp = c.token, c.cert_sha256()
    c.ensure()
    assert (c.token, c.cert_sha256()) == (token, fp)
    assert oct(c.key.stat().st_mode)[-3:] == "600" and oct(c.token_file.stat().st_mode)[-3:] == "600"
