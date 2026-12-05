"""Otvara kratak prozor za uparivanje telefona, bez klikanja na računaru.

Računar postaje vidljiv i uparljiv na --timeout sekundi (podrazumijevano 180).
Privremeni BlueZ agent automatski prihvata uparivanje. Prvi uređaj koji se upari
označava se kao "trusted", njegova adresa se ispiše, i prozor se odmah zatvara.

Upotreba:  bt-remote-pair [--timeout 180] [--add-to-config]

Napomena: dok je prozor otvoren, upariti se može bilo koji uređaj u dometu,
zato je prozor kratak i zatvara se poslije prvog uparivanja.
"""

import argparse
import asyncio
import re
import sys
from pathlib import Path

from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.errors import DBusError
from dbus_fast.service import ServiceInterface, method

AGENT_PATH = "/org/btremote/pairagent"
BLUEZ = "org.bluez"


def log(msg: str) -> None:
    print(msg, flush=True)


class Agent(ServiceInterface):
    """org.bluez.Agent1 koji sve prihvata (koristi se samo dok je prozor otvoren)."""

    def __init__(self):
        super().__init__("org.bluez.Agent1")

    @method()
    def Release(self):  # noqa: N802
        pass

    @method()
    def RequestPinCode(self, device: "o") -> "s":  # noqa: F821, N802
        log(f"  PIN zatražen od {device}, šaljem 0000")
        return "0000"

    @method()
    def DisplayPinCode(self, device: "o", pincode: "s"):  # noqa: F821, N802
        log(f"  PIN za uparivanje: {pincode}")

    @method()
    def RequestPasskey(self, device: "o") -> "u":  # noqa: F821, N802
        return 0

    @method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):  # noqa: F821, N802
        log(f"  kod za uparivanje: {passkey:06d}")

    @method()
    def RequestConfirmation(self, device: "o", passkey: "u"):  # noqa: F821, N802
        log(f"  potvrđujem uparivanje, kod {passkey:06d}")

    @method()
    def RequestAuthorization(self, device: "o"):  # noqa: F821, N802
        log("  odobravam uparivanje")

    @method()
    def AuthorizeService(self, device: "o", uuid: "s"):  # noqa: F821, N802
        pass

    @method()
    def Cancel(self):  # noqa: N802
        log("  uparivanje otkazano")


async def call(bus, path, iface, member, sig, body, dest=BLUEZ):
    reply = await bus.call(Message(destination=dest, path=path, interface=iface, member=member, signature=sig, body=body))
    if reply.message_type == MessageType.ERROR:
        raise DBusError(reply.error_name, reply.body[0] if reply.body else "")
    return reply.body


async def set_prop(bus, path, iface, name, variant):
    await call(bus, path, "org.freedesktop.DBus.Properties", "Set", "ssv", [iface, name, variant])


async def get_props(bus, path, iface):
    (props,) = await call(bus, path, "org.freedesktop.DBus.Properties", "GetAll", "s", [iface])
    return {k: v.value for k, v in props.items()}


async def find_adapter(bus) -> str:
    (objects,) = await call(bus, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", "", [])
    for path, ifaces in sorted(objects.items()):
        if "org.bluez.Adapter1" in ifaces:
            return path
    raise SystemExit("Bluetooth adapter nije pronađen")


def add_to_config(address: str) -> Path:
    import os

    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    path = base / "bt-remote" / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text() if path.exists() else ""
    line = f'allowed_devices = ["{address}"]'
    if re.search(r"(?m)^allowed_devices\s*=.*$", text):
        text = re.sub(r"(?m)^allowed_devices\s*=.*$", line, text, count=1)
    else:
        text = line + "\n" + text
    path.write_text(text)
    return path


async def main_async(timeout: int, update_config: bool) -> int:
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    adapter = await find_adapter(bus)
    alias = (await get_props(bus, adapter, "org.bluez.Adapter1")).get("Alias", "?")

    bus.export(AGENT_PATH, Agent())
    await call(bus, "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", "os", [AGENT_PATH, "DisplayYesNo"])
    await call(bus, "/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent", "o", [AGENT_PATH])

    paired = asyncio.get_running_loop().create_future()

    def on_message(msg: Message) -> bool:
        if (
            msg.message_type == MessageType.SIGNAL
            and msg.member == "PropertiesChanged"
            and msg.body
            and msg.body[0] == "org.bluez.Device1"
        ):
            changed = msg.body[1]
            if "Paired" in changed and changed["Paired"].value and not paired.done():
                paired.set_result(msg.path)
        return False

    bus.add_message_handler(on_message)
    await call(bus, "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s",
               ["type='signal',sender='org.bluez',interface='org.freedesktop.DBus.Properties',member='PropertiesChanged'"],
               dest="org.freedesktop.DBus")

    await set_prop(bus, adapter, "org.bluez.Adapter1", "PairableTimeout", Variant("u", 0))
    await set_prop(bus, adapter, "org.bluez.Adapter1", "DiscoverableTimeout", Variant("u", 0))
    await set_prop(bus, adapter, "org.bluez.Adapter1", "Pairable", Variant("b", True))
    await set_prop(bus, adapter, "org.bluez.Adapter1", "Discoverable", Variant("b", True))
    log(f"Računar '{alias}' je vidljiv i čeka uparivanje ({timeout} s)...")

    result = 1
    try:
        device = await asyncio.wait_for(paired, timeout)
        props = await get_props(bus, device, "org.bluez.Device1")
        await set_prop(bus, device, "org.bluez.Device1", "Trusted", Variant("b", True))
        address, name = props.get("Address", "?"), props.get("Name") or props.get("Alias", "?")
        log(f"UPARENO: {name} ({address})")
        if update_config:
            log(f"Dodano u {add_to_config(address)} kao jedini dozvoljeni uređaj")
        result = 0
    except TimeoutError:
        log("Isteklo vrijeme, nijedan uređaj se nije upario.")
    finally:
        await set_prop(bus, adapter, "org.bluez.Adapter1", "Discoverable", Variant("b", False))
        await set_prop(bus, adapter, "org.bluez.Adapter1", "Pairable", Variant("b", False))
        try:
            await call(bus, "/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", "o", [AGENT_PATH])
        except DBusError:
            pass
        log("Prozor za uparivanje zatvoren.")
        bus.disconnect()
    return result


def main() -> int:
    p = argparse.ArgumentParser(description="Uparivanje telefona sa računarom")
    p.add_argument("--timeout", type=int, default=180)
    p.add_argument("--add-to-config", action="store_true", help="upiši telefon u allowed_devices")
    ns = p.parse_args()
    try:
        return asyncio.run(main_async(ns.timeout, ns.add_to_config))
    except KeyboardInterrupt:
        return 1


if __name__ == "__main__":
    sys.exit(main())
