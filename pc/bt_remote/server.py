"""Sesije klijenata (jedna spojena veza = jedna sesija) i Hub koji ih drži."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

from .context import current_device, current_transport
from .dispatcher import Dispatcher
from .errors import BadRequest, RemoteError
from .protocol import MAX_LINE_BYTES, LineSplitter, error_response, event_message, parse_request

log = logging.getLogger(__name__)

_QUEUE_SIZE = 256
_READ_CHUNK = 4096
# Najviše ovoliko zahtjeva jedne veze se obrađuje u isto vrijeme; preko toga se
# prestaje čitati dok se neki ne završi (spor klijent ne može napuniti memoriju).
MAX_IN_FLIGHT = 32
# Veza koja traži prijavu (Wi-Fi) mora poslati ispravan system.hello u ovom roku.
LOGIN_TIMEOUT_S = 10.0

# (token, peer) -> uređaj (npr. Bluetooth adresa telefona) ili None kad ključ ne važi
Authenticator = Callable[[str, str], Awaitable[str | None]]


class Session:
    """Jedna veza sa klijentom. Zahtjevi se obrađuju paralelno, slanje ide kroz red.

    Ako je dat `authenticator` (Wi-Fi), prva poruka mora biti system.hello sa "token"-om;
    do tada sesija ne prima događaje, ne broji se kao klijent i ne izvršava ništa.
    """

    def __init__(
        self,
        hub: Hub,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        peer: str,
        kind: str,
        authenticator: Authenticator | None = None,
        device: str | None = None,
    ):
        self.hub = hub
        self.authenticator = authenticator
        self.authenticated = authenticator is None
        self.reader = reader
        self.writer = writer
        self.peer = peer
        self.kind = kind
        # Ko je na drugom kraju (Bluetooth adresa telefona); isti telefon može imati
        # dvije veze dok prelazi sa Bluetooth-a na Wi-Fi.
        self.device = device or peer
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=_QUEUE_SIZE)
        self._tasks: set[asyncio.Task[None]] = set()
        self._slots = asyncio.Semaphore(MAX_IN_FLIGHT)
        self._closed = False

    async def run(self) -> None:
        log.info("[%s] klijent spojen (%s)", self.peer, self.kind)
        writer_task = asyncio.create_task(self._writer_loop())
        login_timer = None if self.authenticated else asyncio.create_task(self._login_deadline())
        splitter = LineSplitter(MAX_LINE_BYTES)
        try:
            while not self._closed:
                data = await self.reader.read(_READ_CHUNK)
                if not data:
                    break
                for item in splitter.feed(data):
                    if item is LineSplitter.TOO_LONG:
                        err = BadRequest(f"poruka je duža od {MAX_LINE_BYTES} bajtova, odbačena")
                        if self.authenticated:
                            await self._send(error_response(None, err))
                        else:
                            await self._reject(error_response(None, err))
                    else:
                        await self._slots.acquire()
                        task = asyncio.create_task(self._handle_line(item))
                        self._tasks.add(task)
                        task.add_done_callback(self._task_done)
        except (ConnectionError, OSError) as e:
            log.info("[%s] veza prekinuta: %s", self.peer, e)
        finally:
            self._closed = True
            if login_timer is not None:
                login_timer.cancel()
            for task in list(self._tasks):
                task.cancel()
            writer_task.cancel()
            await asyncio.gather(writer_task, *self._tasks, return_exceptions=True)
            self._close_writer()
            log.info("[%s] klijent odspojen", self.peer)

    def _task_done(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        self._slots.release()

    async def _login_deadline(self) -> None:
        await asyncio.sleep(LOGIN_TIMEOUT_S)
        if not self.authenticated:
            log.warning("[%s] nije se prijavio za %g s, zatvaram vezu", self.peer, LOGIN_TIMEOUT_S)
            self.close()

    async def _handle_line(self, line: bytes) -> None:
        try:
            req = parse_request(line)
        except BadRequest as e:
            log.warning("[%s] neispravna poruka: %s", self.peer, e.message)
            if self.authenticated:
                await self._send(error_response(getattr(e, "request_id", None), e))
            else:
                await self._reject(error_response(getattr(e, "request_id", None), e))
            return
        if not self.authenticated and not await self._authenticate(req):
            return
        current_transport.set(self.kind)
        current_device.set(self.device)
        await self._send(await self.hub.dispatcher.handle(req, self.peer))

    async def _authenticate(self, req) -> bool:
        assert self.authenticator is not None
        token = req.args.get("token") if req.action == "system.hello" else None
        device = None
        if isinstance(token, str) and token:
            try:
                device = await self.authenticator(token, self.peer)
            except Exception:
                log.exception("[%s] greška pri provjeri ključa", self.peer)
        if self.authenticated:  # u međuvremenu se prijavio drugi zahtjev iste veze
            return True
        if device is None:
            log.warning("[%s] odbijena veza: pogrešan, opozvan ili nedostaje ključ (%s)", self.peer, req.action)
            await self._reject(error_response(req.id, RemoteError("ključ za Wi-Fi vezu ne važi", "unauthorized")))
            return False
        self.device = device
        self.authenticated = True
        log.info("[%s] prijavljen telefon %s", self.peer, device)
        return True

    async def _reject(self, data: bytes) -> None:
        """Pošalje grešku i zatvori vezu (neprijavljen klijent)."""
        await self._send(data)
        await asyncio.sleep(0.2)  # da odgovor stigne prije zatvaranja
        self.close()

    async def _send(self, data: bytes) -> None:
        if not self._closed:
            await self._queue.put(data)

    def send_event(self, data: bytes) -> bool:
        """Događaj: ako je red pun (klijent ne čita), događaj se odbacuje (vraća False)."""
        if self._closed or not self.authenticated:
            return False
        try:
            self._queue.put_nowait(data)
        except asyncio.QueueFull:
            log.warning("[%s] red za slanje je pun, događaj odbačen", self.peer)
            return False
        return True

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
        # Poziva se kad uređaj ostane bez ijedne veze (npr. da se puste držane tipke).
        self.on_device_gone: Callable[[str], None] | None = None

    def create_session(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        peer: str,
        kind: str,
        authenticator: Authenticator | None = None,
        device: str | None = None,
    ) -> Session:
        return Session(self, reader, writer, peer, kind, authenticator, device)

    async def run_session(self, session: Session) -> None:
        self.sessions.add(session)
        try:
            await session.run()
        finally:
            self.sessions.discard(session)
            if (
                session.authenticated
                and self.on_device_gone is not None
                and not any(s.device == session.device and s.authenticated for s in self.sessions)
            ):
                try:
                    self.on_device_gone(session.device)
                except Exception:
                    log.exception("greška pri odlasku uređaja %s", session.device)

    def sessions_of_kind(self, kind: str) -> list[Session]:
        return [s for s in self.sessions if s.kind == kind]

    def broadcast(self, name: str, data: dict[str, Any]) -> None:
        if not self.sessions:
            return
        msg = event_message(name, data)
        for s in list(self.sessions):
            s.send_event(msg)

    def send_to_device(self, device: str, name: str, data: dict[str, Any]) -> bool:
        """Događaj samo vezama jednog uređaja. True ako ga je bar jedna primila u red."""
        msg = event_message(name, data)
        ok = False
        for s in list(self.sessions):
            if s.authenticated and s.device == device:
                ok = s.send_event(msg) or ok
        return ok

    def client_count(self) -> int:
        """Samo prijavljeni klijenti."""
        return sum(1 for s in self.sessions if s.authenticated)

    def close_all(self) -> None:
        for s in list(self.sessions):
            s.close()
