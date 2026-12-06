"""Wi-Fi transport: TLS preko lokalne mreže, brži od Bluetooth-a (Bluetooth ostaje rezerva).

Sigurnost:
- veza je šifrovana (TLS, sertifikat koji računar sam napravi);
- telefon provjerava otisak sertifikata, a računaru se dokazuje ključem;
  oboje dobija SAMO preko uparene Bluetooth veze (akcija system.wifi);
- svaki telefon ima svoj ključ ("<bluetooth adresa>.<HMAC>"). Pri svakoj prijavi se
  provjerava da je telefon i dalje u allowed_devices i uparen sa računarom, pa
  uklanjanje sa liste ili rasparivanje odmah ukida i Wi-Fi pristup;
- primaju se samo veze sa adresa iz lokalne mreže, a ko se ne prijavi za 10 s ili
  pošalje pogrešan ključ, veza mu se zatvara (server.py).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import ssl
import subprocess
from pathlib import Path
from typing import Any

from ..config import Config
from ..server import Hub

TLS_HANDSHAKE_TIMEOUT_S = 10
log = logging.getLogger(__name__)

# Pseudo-uređaj za lokalni razvojni TCP (tools/cli.py): smije se prijaviti samo sa 127.0.0.1.
LOCAL_DEVICE = "local"
_MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")

# Virtuelni mrežni interfejsi kojima telefon ne može prići.
_SKIP_IFACES = ("docker", "br-", "veth", "virbr", "lxc", "tailscale", "wg", "tun", "zt")


def default_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "bt-remote" / "wifi"


def is_local_peer(host: str) -> bool:
    """Samo lokalna mreža: privatne, link-local i loopback adrese."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:  # ::ffff:192.168.x.x
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_link_local or ip.is_loopback


class WifiCredentials:
    """Sertifikat, privatni ključ i tajni ključ za telefon (pravi ih jednom, čuva u dir)."""

    def __init__(self, directory: Path | None = None):
        self.dir = directory or default_dir()
        self.cert = self.dir / "cert.pem"
        self.key = self.dir / "key.pem"
        self.token_file = self.dir / "token"

    def ensure(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        if not (self.cert.exists() and self.key.exists()):
            log.info("pravim TLS sertifikat za Wi-Fi vezu (%s)", self.dir)
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                 "-nodes", "-keyout", str(self.key), "-out", str(self.cert), "-days", "7300",
                 "-subj", "/CN=daljinski"],
                check=True, capture_output=True, timeout=30,
            )
            os.chmod(self.key, 0o600)
        if not self.token_file.exists():
            self.token_file.write_text(secrets.token_urlsafe(32))
            os.chmod(self.token_file, 0o600)

    @property
    def master_key(self) -> bytes:
        """Tajna računara iz koje se izvode ključevi telefona (nikad se ne šalje)."""
        return self.token_file.read_text().strip().encode()

    def token_for(self, device: str) -> str:
        sig = hmac.new(self.master_key, device.encode(), hashlib.sha256).digest()
        return f"{device}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"

    def device_for(self, token: str) -> str | None:
        """Uređaj kojem ključ pripada, ili None kad ključ nije ispravan."""
        device, _, _ = token.rpartition(".")
        if not device or not (device == LOCAL_DEVICE or _MAC_RE.match(device)):
            return None
        return device if hmac.compare_digest(token.encode(), self.token_for(device).encode()) else None

    def cert_sha256(self) -> str:
        der = ssl.PEM_cert_to_DER_cert(self.cert.read_text())
        return hashlib.sha256(der).hexdigest()

    def ssl_context(self) -> ssl.SSLContext:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(self.cert, self.key)
        return ctx


def primary_ipv4() -> str | None:
    """Adresa preko koje računar izlazi na mrežu (UDP connect ne šalje ništa)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return None


def local_ipv4_addresses() -> list[str]:
    """Privatne IPv4 adrese računara, glavna prva."""
    found: list[str] = []
    try:
        out = subprocess.run(["ip", "-j", "-4", "addr", "show", "up"], capture_output=True, text=True, timeout=3).stdout
        for iface in json.loads(out or "[]"):
            name = iface.get("ifname", "")
            if name == "lo" or name.startswith(_SKIP_IFACES):
                continue
            for a in iface.get("addr_info", []):
                ip = a.get("local")
                if ip and ipaddress.ip_address(ip).is_private:
                    found.append(ip)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        log.debug("ip addr nije uspio: %s", e)
    primary = primary_ipv4()
    if primary and ipaddress.ip_address(primary).is_private and not primary.startswith("127."):
        found = [primary] + [ip for ip in found if ip != primary]
    return list(dict.fromkeys(found))


async def bluez_is_paired(address: str) -> bool:
    """Da li je uređaj (još) uparen sa računarom, po BlueZ-u. Greška = ne (ne puštamo)."""
    from dbus_fast import BusType, Message, MessageType
    from dbus_fast.aio import MessageBus

    bus = None
    try:
        bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        reply = await bus.call(Message(
            destination="org.bluez", path="/", interface="org.freedesktop.DBus.ObjectManager",
            member="GetManagedObjects",
        ))
        if reply.message_type == MessageType.ERROR:
            log.warning("BlueZ ne odgovara (%s), Wi-Fi prijava odbijena", reply.error_name)
            return False
        for ifaces in reply.body[0].values():
            dev = ifaces.get("org.bluez.Device1")
            if dev and str(dev["Address"].value).upper() == address.upper():
                return bool(dev["Paired"].value)
        return False
    except Exception as e:
        log.warning("ne mogu provjeriti uparenost %s: %s", address, e)
        return False
    finally:
        if bus is not None:
            bus.disconnect()


class WifiTransport:
    def __init__(
        self,
        hub: Hub,
        port: int,
        config: Config | None = None,
        credentials: WifiCredentials | None = None,
        host: str = "0.0.0.0",
        is_paired=bluez_is_paired,
    ):
        self.hub = hub
        self.port = port
        self.host = host
        self.config = config or Config()
        self.credentials = credentials or WifiCredentials()
        self.is_paired = is_paired
        self._server: asyncio.Server | None = None
        self._ssl: ssl.SSLContext | None = None

    async def start(self) -> None:
        # Greška ovdje ne smije srušiti servis: Bluetooth radi i bez Wi-Fi-ja.
        try:
            self.credentials.ensure()
            self._ssl = self.credentials.ssl_context()
            # TLS se pokreće ručno u _on_client, da se neuspjelo rukovanje vidi u logu.
            self._server = await asyncio.start_server(self._on_client, self.host, self.port)
        except (OSError, subprocess.SubprocessError, ssl.SSLError) as e:
            log.error("Wi-Fi veza isključena, ne mogu je pokrenuti: %s", e)
            self._server = None
            return
        self.port = self._server.sockets[0].getsockname()[1]
        log.info("Wi-Fi (TLS) sluša na portu %d, adrese: %s", self.port, ", ".join(local_ipv4_addresses()) or "nema")

    def info(self, device: str) -> dict[str, Any]:
        """Sve što telefon `device` treba za Wi-Fi vezu (šalje se samo preko Bluetooth-a)."""
        if self._server is None:
            return {"enabled": False}
        return {
            "enabled": True,
            "port": self.port,
            "addresses": local_ipv4_addresses(),
            "token": self.credentials.token_for(device),
            "cert_sha256": self.credentials.cert_sha256(),
        }

    async def authenticate(self, token: str, peer: str) -> str | None:
        """Ključ -> telefon, samo ako je i dalje dozvoljen i uparen."""
        device = self.credentials.device_for(token)
        if device is None:
            return None
        if device == LOCAL_DEVICE:
            host = peer.removeprefix("wifi:")
            return device if host and ipaddress.ip_address(host).is_loopback else None
        if not self.config.is_device_allowed(device):
            log.warning("Wi-Fi ključ telefona %s je opozvan: nije u allowed_devices", device)
            return None
        if not await self.is_paired(device):
            log.warning("Wi-Fi ključ telefona %s je opozvan: telefon više nije uparen", device)
            return None
        return device

    async def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        addr = writer.get_extra_info("peername")
        host = addr[0] if addr else ""
        if not is_local_peer(host):
            log.warning("odbijena Wi-Fi veza sa %s: nije lokalna mreža", host or "?")
            writer.close()
            return
        try:
            await writer.start_tls(self._ssl, ssl_handshake_timeout=TLS_HANDSHAKE_TIMEOUT_S)
        except (OSError, ssl.SSLError, asyncio.TimeoutError, ConnectionError) as e:
            log.info("Wi-Fi veza sa %s nije uspjela (TLS): %s", host, e or type(e).__name__)
            writer.close()
            return
        peer = f"wifi:{host}"
        await self.hub.run_session(self.hub.create_session(reader, writer, peer, "wifi", authenticator=self.authenticate))

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
