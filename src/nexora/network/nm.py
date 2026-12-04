"""NetworkManager wrapper.

Wi-Fi passwords are never returned by any function, never put on a command
line (they would be visible in ``ps``) and never logged: they are written
only into a root-owned 0600 NetworkManager keyfile.
"""
from __future__ import annotations

import re
import socket
import time

from ..context import Context

SSID_MAX = 32


class NetworkError(RuntimeError):
    pass


def split_terse(line: str) -> list[str]:
    """Split an ``nmcli -t`` line (``:`` separated, ``\\:`` escaped)."""
    fields, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def _nmcli(ctx: Context, *args: str, timeout: float = 30, input: str | None = None):
    return ctx.runner.run(["nmcli", *args], timeout=timeout, input=input)


def devices(ctx: Context) -> list[dict]:
    res = _nmcli(ctx, "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status")
    out = []
    for line in res.stdout.splitlines():
        f = split_terse(line)
        if len(f) < 4 or f[1] in ("loopback", "bridge", "tun", "wifi-p2p"):
            continue
        out.append({"device": f[0], "type": f[1], "state": f[2], "connection": f[3] or None})
    return out


def device_details(ctx: Context, dev: str) -> dict:
    _check_name(dev)
    res = _nmcli(ctx, "-t", "device", "show", dev)
    info = {"ipv4": [], "dns": [], "gateway": None, "mac": None}
    for line in res.stdout.splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        if key.startswith("IP4.ADDRESS"):
            info["ipv4"].append(val)
        elif key.startswith("IP4.DNS"):
            info["dns"].append(val)
        elif key == "IP4.GATEWAY":
            info["gateway"] = val or None
        elif key == "GENERAL.HWADDR":
            info["mac"] = val.replace("\\", "")
    return info


def status(ctx: Context) -> dict:
    devs = devices(ctx)
    for d in devs:
        if d["state"] == "connected":
            d.update(device_details(ctx, d["device"]))
    gen = _nmcli(ctx, "-t", "-f", "STATE,CONNECTIVITY,WIFI", "general")
    f = split_terse(gen.stdout.strip()) if gen.stdout.strip() else ["unknown", "unknown", "unknown"]
    return {"state": f[0], "connectivity": f[1] if len(f) > 1 else "unknown",
            "wifi_enabled": (f[2] if len(f) > 2 else "") == "enabled", "devices": devs}


def wifi_scan(ctx: Context, rescan: bool = True) -> list[dict]:
    res = _nmcli(ctx, "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN,BSSID", "device", "wifi", "list",
                 "--rescan", "yes" if rescan else "no", timeout=45)
    nets: dict[str, dict] = {}
    for line in res.stdout.splitlines():
        f = split_terse(line)
        if len(f) < 5 or not f[1]:
            continue
        ssid = f[1]
        signal = int(f[2]) if f[2].isdigit() else 0
        cur = nets.get(ssid)
        in_use = f[0] == "*" or bool(cur and cur["in_use"])
        if cur is None or signal > cur["signal"]:
            nets[ssid] = {"ssid": ssid, "signal": signal, "security": f[3] or "open",
                          "secure": bool(f[3]) and f[3] != "--", "channel": f[4], "in_use": in_use}
        else:
            cur["in_use"] = in_use
    return sorted(nets.values(), key=lambda n: (-n["in_use"], -n["signal"]))


def profiles(ctx: Context) -> list[dict]:
    res = _nmcli(ctx, "-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT,ACTIVE", "connection", "show")
    out = []
    for line in res.stdout.splitlines():
        f = split_terse(line)
        if len(f) >= 5 and f[2] in ("802-11-wireless", "802-3-ethernet", "wifi", "ethernet"):
            out.append({"name": f[0], "uuid": f[1], "type": "wifi" if "wireless" in f[2] or f[2] == "wifi" else "ethernet",
                        "autoconnect": f[3] == "yes", "active": f[4] == "yes"})
    return out


def _check_name(s: str) -> None:
    if not s or len(s) > 64 or any(c in s for c in "\n\r\0") or s.startswith("-"):
        raise NetworkError("nom invalide")


def _check_ssid(ssid: str) -> None:
    if not ssid or len(ssid.encode()) > SSID_MAX or any(c in ssid for c in "\n\r\0"):
        raise NetworkError("SSID invalide")


def _keyfile_escape(value: str) -> str:
    value = value.replace("\\", "\\\\")
    if value.startswith(" "):
        value = "\\s" + value[1:]
    return value


def wifi_keyfile(name: str, uuid: str, ssid: str, password: str | None, hidden: bool) -> str:
    """Build a NetworkManager keyfile. The SSID is written as a byte list so
    that any character is represented safely."""
    ssid_bytes = "".join(f"{b};" for b in ssid.encode())
    lines = ["[connection]", f"id={_keyfile_escape(name)}", f"uuid={uuid}", "type=wifi",
             "autoconnect=true", "", "[wifi]", "mode=infrastructure", f"ssid={ssid_bytes}",
             f"hidden={'true' if hidden else 'false'}", ""]
    if password:
        lines += ["[wifi-security]", "key-mgmt=wpa-psk", f"psk={_keyfile_escape(password)}", ""]
    lines += ["[ipv4]", "method=auto", "", "[ipv6]", "method=auto", "addr-gen-mode=default", ""]
    return "\n".join(lines)


def wifi_connect(ctx: Context, ssid: str, password: str | None = None, hidden: bool = False) -> dict:
    """Privileged. The password is written only to a root-owned 0600 keyfile in
    /etc/NetworkManager/system-connections: never on a command line, never logged."""
    import uuid as uuidlib

    from ..config import atomic_write

    _check_ssid(ssid)
    if password is not None and password != "" and not (8 <= len(password) <= 64):
        raise NetworkError("mot de passe Wi-Fi invalide (8 à 63 caractères)")
    if password and any(c in password for c in "\n\r\0"):
        raise NetworkError("mot de passe Wi-Fi invalide")
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", ssid)[:40]
    name = f"nexora-{safe}"
    for p in profiles(ctx):
        if p["name"] == name:
            ctx.runner.run(["nmcli", "connection", "delete", "uuid", p["uuid"]], timeout=30)
    conn_uuid = str(uuidlib.uuid4())
    path = ctx.paths.root / "etc/NetworkManager/system-connections" / f"{name}.nmconnection"
    atomic_write(path, wifi_keyfile(name, conn_uuid, ssid, password or None, hidden).encode(), mode=0o600)
    r = ctx.runner
    r.run(["nmcli", "connection", "load", str(path)], timeout=30)
    res = r.run(["nmcli", "--wait", "40", "connection", "up", "uuid", conn_uuid], timeout=60)
    if not res.ok:
        r.run(["nmcli", "connection", "delete", "uuid", conn_uuid], timeout=30)
        if path.exists():
            path.unlink()
        msg = res.stderr.strip()
        if "Secrets were required" in msg or "secrets" in msg.lower() or "802-1x" in msg:
            msg = "mot de passe incorrect ou authentification refusée"
        raise NetworkError("connexion impossible: " + msg)
    return {"connected": True, "profile": name, "uuid": conn_uuid}


def disconnect(ctx: Context, device: str) -> None:
    _check_name(device)
    res = _nmcli(ctx, "device", "disconnect", device)
    if not res.ok:
        raise NetworkError(res.stderr.strip())


def reconnect(ctx: Context, device: str) -> None:
    _check_name(device)
    res = _nmcli(ctx, "device", "connect", device, timeout=60)
    if not res.ok:
        raise NetworkError(res.stderr.strip())


def forget(ctx: Context, uuid: str) -> None:
    if not re.match(r"^[0-9a-f-]{36}$", uuid):
        raise NetworkError("identifiant de profil invalide")
    res = _nmcli(ctx, "connection", "delete", "uuid", uuid)
    if not res.ok:
        raise NetworkError(res.stderr.strip())


def set_wifi(ctx: Context, enabled: bool) -> None:
    _nmcli(ctx, "radio", "wifi", "on" if enabled else "off")


def set_dns(ctx: Context, uuid: str, servers: list[str]) -> None:
    import ipaddress
    if not re.match(r"^[0-9a-f-]{36}$", uuid):
        raise NetworkError("identifiant de profil invalide")
    for s in servers:
        try:
            ipaddress.ip_address(s)
        except ValueError as e:
            raise NetworkError(f"adresse DNS invalide: {s}") from e
    args = ["connection", "modify", "uuid", uuid, "ipv4.dns", " ".join(servers),
            "ipv4.ignore-auto-dns", "yes" if servers else "no"]
    res = _nmcli(ctx, *args)
    if not res.ok:
        raise NetworkError(res.stderr.strip())
    _nmcli(ctx, "connection", "up", "uuid", uuid, timeout=60)


# --- diagnostics ----------------------------------------------------------------

def ping(ctx: Context, host: str, count: int = 4) -> dict:
    if not re.match(r"^[A-Za-z0-9.:\-]{1,253}$", host) or host.startswith("-"):
        raise NetworkError("hôte invalide")
    res = ctx.runner.run(["ping", "-c", str(count), "-W", "2", "-q", host], timeout=count * 3 + 5)
    m = re.search(r"(\d+)% packet loss", res.stdout)
    rtt = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)", res.stdout)
    return {"host": host, "ok": res.ok, "loss": int(m.group(1)) if m else 100,
            "avg_ms": float(rtt.group(2)) if rtt else None,
            "min_ms": float(rtt.group(1)) if rtt else None, "max_ms": float(rtt.group(3)) if rtt else None}


def dns_check(name: str = "deb.debian.org") -> dict:
    t = time.monotonic()
    try:
        addrs = sorted({a[4][0] for a in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)})
        return {"ok": True, "name": name, "addresses": addrs[:4], "ms": round((time.monotonic() - t) * 1000, 1)}
    except OSError as e:
        return {"ok": False, "name": name, "error": str(e)}


def tcp_check(host: str, port: int, timeout: float = 3.0) -> dict:
    t = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"ok": True, "port": port, "ms": round((time.monotonic() - t) * 1000, 1)}
    except OSError as e:
        return {"ok": False, "port": port, "error": str(e)}


def diagnose(ctx: Context) -> dict:
    """Step-by-step connectivity diagnosis with human-readable advice."""
    st = status(ctx)
    steps = []
    connected = [d for d in st["devices"] if d["state"] == "connected"]
    steps.append({"name": "Interface réseau", "ok": bool(connected),
                  "detail": ", ".join(f"{d['device']} ({d['type']})" for d in connected) or "aucune interface connectée",
                  "advice": None if connected else "Branchez un câble Ethernet ou connectez-vous à un Wi-Fi."})
    gw = next((d.get("gateway") for d in connected if d.get("gateway")), None)
    if gw:
        p = ping(ctx, gw, 3)
        steps.append({"name": "Passerelle (box/routeur)", "ok": p["ok"], "detail": f"{gw} — {p['avg_ms']} ms" if p["ok"] else gw,
                      "advice": None if p["ok"] else "Le routeur ne répond pas : redémarrez la box ou vérifiez le câble."})
    else:
        steps.append({"name": "Passerelle (box/routeur)", "ok": False, "detail": "aucune passerelle",
                      "advice": "Aucune adresse obtenue (DHCP) : vérifiez la connexion."})
    d = dns_check()
    steps.append({"name": "Résolution DNS", "ok": d["ok"], "detail": f"{d.get('ms')} ms" if d["ok"] else d.get("error"),
                  "advice": None if d["ok"] else "Essayez un DNS public (1.1.1.1 ou 9.9.9.9) dans Réseau > DNS."})
    inet = ping(ctx, "1.1.1.1", 3)
    steps.append({"name": "Accès Internet (latence)", "ok": inet["ok"],
                  "detail": f"{inet['avg_ms']} ms, perte {inet['loss']}%" if inet["ok"] else "injoignable",
                  "advice": None if inet["ok"] else "Internet n'est pas accessible depuis le routeur."})
    if inet["ok"] and inet["avg_ms"] and inet["avg_ms"] > 60:
        steps.append({"name": "Qualité pour le cloud gaming", "ok": False, "detail": f"latence {inet['avg_ms']} ms",
                      "advice": "Latence élevée : préférez l'Ethernet ou rapprochez-vous du point d'accès."})
    return {"ok": all(s["ok"] for s in steps), "steps": steps, "status": st}
