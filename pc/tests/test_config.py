import pytest

from bt_remote.config import Config, ConfigError
from bt_remote.transport.bluetooth import address_from_device_path


def test_defaults_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg = Config.load()
    assert cfg.path is None and cfg.allowed_devices == [] and cfg.bluetooth_channel == 22


def test_explicit_missing_file_is_error(tmp_path):
    with pytest.raises(ConfigError):
        Config.load(tmp_path / "nema.toml")


def test_load_file(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text(
        'allowed_devices = ["aa:bb:cc:dd:ee:ff"]\n'
        'disabled_modules = ["power"]\n'
        "[bluetooth]\nchannel = 5\n"
        "[chrome]\ndebug_port = 9333\n"
    )
    cfg = Config.load(p)
    assert cfg.allowed_devices == ["AA:BB:CC:DD:EE:FF"]
    assert cfg.disabled_modules == ["power"]
    assert cfg.bluetooth_channel == 5
    assert cfg.section("chrome") == {"debug_port": 9333}
    assert cfg.section("nema") == {}
    assert cfg.is_device_allowed("aa:bb:cc:dd:ee:ff")
    assert not cfg.is_device_allowed("11:22:33:44:55:66")


def test_empty_allowlist_allows_nobody_unless_explicit():
    assert not Config().is_device_allowed("11:22:33:44:55:66")
    assert Config.from_dict({"allow_all_paired": True}).is_device_allowed("11:22:33:44:55:66")
    with pytest.raises(ConfigError):
        Config.from_dict({"allow_all_paired": "da"})


@pytest.mark.parametrize(
    "raw",
    [
        {"allowed_devices": "AA:BB"},
        {"allowed_devices": ["nije-adresa"]},
        {"disabled_modules": "power"},
        {"bluetooth": {"channel": 0}},
        {"dev_tcp": {"port": "x"}},
        {"action_timeout_s": -1},
    ],
)
def test_invalid_values(raw):
    with pytest.raises(ConfigError):
        Config.from_dict(raw)


def test_invalid_toml(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text("ovo = = nije toml")
    with pytest.raises(ConfigError):
        Config.load(p)


def test_address_from_device_path():
    assert address_from_device_path("/org/bluez/hci0/dev_aa_BB_0c_04_19_E4") == "AA:BB:0C:04:19:E4"
    assert address_from_device_path("/nesto/drugo") == "/nesto/drugo"
