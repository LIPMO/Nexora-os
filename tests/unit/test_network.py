import pytest

from nexora.network import nm
from nexora.runner import Result


def test_split_terse_handles_escapes():
    assert nm.split_terse(r"a\:b:c::d") == ["a:b", "c", "", "d"]


def test_status_and_devices(ctx):
    st = nm.status(ctx)
    eth = next(d for d in st["devices"] if d["device"] == "enp3s0")
    assert eth["gateway"] == "192.168.1.1" and eth["mac"] == "AA:BB:CC:DD:EE:FF"
    assert st["connectivity"] == "full" and st["wifi_enabled"]
    assert all(d["type"] != "loopback" for d in st["devices"])


def test_wifi_scan_dedupes_and_sorts(ctx):
    nets = nm.wifi_scan(ctx)
    assert nets[0]["ssid"] == "Maison:5G" and nets[0]["in_use"] and nets[0]["signal"] == 82
    assert [n["ssid"] for n in nets].count("Maison:5G") == 1
    assert next(n for n in nets if n["ssid"] == "Libre")["secure"] is False


def test_wifi_password_never_on_command_line(ctx, runner, root):
    secret = "tr0p-S3cret!"
    nm.wifi_connect(ctx, "Maison", secret)
    assert not any(secret in " ".join(c) for c in runner.calls)
    files = list((root / "etc/NetworkManager/system-connections").glob("*.nmconnection"))
    assert len(files) == 1 and oct(files[0].stat().st_mode & 0o777) == "0o600"
    content = files[0].read_text()
    assert f"psk={secret}" in content and "ssid=77;97;105;115;111;110;" in content


def test_wifi_failure_cleans_up(ctx, runner, root):
    runner.on(["nmcli", "--wait"], Result(4, "", "Error: Secrets were required, but not provided"))
    with pytest.raises(nm.NetworkError) as e:
        nm.wifi_connect(ctx, "Maison", "wrongpass1")
    assert "mot de passe incorrect" in str(e.value)
    assert not list((root / "etc/NetworkManager/system-connections").glob("*.nmconnection"))


@pytest.mark.parametrize("ssid,pw", [("", None), ("x" * 33, None), ("ok", "short"), ("ok", "a\nb" * 4)])
def test_wifi_input_validation(ctx, ssid, pw):
    with pytest.raises(nm.NetworkError):
        nm.wifi_connect(ctx, ssid, pw)


def test_ping_parsing_and_validation(ctx):
    r = nm.ping(ctx, "192.168.1.1")
    assert r["ok"] and r["avg_ms"] == 2.5 and r["loss"] == 0
    with pytest.raises(nm.NetworkError):
        nm.ping(ctx, "-f; rm -rf /")


def test_dns_validation(ctx):
    with pytest.raises(nm.NetworkError):
        nm.set_dns(ctx, "11111111-2222-3333-4444-555555555555", ["not-an-ip"])
