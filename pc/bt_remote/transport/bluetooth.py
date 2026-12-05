"""Bluetooth RFCOMM transport preko BlueZ D-Bus Profile API-ja.

Servis registruje profil sa našim UUID-om (ProfileManager1.RegisterProfile).
BlueZ objavi SDP zapis, sluša na RFCOMM kanalu i za svaku vezu pozove
Profile1.NewConnection sa file descriptor-om socket-a. Root nije potreban.
"""

import asyncio
import logging
import os
import re
import socket

from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.errors import DBusError
from dbus_fast.service import ServiceInterface, method

from ..config import Config
from ..server import Hub, Session

log = logging.getLogger(__name__)

SERVICE_UUID = "5f1b6c2e-8a3d-4f7b-9c1e-2d4a6b8e0f13"
PROFILE_PATH = "/org/btremote/profile"
# Standardni Serial Port Profile: samo za testiranje sa terminal aplikacijama (bluetooth.spp_compat).
SPP_UUID = "00001101-0000-1000-8000-00805f9b34fb"
SPP_PROFILE_PATH = "/org/btremote/profile_spp"
_BLUEZ = "org.bluez"
_DEV_PATH_RE = re.compile(r"dev_([0-9A-Fa-f]{2}(?:_[0-9A-Fa-f]{2}){5})$")


def address_from_device_path(path: str) -> str:
    """/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF -> AA:BB:CC:DD:EE:FF"""
    m = _DEV_PATH_RE.search(path)
    return m.group(1).replace("_", ":").upper() if m else path


# dbus-fast čita D-Bus potpise iz anotacija, zato su ovdje tekstualne ('o', 'h', ...).
class _Profile1(ServiceInterface):
    def __init__(self, owner: "BluetoothTransport", path: str):
        super().__init__("org.bluez.Profile1")
        self._owner = owner
        self._path = path

    @method()
    def Release(self):  # noqa: N802 (ime diktira BlueZ)
        log.info("BlueZ je oslobodio profil %s", self._path)
        self._owner._registered.discard(self._path)

    @method()
    def NewConnection(self, device: "o", fd: "h", fd_properties: "a{sv}"):  # noqa: F821, N802
        self._owner._new_connection(device, fd)

    @method()
    def RequestDisconnection(self, device: "o"):  # noqa: F821, N802
        self._owner._request_disconnection(device)


class BluetoothTransport:
    def __init__(self, hub: Hub, config: Config):
        self.hub = hub
        self.config = config
        self._bus: MessageBus | None = None
        # (putanja, UUID, RFCOMM kanal, ime)
        self._profiles = [(PROFILE_PATH, SERVICE_UUID, config.bluetooth_channel, "bt-remote")]
        if config.bluetooth_spp_compat:
            self._profiles.append((SPP_PROFILE_PATH, SPP_UUID, config.bluetooth_channel + 1, "bt-remote SPP (test)"))
        self._registered: set[str] = set()
        self._sessions: dict[str, Session] = {}  # device path -> sesija
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        self._bus = await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True).connect()
        for path, *_ in self._profiles:
            self._bus.export(path, _Profile1(self, path))
        self._bus.add_message_handler(self._on_bus_message)
        await self._dbus_call(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s",
            [f"type='signal',sender='org.freedesktop.DBus',interface='org.freedesktop.DBus',"
             f"member='NameOwnerChanged',arg0='{_BLUEZ}'"],
        )
        if not await self._register():
            log.warning("Bluetooth servis (bluetoothd) trenutno nije dostupan, čekam da se pokrene")

    async def stop(self) -> None:
        for s in list(self._sessions.values()):
            s.close()
        if self._bus is not None:
            for path in list(self._registered):
                try:
                    await self._dbus_call(_BLUEZ, "/org/bluez", "org.bluez.ProfileManager1",
                                          "UnregisterProfile", "o", [path])
                except DBusError as e:
                    log.debug("UnregisterProfile %s: %s", path, e)
            self._registered.clear()
            self._bus.disconnect()
            self._bus = None

    # --- registracija profila ------------------------------------------------

    async def _register(self) -> bool:
        """Registruje sve profile. Vraća False ako bluetoothd nije dostupan."""
        for path, uuid, channel, name in self._profiles:
            if path in self._registered:
                continue
            if not await self._register_one(path, uuid, channel, name):
                return False
        return True

    async def _register_one(self, path: str, uuid: str, channel: int, name: str) -> bool:
        options = {
            "Name": Variant("s", name),
            "Role": Variant("s", "server"),
            "Channel": Variant("q", channel),
            "RequireAuthentication": Variant("b", True),
            "RequireAuthorization": Variant("b", False),
            "AutoConnect": Variant("b", False),
        }
        try:
            await self._dbus_call(_BLUEZ, "/org/bluez", "org.bluez.ProfileManager1", "RegisterProfile",
                                  "osa{sv}", [path, uuid, options])
        except DBusError as e:
            if e.type == "org.bluez.Error.AlreadyExists":
                self._registered.add(path)
                return True
            if e.type in ("org.freedesktop.DBus.Error.ServiceUnknown", "org.freedesktop.DBus.Error.NameHasNoOwner"):
                return False
            log.error("registracija Bluetooth profila nije uspjela: %s: %s", e.type, e.text)
            return False
        self._registered.add(path)
        log.info("Bluetooth profil '%s' registrovan (UUID %s, RFCOMM kanal %d)", name, uuid, channel)
        return True

    def _on_bus_message(self, msg: Message) -> bool:
        if (
            msg.message_type == MessageType.SIGNAL
            and msg.member == "NameOwnerChanged"
            and msg.body
            and msg.body[0] == _BLUEZ
        ):
            new_owner = msg.body[2]
            if new_owner:
                log.info("bluetoothd je (ponovo) pokrenut, registrujem profil")
                self._spawn(self._register_with_retry())
            else:
                log.warning("bluetoothd je zaustavljen")
                self._registered.clear()
                for s in list(self._sessions.values()):
                    s.close()
        return False  # ne "trošimo" poruku, neka je vide i drugi handler-i

    async def _register_with_retry(self) -> None:
        for delay in (0, 1, 2, 5):
            await asyncio.sleep(delay)
            if await self._register():
                return
        log.error("nisam uspio registrovati Bluetooth profil nakon restarta bluetoothd")

    # --- veze ----------------------------------------------------------------

    def _new_connection(self, device: str, fd: int) -> None:
        address = address_from_device_path(device)
        if not self.config.is_device_allowed(address):
            os.close(fd)
            log.warning("odbijena veza od %s: uređaj nije u allowed_devices", address)
            raise DBusError("org.bluez.Error.Rejected", "uređaj nije dozvoljen")
        try:
            sock = socket.socket(fileno=fd)
        except OSError:
            os.close(fd)
            raise
        self._spawn(self._serve(device, address, sock))

    async def _serve(self, device: str, address: str, sock: socket.socket) -> None:
        # Samo jedan telefon u isto vrijeme: nova veza zamjenjuje staru
        # (čest slučaj: telefon se ponovo spaja prije nego što je stara veza istekla).
        for old in self.hub.sessions_of_kind("bluetooth"):
            log.info("[%s] zatvaram prethodnu vezu, spojio se %s", old.peer, address)
            old.close()
        try:
            sock.setblocking(False)
            reader, writer = await asyncio.open_connection(sock=sock)
        except OSError as e:
            log.error("[%s] ne mogu otvoriti Bluetooth socket: %s", address, e)
            sock.close()
            return
        session = self.hub.create_session(reader, writer, address, "bluetooth", device=address)
        self._sessions[device] = session
        try:
            await self.hub.run_session(session)
        finally:
            if self._sessions.get(device) is session:
                del self._sessions[device]

    def _request_disconnection(self, device: str) -> None:
        session = self._sessions.get(device)
        if session is not None:
            log.info("[%s] BlueZ traži prekid veze", session.peer)
            session.close()

    # --- pomoćno -------------------------------------------------------------

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _dbus_call(self, dest: str, path: str, iface: str, member: str, signature: str, body: list) -> Message:
        assert self._bus is not None
        reply = await self._bus.call(
            Message(destination=dest, path=path, interface=iface, member=member, signature=signature, body=body)
        )
        if reply.message_type == MessageType.ERROR:
            raise DBusError(reply.error_name, reply.body[0] if reply.body else "")
        return reply
