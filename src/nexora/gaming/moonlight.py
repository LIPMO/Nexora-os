"""Moonlight (Sunshine / GameStream) host management and diagnostics."""
from __future__ import annotations

import ipaddress
import re
import secrets

from ..context import Context
from ..network import nm

APP_ID = "com.moonlight_stream.Moonlight"
PORTS = {47984: "HTTPS (appairage)", 47989: "HTTP (découverte)", 48010: "RTSP (flux)"}
RESOLUTIONS = {"720": "1280x720", "1080": "1920x1080", "1440": "2560x1440", "2160": "3840x2160"}
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?$")


class MoonlightError(ValueError):
    pass


def check_address(address: str) -> str:
    address = address.strip()
    try:
        ipaddress.ip_address(address)
        return address
    except ValueError:
        pass
    if not HOST_RE.match(address):
        raise MoonlightError("adresse d'hôte invalide")
    return address


def base_cmd() -> list[str]:
    return ["flatpak", "run", APP_ID]


def new_pin() -> str:
    return f"{secrets.randbelow(10000):04d}"


def pair_argv(address: str, pin: str) -> list[str]:
    if not re.match(r"^\d{4}$", pin):
        raise MoonlightError("PIN invalide")
    return [*base_cmd(), "pair", check_address(address), "--pin", pin]


def list_argv(address: str) -> list[str]:
    return [*base_cmd(), "list", check_address(address), "--csv"]


def parse_app_list(output: str) -> list[str]:
    apps = []
    for i, line in enumerate(output.splitlines()):
        line = line.strip()
        if not line or (i == 0 and line.lower().startswith("name")):
            continue
        name = line.split(",")[0].strip().strip('"')
        if name:
            apps.append(name)
    return apps


def stream_spec(address: str, app: str, opts: dict) -> dict:
    if not app or len(app) > 100 or any(c in app for c in "\n\r\0"):
        raise MoonlightError("application invalide")
    res = RESOLUTIONS.get(str(opts.get("resolution", "1080")))
    if not res:
        raise MoonlightError("résolution invalide")
    fps = int(opts.get("fps", 60))
    if fps not in (30, 60, 90, 120):
        raise MoonlightError("fréquence d'images invalide")
    bitrate = int(opts.get("bitrate_kbps", 15000))
    if not 500 <= bitrate <= 150000:
        raise MoonlightError("débit invalide")
    audio = opts.get("audio", "stereo")
    if audio not in ("stereo", "5.1-surround", "7.1-surround"):
        raise MoonlightError("configuration audio invalide")
    argv = [*base_cmd(), "stream", check_address(address), app, "--resolution", res, "--fps", str(fps),
            "--bitrate", str(bitrate), "--audio-config", audio, "--display-mode", "fullscreen"]
    return {"kind": "moonlight", "item_id": f"moonlight:{address}", "title": f"Moonlight — {app}", "argv": argv}


def discover(ctx: Context) -> list[dict]:
    """Find Sunshine/GameStream hosts advertised through mDNS (_nvstream._tcp)."""
    if not ctx.runner.which("avahi-browse"):
        return []
    res = ctx.runner.run(["avahi-browse", "-rtp", "_nvstream._tcp"], timeout=8)
    hosts = {}
    for line in res.stdout.splitlines():
        f = line.split(";")
        if len(f) >= 9 and f[0] == "=" and f[2] == "IPv4":
            hosts[f[7]] = {"name": f[3], "address": f[7], "port": int(f[8]) if f[8].isdigit() else 47989}
    return list(hosts.values())


def diagnose(ctx: Context, address: str) -> dict:
    address = check_address(address)
    p = nm.ping(ctx, address, 4)
    ports = [{**nm.tcp_check(address, port, 2.5), "desc": desc} for port, desc in PORTS.items()]
    advice = []
    if not p["ok"]:
        advice.append("L'hôte ne répond pas au ping : vérifiez qu'il est allumé et sur le même réseau (le pare-feu Windows peut bloquer le ping).")
    if not any(x["ok"] for x in ports):
        advice.append("Aucun port Sunshine ouvert : lancez Sunshine sur l'hôte et autorisez-le dans son pare-feu.")
    if p["ok"] and p["avg_ms"] and p["avg_ms"] > 10:
        advice.append("Latence locale élevée : privilégiez l'Ethernet pour l'hôte et NEXORA.")
    return {"address": address, "ping": p, "ports": ports, "ok": p["ok"] and all(x["ok"] for x in ports), "advice": advice}
