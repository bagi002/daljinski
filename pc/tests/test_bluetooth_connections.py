"""Bluetooth transport bez D-Bus-a: BlueZ bi predao fd socket-a, ovdje je to socketpair."""

import asyncio
import json
import os
import socket

import pytest
from dbus_fast.errors import DBusError

from bt_remote.app import App
from bt_remote.config import Config
from bt_remote.transport.bluetooth import BluetoothTransport

PHONE = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01"
OTHER = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_02"


@pytest.fixture
async def setup():
    app = App(Config.from_dict({"allowed_devices": ["AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02"]}))
    await app.start()
    bt = BluetoothTransport(app.hub, app.config)
    yield app, bt
    await app.stop()


async def connect(bt, device):
    """Simulira BlueZ NewConnection; vraća (reader, writer) "telefona"."""
    server_side, phone_side = socket.socketpair()
    bt._new_connection(device, os.dup(server_side.fileno()))
    server_side.close()
    return await asyncio.open_connection(sock=phone_side)


async def ping(reader, writer, id=1):
    writer.write((json.dumps({"v": 1, "type": "req", "id": id, "action": "system.ping"}) + "\n").encode())
    await writer.drain()
    return json.loads(await asyncio.wait_for(reader.readline(), 3))


async def wait_for(cond):
    for _ in range(100):
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("uslov nije ispunjen")


async def test_connection_from_fd_works(setup):
    app, bt = setup
    r, w = await connect(bt, PHONE)
    assert (await ping(r, w))["data"] == {"pong": True}
    assert [s.peer for s in app.hub.sessions] == ["AA:BB:CC:DD:EE:01"]
    w.close()
    await wait_for(lambda: app.hub.client_count() == 0)


async def test_not_allowed_device_rejected(setup):
    app, bt = setup
    a, b = socket.socketpair()
    fd = os.dup(a.fileno())
    with pytest.raises(DBusError) as e:
        bt._new_connection("/org/bluez/hci0/dev_11_22_33_44_55_66", fd)
    assert e.value.type == "org.bluez.Error.Rejected"
    with pytest.raises(OSError):
        os.fstat(fd)  # fd je zatvoren
    a.close()
    b.close()


async def test_new_phone_connection_replaces_old(setup):
    app, bt = setup
    r1, w1 = await connect(bt, PHONE)
    assert (await ping(r1, w1))["ok"]
    r2, w2 = await connect(bt, OTHER)
    assert (await ping(r2, w2))["ok"]
    assert await asyncio.wait_for(r1.read(), 3) == b""  # stara veza zatvorena
    await wait_for(lambda: [s.peer for s in app.hub.sessions] == ["AA:BB:CC:DD:EE:02"])
    w1.close()
    w2.close()


async def test_bluez_request_disconnection(setup):
    app, bt = setup
    r, w = await connect(bt, PHONE)
    assert (await ping(r, w))["ok"]
    bt._request_disconnection(PHONE)
    assert await asyncio.wait_for(r.read(), 3) == b""
    await wait_for(lambda: app.hub.client_count() == 0)
    w.close()
