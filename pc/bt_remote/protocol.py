"""Protokol: JSON poruke, jedna po liniji (UTF-8, završava sa \\n). Vidi docs/PLAN.md, 3.1."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from . import PROTOCOL_VERSION
from .errors import BadRequest, RemoteError

MAX_LINE_BYTES = 64 * 1024
_ACTION_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


@dataclass
class Request:
    id: int | str
    action: str
    args: dict[str, Any] = field(default_factory=dict)

    @property
    def module(self) -> str:
        return self.action.split(".", 1)[0]

    @property
    def method(self) -> str:
        return self.action.split(".", 1)[1]


def parse_request(line: bytes | str) -> Request:
    """Parsira jednu liniju u zahtjev. Baca BadRequest ako poruka nije ispravna.

    Ako je id ispravan a ostatak nije, id se nalazi u BadRequest.request_id,
    da bi odgovor o grešci mogao nositi isti id.
    """
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        msg = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BadRequest(f"neispravan JSON: {e}") from None

    if not isinstance(msg, dict):
        raise BadRequest("poruka mora biti JSON objekat")

    req_id = msg.get("id")
    valid_id = isinstance(req_id, (int, str)) and not isinstance(req_id, bool)

    def fail(message: str) -> BadRequest:
        err = BadRequest(message)
        err.request_id = req_id if valid_id else None  # type: ignore[attr-defined]
        return err

    if msg.get("v") != PROTOCOL_VERSION:
        raise fail(f"nepodržana verzija protokola: {msg.get('v')!r} (podržana {PROTOCOL_VERSION})")
    if msg.get("type") != "req":
        raise fail(f"očekivan type 'req', dobijeno {msg.get('type')!r}")
    if not valid_id:
        raise fail("polje 'id' mora biti broj ili tekst")
    action = msg.get("action")
    if not isinstance(action, str) or not _ACTION_RE.match(action):
        raise fail("polje 'action' mora biti oblika 'modul.akcija'")
    args = msg.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise fail("polje 'args' mora biti JSON objekat")
    return Request(id=req_id, action=action, args=args)


def _encode(msg: dict[str, Any]) -> bytes:
    return (json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def ok_response(req_id: int | str | None, data: dict[str, Any] | None) -> bytes:
    return _encode({"v": PROTOCOL_VERSION, "type": "res", "id": req_id, "ok": True, "data": data or {}})


def error_response(req_id: int | str | None, error: RemoteError) -> bytes:
    return _encode(
        {
            "v": PROTOCOL_VERSION,
            "type": "res",
            "id": req_id,
            "ok": False,
            "error": {"code": error.code, "message": error.message},
        }
    )


def event_message(name: str, data: dict[str, Any] | None) -> bytes:
    return _encode({"v": PROTOCOL_VERSION, "type": "event", "name": name, "data": data or {}})


class LineSplitter:
    """Dijeli tok bajtova na linije. Predugu liniju odbacuje do sljedećeg \\n.

    feed() vraća listu stavki: bytes za cijelu liniju, ili TOO_LONG kad je linija odbačena.
    """

    TOO_LONG = object()

    def __init__(self, max_bytes: int = MAX_LINE_BYTES):
        self.max_bytes = max_bytes
        self._buf = bytearray()
        self._discarding = False

    def feed(self, data: bytes) -> list[Any]:
        out: list[Any] = []
        self._buf.extend(data)
        while True:
            nl = self._buf.find(b"\n")
            if nl < 0:
                if not self._discarding and len(self._buf) > self.max_bytes:
                    self._discarding = True
                    out.append(self.TOO_LONG)
                if self._discarding:
                    self._buf.clear()
                return out
            line = bytes(self._buf[:nl])
            del self._buf[: nl + 1]
            if self._discarding:
                self._discarding = False
                continue
            if len(line) > self.max_bytes:
                out.append(self.TOO_LONG)
                continue
            line = line.rstrip(b"\r")
            if line.strip():
                out.append(line)
