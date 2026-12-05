"""TCP transport, samo za razvoj i testiranje bez telefona. Sluša isključivo na 127.0.0.1."""

from __future__ import annotations

import asyncio
import logging

from ..server import Hub

log = logging.getLogger(__name__)


class TcpTransport:
    def __init__(self, hub: Hub, port: int, host: str = "127.0.0.1"):
        self.hub = hub
        self.host = host
        self.port = port
        self._server: asyncio.Server | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._on_client, self.host, self.port)
        sock = self._server.sockets[0]
        self.port = sock.getsockname()[1]
        log.info("TCP (razvoj) sluša na %s:%d", self.host, self.port)

    async def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        addr = writer.get_extra_info("peername")
        peer = f"tcp:{addr[0]}:{addr[1]}" if addr else "tcp"
        await self.hub.run_session(self.hub.create_session(reader, writer, peer, "tcp"))

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
