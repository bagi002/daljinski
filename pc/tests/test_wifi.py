"""Wi-Fi transport: TLS, ključ, i da se podaci za Wi-Fi daju samo preko Bluetooth-a/lokalnog TCP-a."""

import asyncio
import hashlib
import json
import ssl

import pytest

from bt_remote.app import App
from bt_remote.config import Config
from bt_remote.transport.tcp import TcpTransport
from bt_remote import server
from bt_remote.transport.wifi import LOCAL_DEVICE, WifiCredentials, WifiTransport, is_local_peer

PHONE = "AA:BB:CC:DD:EE:01"
PAIRED = {PHONE}


async def fake_is_paired(address):
    return address in PAIRED


@pytest.fixture
async def service(tmp_path):
    app = App(Config(allowed_devices=[PHONE]))
    wifi = WifiTransport(app.hub, port=0, config=app.config, credentials=WifiCredentials(tmp_path / "wifi"),
                         host="127.0.0.1", is_paired=fake_is_paired)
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
    assert info["token"].startswith(LOCAL_DEVICE + ".")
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
    token, fp = c.token_for(PHONE), c.cert_sha256()
    c.ensure()
    assert (c.token_for(PHONE), c.cert_sha256()) == (token, fp)
    assert oct(c.key.stat().st_mode)[-3:] == "600" and oct(c.token_file.stat().st_mode)[-3:] == "600"


async def test_token_is_per_device_and_revocable(service):
    app, wifi, _ = service
    creds = wifi.credentials
    phone_token = creds.token_for(PHONE)
    assert creds.token_for("AA:BB:CC:DD:EE:02") != phone_token
    assert await wifi.authenticate(phone_token, "wifi:192.168.0.50") == PHONE
    # tuđi ili izmišljen ključ
    assert await wifi.authenticate(phone_token[:-2] + "xx", "wifi:192.168.0.50") is None
    assert await wifi.authenticate("AA:BB:CC:DD:EE:02.abc", "wifi:192.168.0.50") is None
    assert await wifi.authenticate("nesto", "wifi:192.168.0.50") is None
    # lokalni ključ samo sa 127.0.0.1
    local = creds.token_for(LOCAL_DEVICE)
    assert await wifi.authenticate(local, "wifi:127.0.0.1") == LOCAL_DEVICE
    assert await wifi.authenticate(local, "wifi:192.168.0.50") is None
    # uklonjen sa liste dozvoljenih -> ključ više ne važi
    app.config.allowed_devices = []
    assert await wifi.authenticate(phone_token, "wifi:192.168.0.50") is None
    app.config.allowed_devices = [PHONE]
    # rasparen -> ključ više ne važi
    PAIRED.discard(PHONE)
    try:
        assert await wifi.authenticate(phone_token, "wifi:192.168.0.50") is None
    finally:
        PAIRED.add(PHONE)


async def test_no_events_or_client_count_before_login(service):
    app, wifi, tcp = service
    local = await Conn.plain(tcp.port)
    token = (await local.call("system.wifi"))["data"]["token"]
    c = await Conn.tls(wifi.port)
    await asyncio.sleep(0.05)
    assert app.hub.client_count() == 1  # samo lokalni TCP
    app.ctx.emit("youtube.state", {"title": "tajni naslov"})
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(c.reader.readline(), 0.3)
    assert (await c.call("system.hello", {"token": token}))["ok"]
    assert app.hub.client_count() == 2
    app.ctx.emit("youtube.state", {"title": "sada smije"})
    line = json.loads(await asyncio.wait_for(c.reader.readline(), 2))
    assert line["type"] == "event" and line["data"]["title"] == "sada smije"


async def test_silent_or_garbage_client_is_dropped(service, monkeypatch):
    app, wifi, _ = service
    monkeypatch.setattr(server, "LOGIN_TIMEOUT_S", 0.3)
    c = await Conn.tls(wifi.port)
    assert await c.closed()  # ćuti -> zatvoreno poslije roka
    c = await Conn.tls(wifi.port)
    c.writer.write(b"ovo nije json\n")
    await c.writer.drain()
    assert json.loads(await c.reader.readline())["ok"] is False
    assert await c.closed()
