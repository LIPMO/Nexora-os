import pytest

from nexora.runner import Result
from nexora.system import bluetooth

SHOW = "Controller 00:1A:7D:DA:71:13 (public)\n\tName: nexora\n\tPowered: yes\n\tDiscovering: no\n"
DEVICES = "Device 98:7A:14:00:00:01 Xbox Wireless Controller\nDevice 11:22:33:44:55:66 Casque\n"
INFO_PAD = ("Device 98:7A:14:00:00:01 (public)\n\tName: Xbox Wireless Controller\n\tAlias: Xbox Wireless Controller\n"
            "\tIcon: input-gaming\n\tPaired: yes\n\tTrusted: yes\n\tConnected: yes\n\tBattery Percentage: 0x50 (80)\n")
INFO_HEADSET = "Device 11:22:33:44:55:66\n\tName: Casque\n\tIcon: audio-headset\n\tPaired: no\n\tConnected: no\n"


@pytest.fixture
def bt(runner):
    runner.on(["bluetoothctl", "show"], SHOW)
    runner.on(["bluetoothctl", "devices"], DEVICES)
    runner.on(["bluetoothctl", "info", "98:7A:14:00:00:01"], INFO_PAD)
    runner.on(["bluetoothctl", "info", "11:22:33:44:55:66"], INFO_HEADSET)
    return runner


def test_status_lists_controller_first(ctx, bt):
    st = bluetooth.status(ctx)
    assert st["available"] and st["powered"]
    pad = st["devices"][0]
    assert pad["kind"] == "controller" and pad["connected"] and pad["battery"] == 80
    assert st["devices"][1]["kind"] == "audio" and not st["devices"][1]["paired"]


def test_no_adapter(ctx, runner):
    runner.on(["bluetoothctl", "show"], Result(1, "", "No default controller available"))
    st = bluetooth.status(ctx)
    assert not st["available"] and st["reason"]


def test_pair_uses_no_pin_agent_then_trusts_and_connects(ctx, bt):
    bt.on(["bluetoothctl", "--agent", "NoInputNoOutput", "--timeout", "25", "pair"], "Pairing successful\n")
    bt.on(["bluetoothctl", "--timeout", "15", "connect"], "Connection successful\n")
    r = bluetooth.pair(ctx, "98:7a:14:00:00:01")
    assert r["connected"] and r["mac"] == "98:7A:14:00:00:01"
    assert bt.called("bluetoothctl", "trust", "98:7A:14:00:00:01")


def test_pair_failure_explains_pairing_mode(ctx, bt):
    bt.on(["bluetoothctl", "--agent", "NoInputNoOutput", "--timeout", "25", "pair"], Result(1, "Failed to pair: org.bluez.Error.AuthenticationFailed", ""))
    with pytest.raises(bluetooth.BluetoothError, match="mode appairage"):
        bluetooth.pair(ctx, "98:7A:14:00:00:01")


@pytest.mark.parametrize("bad", ["98:7A:14:00:00", "../../etc", "98:7A:14:00:00:01; reboot", 42])
def test_invalid_mac_refused(ctx, bt, bad):
    with pytest.raises(bluetooth.BluetoothError):
        bluetooth.remove(ctx, bad)
    assert not bt.called("bluetoothctl", "remove")
