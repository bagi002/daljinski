"""Ulaz: python -m bt_remote [--dev-tcp] [--no-bluetooth] [--config PUTANJA]"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from . import __version__
from .app import App, run
from .config import Config, ConfigError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bt-remote", description="Daljinski upravljač preko Bluetooth-a")
    parser.add_argument("--config", type=Path, help="putanja do config.toml (podrazumijevano ~/.config/bt-remote/config.toml)")
    parser.add_argument("--dev-tcp", action="store_true", help="uključi TCP na 127.0.0.1 (za razvoj i tools/cli.py)")
    parser.add_argument("--tcp-port", type=int, help="port za --dev-tcp (podrazumijevano iz config-a, 8765)")
    parser.add_argument("--no-bluetooth", action="store_true", help="ne pokreći Bluetooth (samo uz --dev-tcp)")
    parser.add_argument("--no-wifi", action="store_true", help="ne pokreći Wi-Fi (TLS) vezu")
    parser.add_argument("--log-level", help="DEBUG, INFO, WARNING, ERROR")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    try:
        config = Config.load(args.config)
    except ConfigError as e:
        print(f"bt-remote: {e}", file=sys.stderr)
        return 2

    logging.basicConfig(
        level=(args.log_level or config.log_level).upper(),
        format="%(levelname)-7s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    log = logging.getLogger("bt_remote")
    log.info("bt-remote %s, config: %s", __version__, config.path or "(nema fajla, podrazumijevane vrijednosti)")

    if args.no_bluetooth and not (args.dev_tcp or config.dev_tcp_enabled):
        parser.error("--no-bluetooth ima smisla samo uz --dev-tcp")

    app = App(config)
    if not args.no_bluetooth:
        from .transport.bluetooth import BluetoothTransport

        app.transports.append(BluetoothTransport(app.hub, config))
    if config.wifi_enabled and not args.no_wifi:
        from .transport.wifi import WifiTransport

        wifi = WifiTransport(app.hub, config.wifi_port, config)
        app.transports.append(wifi)
        app.ctx.services["wifi"] = wifi
    if args.dev_tcp or config.dev_tcp_enabled:
        from .transport.tcp import TcpTransport

        app.transports.append(TcpTransport(app.hub, args.tcp_port if args.tcp_port is not None else config.dev_tcp_port))

    try:
        asyncio.run(run(app))
    except Exception:
        log.exception("servis je pao")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
