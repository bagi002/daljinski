"""Kontekst koji svaki modul dobija kao self.ctx."""

from __future__ import annotations

from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Callable

from .config import Config

if TYPE_CHECKING:
    from .module import ModuleRegistry


# Preko čega je stigao zahtjev koji se trenutno obrađuje: "bluetooth", "wifi" ili "tcp".
current_transport: ContextVar[str] = ContextVar("current_transport", default="")
# Koji uređaj je poslao zahtjev (Bluetooth adresa telefona, i kad zahtjev stiže preko Wi-Fi-ja).
current_device: ContextVar[str] = ContextVar("current_device", default="")


class Context:
    def __init__(self, config: Config):
        self.config = config
        self.registry: ModuleRegistry | None = None
        # Zajednički servisi koje koristi više modula (npr. "chrome" u T3).
        self.services: dict[str, Any] = {}
        self._emit: Callable[[str, dict[str, Any]], None] | None = None
        self._client_count: Callable[[], int] = lambda: 0
        self._emit_to: Callable[[str, str, dict[str, Any]], bool] | None = None
        # Pozivaju se sa imenom uređaja kad ostane bez ijedne veze.
        self.device_gone_listeners: list[Callable[[str], None]] = []

    def bind_hub(
        self,
        emit: Callable[[str, dict[str, Any]], None],
        client_count: Callable[[], int],
        emit_to: Callable[[str, str, dict[str, Any]], bool] | None = None,
    ) -> None:
        self._emit = emit
        self._client_count = client_count
        self._emit_to = emit_to

    def device_gone(self, device: str) -> None:
        for listener in list(self.device_gone_listeners):
            listener(device)

    def emit(self, name: str, data: dict[str, Any] | None = None) -> None:
        """Šalje događaj svim spojenim klijentima. Ne čeka slanje."""
        if self._emit is not None:
            self._emit(name, data or {})

    def emit_to(self, device: str, name: str, data: dict[str, Any]) -> bool:
        """Događaj samo jednom uređaju (npr. njegov terminal). False ako nije poslan."""
        if self._emit_to is None:
            return False
        return self._emit_to(device, name, data)

    @property
    def client_count(self) -> int:
        """Broj trenutno spojenih klijenata (moduli mogu preskočiti posao kad je 0)."""
        return self._client_count()
