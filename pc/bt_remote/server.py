"""Sesije klijenata (jedna spojena veza = jedna sesija) i Hub koji ih drži."""

from __future__ import annotations

import asyncio
import hmac
import logging
from typing import Any

from .context import current_transport
from .dispatcher import Dispatcher
from .errors import BadRequest, RemoteError
from .protocol import MAX_LINE_BYTES, LineSplitter, error_response, event_message, parse_request

log = logging.getLogger(__name__)

_QUEUE_SIZE = 256
_READ_CHUNK = 4096


class Session:
    """Jedna veza sa klijentom. Zahtjevi se obrađuju paralelno, slanje ide kroz red."""

    def __init__(
        self,
        hub: Hub,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        peer: str,
        kind: str,
        auth_token: str | None = None,
    ):
        self.hub = hub
        # Ako je postavljen, prva poruka mora biti system.hello sa ovim "token"-om.
        self.auth_token = auth_token
        self.authenticated = auth_token is None
        self.reader = reader
        self.writer = writer
        self.peer = peer
        self.kind = kind
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=_QUEUE_SIZE)
        self._tasks: set[asyncio.Task[None]] = set()
        self._closed = False

    async def run(self) -> None:
        log.info("[%s] klijent spojen (%s)", self.peer, self.kind)
        writer_task = asyncio.create_task(self._writer_loop())
        splitter = LineSplitter(MAX_LINE_BYTES)
        try:
            while not self._closed:
                data = await self.reader.read(_READ_CHUNK)
                if not data:
                    break
                for item in splitter.feed(data):
                    if item is LineSplitter.TOO_LONG:
                        err = BadRequest(f"poruka je duža od {MAX_LINE_BYTES} bajtova, odbačena")
                        await self._send(error_response(None, err))
                    else:
                        task = asyncio.create_task(self._handle_line(item))
                        self._tasks.add(task)
                        task.add_done_callback(self._tasks.discard)
        except (ConnectionError, OSError) as e:
            log.info("[%s] veza prekinuta: %s", self.peer, e)
        finally:
            self._closed = True
            for task in list(self._tasks):
                task.cancel()
            writer_task.cancel()
            await asyncio.gather(writer_task, *self._tasks, return_exceptions=True)
            self._close_writer()
            log.info("[%s] klijent odspojen", self.peer)

    async def _handle_line(self, line: bytes) -> None:
        try:
            req = parse_request(line)
        except BadRequest as e:
            log.warning("[%s] neispravna poruka: %s", self.peer, e.message)
            await self._send(error_response(getattr(e, "request_id", None), e))
            return
        if not self.authenticated:
            token = req.args.get("token") if req.action == "system.hello" else None
            assert self.auth_token is not None
            if not isinstance(token, str) or not hmac.compare_digest(token.encode(), self.auth_token.encode()):
                log.warning("[%s] odbijena veza: pogrešan ili nedostaje ključ (%s)", self.peer, req.action)
                await self._send(error_response(req.id, RemoteError("pogrešan ključ za Wi-Fi vezu", "unauthorized")))
                await asyncio.sleep(0.2)  # da odgovor stigne prije zatvaranja
                self.close()
                return
            self.authenticated = True
        current_transport.set(self.kind)
        await self._send(await self.hub.dispatcher.handle(req, self.peer))

    async def _send(self, data: bytes) -> None:
        if not self._closed:
            await self._queue.put(data)

    def send_event(self, data: bytes) -> None:
        """Događaj: ako je red pun (klijent ne čita), događaj se odbacuje."""
        if self._closed:
            return
        try:
            self._queue.put_nowait(data)
        except asyncio.QueueFull:
            log.warning("[%s] red za slanje je pun, događaj odbačen", self.peer)

    async def _writer_loop(self) -> None:
        try:
            while True:
                data = await self._queue.get()
                self.writer.write(data)
                await self.writer.drain()
        except (ConnectionError, OSError) as e:
            log.info("[%s] slanje nije uspjelo: %s", self.peer, e)
            self.close()

    def close(self) -> None:
        """Zatvara vezu; run() se nakon toga završava."""
        if not self._closed:
            self._closed = True
            self._close_writer()

    def _close_writer(self) -> None:
        try:
            self.writer.close()
        except Exception:  # transport je možda već zatvoren
            pass


class Hub:
    def __init__(self, dispatcher: Dispatcher):
        self.dispatcher = dispatcher
        self.sessions: set[Session] = set()

    def create_session(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        peer: str,
        kind: str,
        auth_token: str | None = None,
    ) -> Session:
        return Session(self, reader, writer, peer, kind, auth_token)

    async def run_session(self, session: Session) -> None:
        self.sessions.add(session)
        try:
            await session.run()
        finally:
            self.sessions.discard(session)

    def sessions_of_kind(self, kind: str) -> list[Session]:
        return [s for s in self.sessions if s.kind == kind]

    def broadcast(self, name: str, data: dict[str, Any]) -> None:
        if not self.sessions:
            return
        msg = event_message(name, data)
        for s in list(self.sessions):
            s.send_event(msg)

    def client_count(self) -> int:
        return len(self.sessions)

    def close_all(self) -> None:
        for s in list(self.sessions):
            s.close()
