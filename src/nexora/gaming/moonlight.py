"""Moonlight (Sunshine / GameStream) host management and diagnostics."""
from __future__ import annotations

import csv
import ipaddress
import re
import secrets

from .. import config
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
    # Plain output (one name per line): "--csv" also resolves every cover image, which can stall for
    # a long time, and breaks on names containing commas.
    return [*base_cmd(), "list", check_address(address)]


CSV_HEADER = "name, id"
NOISE = ("establishing connection", "loading app list")


def parse_app_list(output: str) -> list[str]:
    """App names from ``moonlight list`` (plain, or CSV from older NEXORA versions)."""
    lines = [l.rstrip("\r") for l in output.splitlines()]
    if lines and lines[0].strip().lower().startswith(CSV_HEADER):
        return [row[0].strip() for row in csv.reader(lines[1:], skipinitialspace=True) if row and row[0].strip()]
    apps = []
    for line in lines:
        name = line.strip()
        if name and not name.lower().startswith(NOISE) and name not in apps:
            apps.append(name)
    return apps


def explain_list_error(res: dict) -> tuple[str, bool | None]:
    """French message for a failed ``moonlight list``, and the pairing state it reveals (None: unknown)."""
    out = f"{res.get('stderr', '')}\n{res.get('stdout', '')}"
    low = out.lower()
    if "has not been paired" in low:
        return ("ce PC n'est pas encore appairé avec NEXORA : choisissez « Appairer », saisissez le code "
                "dans Sunshine (onglet PIN) puis réessayez", False)
    if "failed to connect" in low:
        return ("PC introuvable : vérifiez qu'il est allumé, que Sunshine (ou Moonshine) est lancé et "
                "autorisé dans le pare-feu, puis lancez le Diagnostic", None)
    if res.get("returncode") == 124:
        return ("le PC ne répond pas à temps : vérifiez Sunshine sur le PC et lancez le Diagnostic", None)
    if "not installed" in low or "no such ref" in low or "app/com.moonlight_stream" in low:
        return ("Moonlight n'est pas installé : installez-le depuis le Store", None)
    last = [l.strip() for l in out.splitlines() if l.strip()][-1:]
    return ("liste des applications impossible" + (f" : {last[0][:200]}" if last else ""), None)


def recommended_bitrate(resolution: str, fps: int, hdr: bool = False, yuv444: bool = False) -> int:
    """Automatic bitrate (kb/s), close to Moonlight's own defaults: 1080p60 → 20 Mb/s, 4K60 → 80 Mb/s."""
    base = {"720": 5000, "1080": 10000, "1440": 20000, "2160": 40000}[str(resolution)]
    kbps = base * max(fps, 30) / 30
    if yuv444:
        kbps *= 1.5   # full colour resolution: about 50 % more data for the same sharpness
    if hdr:
        kbps *= 1.2   # 10-bit
    return int(min(config.ML_MAX_BITRATE, round(kbps / 1000) * 1000))


def _flag(name: str, on: bool) -> str:
    return f"--{name}" if on else f"--no-{name}"


def stream_spec(address: str, app: str, opts: dict) -> dict:
    if not app or len(app) > 100 or any(c in app for c in "\n\r\0"):
        raise MoonlightError("application invalide")
    ml = {**config.DEFAULTS["moonlight"], **{k: v for k, v in opts.items() if k != "hosts"}}
    try:
        config.validate_moonlight(ml)
    except config.SettingsError as e:
        raise MoonlightError(str(e)) from e
    res = str(ml["resolution"])
    bitrate = ml["bitrate_kbps"] or recommended_bitrate(res, ml["fps"], ml["hdr"], ml["yuv444"])
    argv = [*base_cmd(), "stream", check_address(address), app,
            "--resolution", RESOLUTIONS[res], "--fps", str(ml["fps"]), "--bitrate", str(bitrate),
            "--audio-config", ml["audio"], "--video-codec", ml["codec"], "--video-decoder", ml["decoder"],
            "--display-mode", "fullscreen", "--capture-system-keys", "fullscreen", "--keep-awake"]
    argv += [_flag(k.replace("_", "-"), ml[k]) for k in config.ML_TOGGLES]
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
