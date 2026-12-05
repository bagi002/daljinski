import json

import pytest

from bt_remote.errors import BadRequest, BadArgs
from bt_remote.protocol import LineSplitter, error_response, event_message, ok_response, parse_request


def req(**over):
    msg = {"v": 1, "type": "req", "id": 7, "action": "volume.up", "args": {"step": 5}}
    msg.update(over)
    return json.dumps(msg)


def test_parse_valid_request():
    r = parse_request(req().encode())
    assert (r.id, r.action, r.args, r.module, r.method) == (7, "volume.up", {"step": 5}, "volume", "up")


def test_parse_missing_args_defaults_to_empty():
    msg = {"v": 1, "type": "req", "id": "a", "action": "system.ping"}
    assert parse_request(json.dumps(msg)).args == {}


@pytest.mark.parametrize(
    "line",
    [
        b"nije json",
        b"\xff\xfe",
        b"[1,2]",
    ],
)
def test_parse_garbage(line):
    with pytest.raises(BadRequest) as e:
        parse_request(line)
    assert e.value.code == "bad_request"


@pytest.mark.parametrize(
    "over",
    [
        {"v": 2},
        {"type": "res"},
        {"action": "bez_tacke"},
        {"action": "Volume.Up"},
        {"action": 5},
        {"args": [1]},
    ],
)
def test_parse_invalid_fields_keep_id(over):
    with pytest.raises(BadRequest) as e:
        parse_request(req(**over))
    assert e.value.request_id == 7


@pytest.mark.parametrize("bad_id", [None, True, 1.5, [1]])
def test_parse_invalid_id(bad_id):
    with pytest.raises(BadRequest) as e:
        parse_request(req(id=bad_id))
    assert e.value.request_id is None


def test_responses_are_single_json_lines():
    ok = ok_response(3, {"level": 45, "naslov": "čćžšđ"})
    assert ok.endswith(b"\n") and ok.count(b"\n") == 1
    assert json.loads(ok) == {"v": 1, "type": "res", "id": 3, "ok": True, "data": {"level": 45, "naslov": "čćžšđ"}}

    err = json.loads(error_response(None, BadArgs("loše")))
    assert err == {"v": 1, "type": "res", "id": None, "ok": False, "error": {"code": "bad_args", "message": "loše"}}

    ev = json.loads(event_message("youtube.state", None))
    assert ev == {"v": 1, "type": "event", "name": "youtube.state", "data": {}}


def test_splitter_handles_chunks_crlf_and_empty_lines():
    s = LineSplitter(100)
    assert s.feed(b'{"a"') == []
    assert s.feed(b':1}\r\n\n  \n{"b":2}\n{"c"') == [b'{"a":1}', b'{"b":2}']
    assert s.feed(b":3}\n") == [b'{"c":3}']


def test_splitter_drops_too_long_line_and_recovers():
    s = LineSplitter(10)
    out = s.feed(b"x" * 25)
    assert out == [LineSplitter.TOO_LONG]
    assert s.feed(b"y" * 50) == []  # i dalje odbacuje, bez novih grešaka
    assert s.feed(b"zz\nok\n") == [b"ok"]


def test_splitter_too_long_line_in_single_chunk():
    s = LineSplitter(5)
    assert s.feed(b"1234567890\nkratko\n"[:11] + b"abc\n") == [LineSplitter.TOO_LONG, b"abc"]
