"""Wi-Fi transport: TLS preko lokalne mreže, brži od Bluetooth-a (Bluetooth ostaje rezerva).

Sigurnost:
- veza je šifrovana (TLS, sertifikat koji računar sam napravi);
- telefon provjerava otisak sertifikata, a računaru se dokazuje tajnim ključem;
  oboje dobija SAMO preko uparene Bluetooth veze (akcija system.wifi);
- primaju se samo veze sa adresa iz lokalne mreže.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import os
import secrets
import socket
import ssl
import subprocess
from pathlib import Path
from typing import Any

from ..server import Hub

log = logging.getLogger(__name__)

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
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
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
    def token(self) -> str:
        return self.token_file.read_text().strip()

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


class WifiTransport:
    def __init__(self, hub: Hub, port: int, credentials: WifiCredentials | None = None, host: str = "0.0.0.0"):
        self.hub = hub
        self.port = port
        self.host = host
        self.credentials = credentials or WifiCredentials()
        self._server: asyncio.Server | None = None
        self._token = ""

    async def start(self) -> None:
        # Greška ovdje ne smije srušiti servis: Bluetooth radi i bez Wi-Fi-ja.
        try:
            self.credentials.ensure()
            self._token = self.credentials.token
            self._server = await asyncio.start_server(
                self._on_client, self.host, self.port, ssl=self.credentials.ssl_context(), ssl_handshake_timeout=10,
            )
        except (OSError, subprocess.SubprocessError, ssl.SSLError) as e:
            log.error("Wi-Fi veza isključena, ne mogu je pokrenuti: %s", e)
            self._server = None
            return
        self.port = self._server.sockets[0].getsockname()[1]
        log.info("Wi-Fi (TLS) sluša na portu %d, adrese: %s", self.port, ", ".join(local_ipv4_addresses()) or "nema")

    def info(self) -> dict[str, Any]:
        """Sve što telefon treba za Wi-Fi vezu (šalje se samo preko Bluetooth-a)."""
        if self._server is None:
            return {"enabled": False}
        return {
            "enabled": True,
            "port": self.port,
            "addresses": local_ipv4_addresses(),
            "token": self._token,
            "cert_sha256": self.credentials.cert_sha256(),
        }

    async def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        addr = writer.get_extra_info("peername")
        host = addr[0] if addr else ""
        if not is_local_peer(host):
            log.warning("odbijena Wi-Fi veza sa %s: nije lokalna mreža", host or "?")
            writer.close()
            return
        peer = f"wifi:{host}"
        await self.hub.run_session(self.hub.create_session(reader, writer, peer, "wifi", auth_token=self._token))

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
