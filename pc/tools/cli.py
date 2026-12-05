#!/usr/bin/env python3
"""Test klijent za bt-remote preko razvojnog TCP-a (servis pokrenut sa --dev-tcp).

Primjeri:
    python tools/cli.py system.hello
    python tools/cli.py volume.up step=10
    python tools/cli.py browser.search query="vremenska prognoza"
    python tools/cli.py --follow youtube.state      # nastavi ispisivati događaje
    python tools/cli.py                             # interaktivni način

Vrijednosti argumenata se čitaju kao JSON (10, true, null, [1,2]),
a ako to ne uspije, kao tekst.
Koristi samo standardnu biblioteku, pa radi i bez venv-a.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import shlex
import sys
from typing import Any


def parse_args_kv(items: list[str]) -> dict[str, Any]:
    args: dict[str, Any] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"argument mora biti oblika ime=vrijednost: {item!r}")
        key, raw = item.split("=", 1)
        try:
            args[key] = json.loads(raw)
        except json.JSONDecodeError:
            args[key] = raw
    return args


class Client:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader = reader
        self.writer = writer
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[dict]] = {}
        self._reader_task = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        while True:
            line = await self.reader.readline()
            if not line:
                print("! veza zatvorena od strane servisa", file=sys.stderr)
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(ConnectionError("veza zatvorena"))
                return
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                print(f"! neispravan odgovor: {line!r}", file=sys.stderr)
                continue
            if msg.get("type") == "event":
                print(f"[događaj] {msg.get('name')}: {json.dumps(msg.get('data'), ensure_ascii=False)}")
                continue
            fut = self._pending.pop(msg.get("id"), None)
            if fut is not None and not fut.done():
                fut.set_result(msg)
            else:
                print(json.dumps(msg, ensure_ascii=False, indent=2))

    async def call(self, action: str, args: dict[str, Any], timeout: float = 35.0) -> dict:
        req_id = next(self._ids)
        fut: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        self._pending[req_id] = fut
        msg = {"v": 1, "type": "req", "id": req_id, "action": action, "args": args}
        self.writer.write((json.dumps(msg, ensure_ascii=False) + "\n").encode())
        await self.writer.drain()
        return await asyncio.wait_for(fut, timeout)


def print_response(msg: dict) -> bool:
    if msg.get("ok"):
        print(json.dumps(msg.get("data"), ensure_ascii=False, indent=2))
        return True
    err = msg.get("error", {})
    print(f"GREŠKA [{err.get('code')}]: {err.get('message')}", file=sys.stderr)
    return False


async def interactive(client: Client) -> None:
    print("Interaktivni način. Upiši npr.: system.ping  ili  volume.up step=10  (izlaz: Ctrl+D)")
    loop = asyncio.get_running_loop()
    while True:
        try:
            line = await loop.run_in_executor(None, input, "> ")
        except EOFError:
            print()
            return
        parts = shlex.split(line)
        if not parts:
            continue
        try:
            print_response(await client.call(parts[0], parse_args_kv(parts[1:])))
        except (ValueError, TimeoutError, ConnectionError) as e:
            print(f"! {e}", file=sys.stderr)
            if isinstance(e, ConnectionError):
                return


async def main_async(ns: argparse.Namespace) -> int:
    try:
        reader, writer = await asyncio.open_connection(ns.host, ns.port)
    except OSError as e:
        print(f"! ne mogu se spojiti na {ns.host}:{ns.port}: {e}", file=sys.stderr)
        print("  Da li servis radi sa --dev-tcp?  python -m bt_remote --dev-tcp", file=sys.stderr)
        return 1
    client = Client(reader, writer)
    try:
        if not ns.action:
            await interactive(client)
            return 0
        try:
            args = parse_args_kv(ns.args)
        except ValueError as e:
            print(f"! {e}", file=sys.stderr)
            return 2
        ok = print_response(await client.call(ns.action, args))
        if ns.follow:
            print("(čekam događaje, Ctrl+C za izlaz)")
            await asyncio.Event().wait()
        return 0 if ok else 1
    finally:
        writer.close()


def main() -> int:
    p = argparse.ArgumentParser(description="Test klijent za bt-remote (TCP)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--follow", action="store_true", help="poslije odgovora nastavi ispisivati događaje")
    p.add_argument("action", nargs="?", help="npr. system.hello")
    p.add_argument("args", nargs="*", help="ime=vrijednost")
    ns = p.parse_args()
    try:
        return asyncio.run(main_async(ns))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
