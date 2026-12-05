"""Konfiguracija iz ~/.config/bt-remote/config.toml (fajl nije obavezan)."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")


def default_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "bt-remote" / "config.toml"


class ConfigError(Exception):
    pass


@dataclass
class Config:
    allowed_devices: list[str] = field(default_factory=list)
    # Svaki upareni uređaj smije upravljati (samo kad se ovo izričito uključi). Prazna
    # lista allowed_devices sama po sebi NE otvara pristup svima.
    allow_all_paired: bool = False
    disabled_modules: list[str] = field(default_factory=list)
    log_level: str = "INFO"
    bluetooth_channel: int = 22
    bluetooth_spp_compat: bool = False
    dev_tcp_enabled: bool = False
    dev_tcp_port: int = 8765
    wifi_enabled: bool = True
    wifi_port: int = 8766
    action_timeout_s: float = 30.0
    raw: dict[str, Any] = field(default_factory=dict)
    path: Path | None = None

    def section(self, name: str) -> dict[str, Any]:
        """Sekcija za modul ili servis, npr. config.section("chrome")."""
        value = self.raw.get(name, {})
        return value if isinstance(value, dict) else {}

    def is_device_allowed(self, address: str) -> bool:
        return self.allow_all_paired or address.upper() in self.allowed_devices

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        explicit = path is not None
        path = path or default_config_path()
        if not path.exists():
            if explicit:
                raise ConfigError(f"config fajl ne postoji: {path}")
            return cls()
        try:
            with open(path, "rb") as f:
                raw = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"greška u {path}: {e}") from None
        return cls.from_dict(raw, path)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], path: Path | None = None) -> "Config":
        cfg = cls(raw=raw, path=path)

        devices = raw.get("allowed_devices", [])
        if not isinstance(devices, list) or not all(isinstance(d, str) for d in devices):
            raise ConfigError("allowed_devices mora biti lista adresa, npr. [\"AA:BB:CC:DD:EE:FF\"]")
        cfg.allowed_devices = [d.strip().upper() for d in devices]
        for d in cfg.allowed_devices:
            if not _MAC_RE.match(d):
                raise ConfigError(f"neispravna Bluetooth adresa u allowed_devices: {d!r}")

        allow_all = raw.get("allow_all_paired", cfg.allow_all_paired)
        if not isinstance(allow_all, bool):
            raise ConfigError("allow_all_paired mora biti true ili false")
        cfg.allow_all_paired = allow_all

        disabled = raw.get("disabled_modules", [])
        if not isinstance(disabled, list) or not all(isinstance(m, str) for m in disabled):
            raise ConfigError("disabled_modules mora biti lista imena modula")
        cfg.disabled_modules = disabled

        cfg.log_level = str(raw.get("log_level", cfg.log_level)).upper()

        bt = raw.get("bluetooth", {})
        channel = bt.get("channel", cfg.bluetooth_channel)
        if not isinstance(channel, int) or not 1 <= channel <= 29:
            raise ConfigError("bluetooth.channel mora biti broj 1-29")
        cfg.bluetooth_channel = channel
        spp = bt.get("spp_compat", cfg.bluetooth_spp_compat)
        if not isinstance(spp, bool):
            raise ConfigError("bluetooth.spp_compat mora biti true ili false")
        cfg.bluetooth_spp_compat = spp

        dev = raw.get("dev_tcp", {})
        port = dev.get("port", cfg.dev_tcp_port)
        if not isinstance(port, int) or not 0 <= port <= 65535:
            raise ConfigError("dev_tcp.port mora biti broj 0-65535")
        cfg.dev_tcp_port = port
        enabled = dev.get("enabled", cfg.dev_tcp_enabled)
        if not isinstance(enabled, bool):
            raise ConfigError("dev_tcp.enabled mora biti true ili false")
        cfg.dev_tcp_enabled = enabled

        wifi = raw.get("wifi", {})
        wport = wifi.get("port", cfg.wifi_port)
        if not isinstance(wport, int) or not 1 <= wport <= 65535:
            raise ConfigError("wifi.port mora biti broj 1-65535")
        cfg.wifi_port = wport
        wenabled = wifi.get("enabled", cfg.wifi_enabled)
        if not isinstance(wenabled, bool):
            raise ConfigError("wifi.enabled mora biti true ili false")
        cfg.wifi_enabled = wenabled

        timeout = raw.get("action_timeout_s", cfg.action_timeout_s)
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ConfigError("action_timeout_s mora biti pozitivan broj")
        cfg.action_timeout_s = float(timeout)
        return cfg
