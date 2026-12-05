"""Modularni sistem: bazna klasa Module, dekorator @action i registar modula.

Novi modul = novi fajl u bt_remote/modules/ sa klasom koja nasljeđuje Module:

    class VolumeModule(Module):
        name = "volume"

        @action("up")
        async def up(self, step: int = 5) -> dict:
            ...

Argumenti iz zahtjeva se provjeravaju po potpisu funkcije (int, float, bool, str,
list, dict, X | None). Akcija vraća dict (ili None) koji ide u "data" odgovora.
"""

from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
import types
import typing
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, ClassVar

from .errors import BadArgs, UnknownAction

if TYPE_CHECKING:
    from .context import Context

log = logging.getLogger(__name__)

_ACTION_ATTR = "_bt_remote_action"
_QUIET_ATTR = "_bt_remote_quiet"
_MISSING = inspect.Parameter.empty


def action(name: str | None = None, *, quiet: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Označava metodu modula kao akciju dostupnu telefonu.

    quiet=True: uspješni pozivi se ne bilježe u log (npr. pomjeranje miša, desetine puta u sekundi).
    """

    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        setattr(fn, _ACTION_ATTR, name or fn.__name__)
        setattr(fn, _QUIET_ATTR, quiet)
        return fn

    return deco


class Module:
    """Bazna klasa za module. Podklasa mora postaviti `name`."""

    name: ClassVar[str] = ""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.log = logging.getLogger(f"bt_remote.modules.{self.name}")

    async def start(self) -> None:
        """Poziva se jednom pri pokretanju servisa."""

    async def stop(self) -> None:
        """Poziva se pri gašenju servisa."""

    @classmethod
    def action_names(cls) -> dict[str, str]:
        """Mapa: ime akcije -> ime metode."""
        result: dict[str, str] = {}
        for attr, value in inspect.getmembers(cls, inspect.isfunction):
            act = getattr(value, _ACTION_ATTR, None)
            if act is not None:
                result[act] = attr
        return result


# --- provjera argumenata -------------------------------------------------------

_TYPE_NAMES = {int: "broj", float: "broj", bool: "true/false", str: "tekst", list: "lista", dict: "objekat"}


@dataclass
class _Param:
    name: str
    types: tuple[type, ...] | None  # None = bilo šta
    allow_none: bool
    default: Any

    @property
    def required(self) -> bool:
        return self.default is _MISSING

    def convert(self, value: Any) -> Any:
        if value is None:
            if self.allow_none:
                return None
            raise BadArgs(f"argument '{self.name}' ne smije biti null")
        if self.types is None:
            return value
        for t in self.types:
            if t is bool and isinstance(value, bool):
                return value
            if t is int and isinstance(value, int) and not isinstance(value, bool):
                return value
            if t is float and isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
            if t in (str, list, dict) and isinstance(value, t):
                return value
        expected = " ili ".join(_TYPE_NAMES.get(t, t.__name__) for t in self.types)
        raise BadArgs(f"argument '{self.name}' mora biti {expected}")


def _unwrap_type(hint: Any) -> tuple[tuple[type, ...] | None, bool]:
    """Vraća (dozvoljeni tipovi, da li je None dozvoljen)."""
    if hint is _MISSING or hint is Any:
        return None, True
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        allow_none = False
        found: list[type] = []
        for arg in typing.get_args(hint):
            if arg is type(None):
                allow_none = True
                continue
            sub, _ = _unwrap_type(arg)
            if sub is None:
                return None, True
            found.extend(sub)
        return tuple(found), allow_none
    if origin is not None:  # list[str], dict[str, int] ...
        hint = origin
    if hint in _TYPE_NAMES:
        return (hint,), False
    raise TypeError(f"nepodržan tip argumenta: {hint!r}")


def _params_for(fn: Callable[..., Any]) -> list[_Param]:
    sig = inspect.signature(fn)
    hints = typing.get_type_hints(fn)
    params: list[_Param] = []
    for p in sig.parameters.values():
        if p.name == "self":
            continue
        if p.kind not in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
            raise TypeError(f"akcija {fn.__qualname__}: *args/**kwargs nisu podržani")
        types_, allow_none = _unwrap_type(hints.get(p.name, _MISSING))
        if p.default is None:
            allow_none = True
        params.append(_Param(p.name, types_, allow_none, p.default))
    return params


class BoundAction:
    def __init__(self, module: Module, action_name: str, method_name: str):
        self.module = module
        self.name = action_name
        self.full_name = f"{module.name}.{action_name}"
        self.fn = getattr(module, method_name)
        self.quiet = bool(getattr(self.fn, _QUIET_ATTR, False))
        self.params = _params_for(self.fn)

    def bind_args(self, args: dict[str, Any]) -> dict[str, Any]:
        known = {p.name for p in self.params}
        unknown = sorted(set(args) - known)
        if unknown:
            allowed = ", ".join(sorted(known)) or "nema argumenata"
            raise BadArgs(f"nepoznat argument: {', '.join(unknown)} (dozvoljeno: {allowed})")
        kwargs: dict[str, Any] = {}
        for p in self.params:
            if p.name in args:
                kwargs[p.name] = p.convert(args[p.name])
            elif p.required:
                raise BadArgs(f"nedostaje argument '{p.name}'")
        return kwargs

    async def call(self, args: dict[str, Any]) -> dict[str, Any]:
        kwargs = self.bind_args(args)
        result = self.fn(**kwargs)
        if inspect.isawaitable(result):
            result = await result
        if result is None:
            return {}
        if not isinstance(result, dict):
            raise TypeError(f"akcija {self.full_name} mora vratiti dict ili None, vratila {type(result).__name__}")
        return result


# --- registar --------------------------------------------------------------------


class ModuleRegistry:
    def __init__(self) -> None:
        self.modules: dict[str, Module] = {}
        self._actions: dict[str, BoundAction] = {}

    def add(self, module: Module) -> None:
        if not module.name:
            raise ValueError(f"{type(module).__name__} nema postavljen 'name'")
        if module.name in self.modules:
            raise ValueError(f"modul '{module.name}' je već registrovan")
        bound = [BoundAction(module, act, meth) for act, meth in module.action_names().items()]
        self.modules[module.name] = module
        for b in bound:
            self._actions[b.full_name] = b

    def remove(self, name: str) -> None:
        self.modules.pop(name, None)
        for key in [k for k in self._actions if k.split(".", 1)[0] == name]:
            del self._actions[key]

    def get_action(self, full_name: str) -> BoundAction:
        try:
            return self._actions[full_name]
        except KeyError:
            module = full_name.split(".", 1)[0]
            if module not in self.modules:
                raise UnknownAction(f"nepoznat modul '{module}'") from None
            raise UnknownAction(f"modul '{module}' nema akciju '{full_name.split('.', 1)[1]}'") from None

    def describe(self) -> dict[str, list[str]]:
        """{"volume": ["down", "up", ...], ...} za system.hello."""
        result: dict[str, list[str]] = {}
        for full_name in sorted(self._actions):
            module, act = full_name.split(".", 1)
            result.setdefault(module, []).append(act)
        for name in self.modules:
            result.setdefault(name, [])
        return dict(sorted(result.items()))

    async def start_all(self) -> None:
        for name, module in list(self.modules.items()):
            try:
                await module.start()
            except Exception:
                log.exception("modul '%s' nije uspio da se pokrene, isključujem ga", name)
                self.remove(name)

    async def stop_all(self) -> None:
        for name, module in list(self.modules.items()):
            try:
                await module.stop()
            except Exception:
                log.exception("greška pri gašenju modula '%s'", name)


def discover_module_classes(package: str = "bt_remote.modules") -> list[type[Module]]:
    """Učitava sve fajlove iz paketa i vraća klase modula u njima.

    Fajl koji se ne može učitati se preskače (uz grešku u logu), da jedan
    pokvaren modul ne obori cijeli servis.
    """
    pkg = importlib.import_module(package)
    classes: list[type[Module]] = []
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        full = f"{package}.{info.name}"
        try:
            mod = importlib.import_module(full)
        except Exception:
            log.exception("ne mogu učitati modul %s, preskačem", full)
            continue
        for obj in vars(mod).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, Module)
                and obj is not Module
                and obj.__module__ == mod.__name__
                and obj.name
            ):
                classes.append(obj)
    return classes


def build_registry(
    ctx: Context,
    disabled: list[str] | None = None,
    package: str = "bt_remote.modules",
) -> ModuleRegistry:
    registry = ModuleRegistry()
    disabled_set = set(disabled or [])
    if "system" in disabled_set:
        log.warning("modul 'system' se ne može isključiti (potreban za system.hello)")
        disabled_set.discard("system")
    for cls in discover_module_classes(package):
        if cls.name in disabled_set:
            log.info("modul '%s' je isključen u konfiguraciji", cls.name)
            continue
        try:
            registry.add(cls(ctx))
        except Exception:
            log.exception("ne mogu registrovati modul '%s', preskačem", cls.name)
    return registry
