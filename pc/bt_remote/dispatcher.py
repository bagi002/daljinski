"""Dispečer: zahtjev -> akcija modula -> odgovor. Nikad ne baca izuzetak prema transportu."""

from __future__ import annotations

import asyncio
import logging
import time

from .errors import ActionFailed, RemoteError
from .module import ModuleRegistry
from .protocol import Request, error_response, ok_response

log = logging.getLogger(__name__)


class Dispatcher:
    def __init__(self, registry: ModuleRegistry, action_timeout_s: float = 30.0):
        self.registry = registry
        self.action_timeout_s = action_timeout_s

    async def handle(self, req: Request, peer: str = "?") -> bytes:
        started = time.monotonic()
        deadline = asyncio.timeout(self.action_timeout_s)
        quiet = False
        try:
            bound = self.registry.get_action(req.action)
            quiet = bound.quiet
            async with deadline:
                data = await bound.call(req.args)
        except RemoteError as e:
            self._log(peer, req, started, f"greška {e.code}: {e.message}", logging.WARNING)
            return error_response(req.id, e)
        except TimeoutError:
            if deadline.expired():
                err = ActionFailed(f"akcija nije završena za {self.action_timeout_s:g} s")
            else:
                err = ActionFailed("isteklo vrijeme čekanja unutar akcije")
            self._log(peer, req, started, f"timeout: {err.message}", logging.WARNING)
            return error_response(req.id, err)
        except Exception as e:
            log.exception("[%s] neočekivana greška u akciji %s", peer, req.action)
            return error_response(req.id, RemoteError(f"interna greška: {type(e).__name__}: {e}", "internal"))
        self._log(peer, req, started, "ok", logging.DEBUG if quiet else logging.INFO)
        return ok_response(req.id, data)

    @staticmethod
    def _log(peer: str, req: Request, started: float, outcome: str, level: int) -> None:
        ms = (time.monotonic() - started) * 1000
        log.log(level, "[%s] %s (id=%s) -> %s, %.0f ms", peer, req.action, req.id, outcome, ms)
