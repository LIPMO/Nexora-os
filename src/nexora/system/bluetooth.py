"""Bluetooth devices (Xbox controllers, headsets) through ``bluetoothctl``.

Runs in the privileged helper. Only typed operations on validated MAC
addresses are possible; pairing uses the "NoInputNoOutput" agent, which is what
game controllers expect (no PIN).
"""
from __future__ import annotations

import re

from ..context import Context

MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")
DEVICE_RE = re.compile(r"^Device ([0-9A-F:]{17}) (.*)$")


class BluetoothError(RuntimeError):
    pass


def _ctl(ctx: Context, *args: str, timeout: float = 15, agent: bool = False):
    argv = ["bluetoothctl", *(["--agent", "NoInputNoOutput"] if agent else []), *args]
    return ctx.runner.run(argv, timeout=timeout)


def _mac(mac: object) -> str:
    if not isinstance(mac, str) or not MAC_RE.match(mac.upper()):
        raise BluetoothError("adresse Bluetooth invalide")
    return mac.upper()


def parse_info(text: str) -> dict:
    info: dict = {}
    for line in text.splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        if k in ("Name", "Alias", "Icon"):
            info[k.lower()] = v
        elif k in ("Paired", "Bonded", "Trusted", "Connected", "Blocked"):
            info[k.lower()] = v == "yes"
        elif k == "Battery Percentage":
            m = re.search(r"\((\d+)\)", v)
            info["battery"] = int(m.group(1)) if m else None
    return info


def _kind(info: dict, name: str) -> str:
    icon = info.get("icon", "")
    low = name.lower()
    if icon == "input-gaming" or any(w in low for w in ("controller", "gamepad", "xbox", "dualshock", "dualsense", "8bitdo")):
        return "controller"
    if icon.startswith("audio") or any(w in low for w in ("headset", "buds", "casque", "speaker")):
        return "audio"
    if icon in ("input-keyboard", "input-mouse", "input-tablet"):
        return "input"
    return "other"


def status(ctx: Context) -> dict:
    show = _ctl(ctx, "show", timeout=10)
    if not show.ok or "Controller" not in show.stdout:
        return {"available": False, "powered": False, "discovering": False, "devices": [],
                "reason": "aucun adaptateur Bluetooth détecté"}
    powered = "Powered: yes" in show.stdout
    discovering = "Discovering: yes" in show.stdout
    devices = []
    res = _ctl(ctx, "devices", timeout=10)
    for line in res.stdout.splitlines():
        m = DEVICE_RE.match(line.strip())
        if not m:
            continue
        mac, name = m.groups()
        info = parse_info(_ctl(ctx, "info", mac, timeout=10).stdout)
        name = info.get("alias") or info.get("name") or name
        devices.append({"mac": mac, "name": name, "kind": _kind(info, name), "paired": info.get("paired", False),
                        "trusted": info.get("trusted", False), "connected": info.get("connected", False),
                        "battery": info.get("battery")})
    devices.sort(key=lambda d: (not d["connected"], not d["paired"], d["kind"] != "controller", d["name"].lower()))
    return {"available": True, "powered": powered, "discovering": discovering, "devices": devices, "reason": None}


def set_power(ctx: Context, on: bool) -> dict:
    if ctx.runner.which("rfkill"):
        ctx.runner.run(["rfkill", "unblock" if on else "block", "bluetooth"], timeout=10)
    res = _ctl(ctx, "power", "on" if on else "off")
    if not res.ok:
        raise BluetoothError("impossible de changer l'état du Bluetooth : " + (res.stderr or res.stdout).strip()[-200:])
    return {"powered": on}


def scan(ctx: Context, seconds: int = 12) -> dict:
    seconds = max(4, min(30, int(seconds)))
    set_power(ctx, True)
    _ctl(ctx, "--timeout", str(seconds), "scan", "on", timeout=seconds + 10)
    return status(ctx)


def pair(ctx: Context, mac: object) -> dict:
    """Pair, trust (automatic reconnection) and connect a device."""
    mac = _mac(mac)
    set_power(ctx, True)
    res = _ctl(ctx, "--timeout", "25", "pair", mac, timeout=40, agent=True)
    out = res.stdout + res.stderr
    if not res.ok and "AlreadyExists" not in out and "Pairing successful" not in out:
        raise BluetoothError("appairage impossible : mettez l'appareil en mode appairage "
                             "(manette Xbox : maintenez le bouton d'appairage jusqu'à ce que le logo clignote vite)")
    _ctl(ctx, "trust", mac)
    con = _ctl(ctx, "--timeout", "15", "connect", mac, timeout=25)
    return {"mac": mac, "paired": True, "connected": con.ok or "Connection successful" in con.stdout}


def connect(ctx: Context, mac: object) -> dict:
    mac = _mac(mac)
    res = _ctl(ctx, "--timeout", "15", "connect", mac, timeout=25)
    if not res.ok and "Connection successful" not in res.stdout:
        raise BluetoothError("connexion impossible : l'appareil est-il allumé et à portée ?")
    return {"mac": mac, "connected": True}


def disconnect(ctx: Context, mac: object) -> dict:
    mac = _mac(mac)
    _ctl(ctx, "disconnect", mac)
    return {"mac": mac, "connected": False}


def remove(ctx: Context, mac: object) -> dict:
    mac = _mac(mac)
    res = _ctl(ctx, "remove", mac)
    if not res.ok and "not available" not in (res.stdout + res.stderr):
        raise BluetoothError("suppression impossible")
    return {"mac": mac, "removed": True}
