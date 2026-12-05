import asyncio
import json

import pytest
from websockets.asyncio.server import serve

from bt_remote.errors import BadArgs
from bt_remote.modules.browser import normalize_url, search_url
from bt_remote.services.chrome import CdpConnection, CdpError, key_event_params


@pytest.mark.parametrize(
    "url, expected",
    [
        ("youtube.com", "https://youtube.com"),
        ("  https://www.google.com/x?y=1 ", "https://www.google.com/x?y=1"),
        ("http://192.168.1.1", "http://192.168.1.1"),
    ],
)
def test_normalize_url(url, expected):
    assert normalize_url(url) == expected


@pytest.mark.parametrize("url", ["", "   ", "ftp://x", "javascript://alert(1)", "file:///etc/passwd", "https://"])
def test_normalize_url_rejects(url):
    with pytest.raises(BadArgs):
        normalize_url(url)


def test_search_url_encodes():
    assert search_url(" ćevapi & pivo ") == "https://www.google.com/search?q=%C4%87evapi+%26+pivo"
    with pytest.raises(BadArgs):
        search_url("  ")
    with pytest.raises(BadArgs):
        search_url("x" * 2001)


def test_key_params_special_and_letters():
    down, up = key_event_params("Enter")
    assert down == {"type": "keyDown", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                    "nativeVirtualKeyCode": 13, "text": "\r", "unmodifiedText": "\r"}
    assert up["type"] == "keyUp" and "text" not in up

    down, _ = key_event_params("Backspace")
    assert down["type"] == "rawKeyDown" and "text" not in down

    down, _ = key_event_params("f")
    assert (down["key"], down["code"], down["windowsVirtualKeyCode"], down["text"]) == ("f", "KeyF", 70, "f")

    down, _ = key_event_params("5")
    assert (down["code"], down["windowsVirtualKeyCode"]) == ("Digit5", 53)

    down, _ = key_event_params("Space")
    assert (down["key"], down["text"]) == (" ", " ")


@pytest.mark.parametrize("key", ["F5", "ab", "č", ""])
def test_key_params_rejects(key):
    with pytest.raises(BadArgs):
        key_event_params(key)


@pytest.fixture
async def fake_chrome():
    """Mini CDP server: odgovara na pozive, šalje događaj, može prekinuti vezu."""
    state = {"conns": []}

    async def handler(ws):
        state["conns"].append(ws)
        async for raw in ws:
            msg = json.loads(raw)
            method = msg["method"]
            if method == "Echo":
                await ws.send(json.dumps({"id": msg["id"], "result": {"params": msg["params"],
                                                                      "session": msg.get("sessionId")}}))
            elif method == "Fail":
                await ws.send(json.dumps({"id": msg["id"], "error": {"code": -32000, "message": "ne valja"}}))
            elif method == "Emit":
                await ws.send(json.dumps({"method": "Page.loadEventFired", "params": {"t": 1}, "sessionId": "S1"}))
                await ws.send(json.dumps({"id": msg["id"], "result": {}}))
            elif method == "Hang":
                pass
            elif method == "Drop":
                await ws.close()

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        yield f"ws://127.0.0.1:{port}", state


async def test_cdp_call_result_error_and_event(fake_chrome):
    url, _ = fake_chrome
    conn = await CdpConnection.open(url)
    assert await conn.call("Echo", {"a": 1}, session_id="S1") == {"params": {"a": 1}, "session": "S1"}

    with pytest.raises(CdpError, match="ne valja"):
        await conn.call("Fail")

    events = []
    conn.add_listener(lambda m, p, s: events.append((m, p, s)))
    await conn.call("Emit")
    assert events == [("Page.loadEventFired", {"t": 1}, "S1")]

    with pytest.raises(CdpError, match="nije odgovorio"):
        await conn.call("Hang", timeout=0.1)
    await conn.close()


async def test_cdp_disconnect_fails_pending_and_future_calls(fake_chrome):
    url, _ = fake_chrome
    conn = await CdpConnection.open(url)
    with pytest.raises(ConnectionError):
        await conn.call("Drop")
    await asyncio.sleep(0.05)
    assert conn.closed
    with pytest.raises(ConnectionError):
        await conn.call("Echo")
