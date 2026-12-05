"""Kontekst koji svaki modul dobija kao self.ctx."""

from __future__ import annotations

from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Callable

from .config import Config

if TYPE_CHECKING:
    from .module import ModuleRegistry


# Preko čega je stigao zahtjev koji se trenutno obrađuje: "bluetooth", "wifi" ili "tcp".
current_transport: ContextVar[str] = ContextVar("current_transport", default="")


class Context:
    def __init__(self, config: Config):
        self.config = config
        self.registry: ModuleRegistry | None = None
        # Zajednički servisi koje koristi više modula (npr. "chrome" u T3).
        self.services: dict[str, Any] = {}
        self._emit: Callable[[str, dict[str, Any]], None] | None = None
        self._client_count: Callable[[], int] = lambda: 0

    def bind_hub(self, emit: Callable[[str, dict[str, Any]], None], client_count: Callable[[], int]) -> None:
        self._emit = emit
        self._client_count = client_count

    def emit(self, name: str, data: dict[str, Any] | None = None) -> None:
        """Šalje događaj svim spojenim klijentima. Ne čeka slanje."""
        if self._emit is not None:
            self._emit(name, data or {})

    @property
    def client_count(self) -> int:
        """Broj trenutno spojenih klijenata (moduli mogu preskočiti posao kad je 0)."""
        return self._client_count()
