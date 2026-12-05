import itertools
import sys
import textwrap

import pytest

from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.errors import BadArgs, UnknownAction
from bt_remote.module import Module, ModuleRegistry, action, build_registry


class Demo(Module):
    name = "demo"

    @action("add")
    async def add(self, a: int, b: int = 1) -> dict:
        return {"sum": a + b}

    @action("mix")
    def mix(self, f: float, flag: bool = False, text: str = "x", maybe: int | None = None, items: list = []) -> dict:  # noqa: B006
        return {"f": f, "flag": flag, "text": text, "maybe": maybe, "items": items}

    @action()
    async def nothing(self):
        return None

    async def not_an_action(self):
        pass


@pytest.fixture
def registry():
    r = ModuleRegistry()
    r.add(Demo(Context(Config())))
    return r


async def test_call_with_defaults(registry):
    assert await registry.get_action("demo.add").call({"a": 2}) == {"sum": 3}
    assert await registry.get_action("demo.add").call({"a": 2, "b": 5}) == {"sum": 7}


async def test_sync_action_and_conversions(registry):
    out = await registry.get_action("demo.mix").call({"f": 3, "flag": True, "maybe": None, "items": [1]})
    assert out == {"f": 3.0, "flag": True, "text": "x", "maybe": None, "items": [1]}
    assert isinstance(out["f"], float)


async def test_action_name_defaults_to_method_name(registry):
    assert await registry.get_action("demo.nothing").call({}) == {}


@pytest.mark.parametrize(
    "args, fragment",
    [
        ({}, "nedostaje argument 'a'"),
        ({"a": "2"}, "'a' mora biti broj"),
        ({"a": True}, "'a' mora biti broj"),
        ({"a": 1.5}, "'a' mora biti broj"),
        ({"a": 1, "c": 2}, "nepoznat argument: c"),
        ({"a": None}, "ne smije biti null"),
    ],
)
async def test_bad_args(registry, args, fragment):
    with pytest.raises(BadArgs) as e:
        await registry.get_action("demo.add").call(args)
    assert fragment in e.value.message


async def test_bool_is_strict(registry):
    with pytest.raises(BadArgs):
        await registry.get_action("demo.mix").call({"f": 1, "flag": 1})


def test_unknown_module_and_action(registry):
    with pytest.raises(UnknownAction, match="nepoznat modul 'nema'"):
        registry.get_action("nema.nista")
    with pytest.raises(UnknownAction, match="nema akciju 'nista'"):
        registry.get_action("demo.nista")


def test_describe_lists_only_actions(registry):
    assert registry.describe() == {"demo": ["add", "mix", "nothing"]}


def test_duplicate_module_rejected(registry):
    with pytest.raises(ValueError):
        registry.add(Demo(Context(Config())))


async def test_failing_start_removes_module():
    class Broken(Module):
        name = "broken"

        async def start(self):
            raise RuntimeError("bum")

        @action()
        async def x(self):
            return {}

    r = ModuleRegistry()
    r.add(Broken(Context(Config())))
    r.add(Demo(Context(Config())))
    await r.start_all()
    assert list(r.describe()) == ["demo"]


_pkg_counter = itertools.count()


@pytest.fixture
def module_package(tmp_path, monkeypatch):
    """Pravi privremeni paket sa modulima, kao bt_remote/modules."""
    name = f"tmp_mods_{next(_pkg_counter)}"
    pkg = tmp_path / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))

    def write(filename: str, code: str) -> None:
        (pkg / filename).write_text(textwrap.dedent(code))

    yield name, write
    for mod in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
        del sys.modules[mod]


NEW_MODULE = """
    from bt_remote.module import Module, action

    class NoviModul(Module):
        name = "novi"

        @action("radi")
        async def radi(self) -> dict:
            return {"radi": True}
"""


def test_discovery_finds_new_module_file(module_package):
    pkg, write = module_package
    write("novi.py", NEW_MODULE)
    write("_privatni.py", "raise RuntimeError('ne smije se učitati')")
    write("pokvaren.py", "import ne_postoji_ovaj_paket")
    reg = build_registry(Context(Config()), package=pkg)
    assert reg.describe() == {"novi": ["radi"]}


def test_discovery_respects_disabled(module_package):
    pkg, write = module_package
    write("novi.py", NEW_MODULE)
    reg = build_registry(Context(Config()), disabled=["novi"], package=pkg)
    assert reg.describe() == {}


def test_real_modules_include_system():
    reg = build_registry(Context(Config()), disabled=["system"])
    assert reg.describe()["system"] == ["hello", "ping", "wifi"]
