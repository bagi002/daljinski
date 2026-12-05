"""Modul system: rukovanje (hello) i provjera veze (ping)."""

import socket

from .. import PROTOCOL_VERSION, __version__
from ..module import Module, action


class SystemModule(Module):
    name = "system"

    @action("hello")
    async def hello(self, client: str = "", app_version: str = "") -> dict:
        if client or app_version:
            self.log.info("klijent: %s %s", client or "?", app_version)
        assert self.ctx.registry is not None
        return {
            "server_version": __version__,
            "protocol": PROTOCOL_VERSION,
            "hostname": socket.gethostname(),
            "modules": self.ctx.registry.describe(),
        }

    @action("ping")
    async def ping(self) -> dict:
        return {"pong": True}
