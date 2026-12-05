"""Modul system: rukovanje (hello) i provjera veze (ping)."""

import socket

from .. import PROTOCOL_VERSION, __version__
from ..context import current_device, current_transport
from ..errors import RemoteError
from ..module import Module, action


class SystemModule(Module):
    name = "system"

    @action("hello")
    async def hello(self, client: str = "", app_version: str = "", token: str = "") -> dict:
        """token: ključ za Wi-Fi vezu (provjerava ga Session prije ove akcije)."""
        if client or app_version:
            self.log.info("klijent: %s %s (%s)", client or "?", app_version, current_transport.get() or "?")
        assert self.ctx.registry is not None
        return {
            "server_version": __version__,
            "protocol": PROTOCOL_VERSION,
            "hostname": socket.gethostname(),
            "modules": self.ctx.registry.describe(),
            "transport": current_transport.get(),
        }

    @action("ping", quiet=True)
    async def ping(self) -> dict:
        return {"pong": True}

    @action("wifi")
    async def wifi(self) -> dict:
        """Podaci za Wi-Fi vezu (adrese, port, ključ, otisak sertifikata).

        Šalju se samo preko Bluetooth-a (uparen i dozvoljen telefon) ili lokalnog
        razvojnog TCP-a, nikad preko same Wi-Fi veze.
        """
        transport = current_transport.get()
        if transport not in ("bluetooth", "tcp"):
            raise RemoteError("podaci za Wi-Fi se daju samo preko Bluetooth-a", "unauthorized")
        wifi = self.ctx.services.get("wifi")
        if wifi is None:
            return {"enabled": False}
        # Ključ je vezan za telefon (njegovu Bluetooth adresu); lokalni razvojni TCP dobija
        # ključ koji važi samo sa 127.0.0.1.
        from ..transport.wifi import LOCAL_DEVICE

        return wifi.info(current_device.get() if transport == "bluetooth" else LOCAL_DEVICE)
