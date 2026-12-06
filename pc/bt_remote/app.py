"""Sklapanje servisa: config -> kontekst -> moduli -> dispečer -> hub -> transporti."""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Protocol

from .config import Config
from .context import Context
from .dispatcher import Dispatcher
from .module import ModuleRegistry, build_registry
from .server import Hub

log = logging.getLogger(__name__)


class Transport(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...


class App:
    def __init__(self, config: Config, module_package: str = "bt_remote.modules"):
        self.config = config
        self.ctx = Context(config)
        self.registry: ModuleRegistry = build_registry(self.ctx, config.disabled_modules, module_package)
        self.ctx.registry = self.registry
        self.dispatcher = Dispatcher(self.registry, config.action_timeout_s)
        self.hub = Hub(self.dispatcher)
        self.ctx.bind_hub(self.hub.broadcast, self.hub.client_count, self.hub.send_to_device)
        self.hub.on_device_gone = self.ctx.device_gone
        self.transports: list[Transport] = []

    async def start(self) -> None:
        await self.registry.start_all()
        log.info("moduli: %s", ", ".join(self.registry.describe()))
        for t in self.transports:
            await t.start()

    async def stop(self) -> None:
        self.hub.close_all()
        for t in reversed(self.transports):
            try:
                await t.stop()
            except Exception:
                log.exception("greška pri gašenju transporta")
        await self.registry.stop_all()
        for name, service in list(self.ctx.services.items()):
            aclose = getattr(service, "aclose", None)
            if aclose is not None:
                try:
                    await aclose()
                except Exception:
                    log.exception("greška pri gašenju servisa '%s'", name)


async def run(app: App) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    try:
        await app.start()
        log.info("servis radi")
        await stop.wait()
        log.info("gašenje...")
    finally:
        await app.stop()
