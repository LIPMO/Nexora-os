"""systemd services, journal and power management (allow-listed)."""
from __future__ import annotations

import json
import re

from ..context import Context

# Only these units can be inspected or toggled from NEXORA.
SERVICES: dict[str, dict] = {
    "nexora-api.service": {"name": "Serveur NEXORA", "toggle": False, "desc": "API et interface console"},
    "nexora-admin.service": {"name": "Dashboard web", "toggle": True, "desc": "Administration depuis le réseau local (HTTPS)"},
    "nexora-helper.socket": {"name": "Assistant système", "toggle": False, "desc": "Opérations privilégiées contrôlées"},
    "ssh.service": {"name": "Terminal SSH", "toggle": True, "desc": "Terminal distant sécurisé (réseau local)"},
    "nexora-vnc.service": {"name": "Partage d'écran", "toggle": True, "desc": "Visualisation de l'écran (VNC + noVNC)"},
    "nexora-novnc.service": {"name": "Visionneuse web", "toggle": True, "desc": "Accès navigateur au partage d'écran"},
    "NetworkManager.service": {"name": "Réseau", "toggle": False, "desc": "Ethernet et Wi-Fi"},
    "avahi-daemon.service": {"name": "Découverte réseau", "toggle": True, "desc": "nexora.local et détection Moonlight"},
    "nftables.service": {"name": "Pare-feu", "toggle": False, "desc": "Filtrage réseau (nftables)"},
    "fail2ban.service": {"name": "Anti-intrusion", "toggle": True, "desc": "Blocage des tentatives répétées (SSH)"},
    "bluetooth.service": {"name": "Bluetooth", "toggle": True, "desc": "Manettes sans fil Bluetooth"},
    "nexora-backup.timer": {"name": "Sauvegarde automatique", "toggle": True, "desc": "Sauvegarde quotidienne"},
    "nexora-diskguard.service": {"name": "Protection des disques", "toggle": False, "desc": "Disques internes en lecture seule"},
}

LOG_UNITS = [u for u in SERVICES if not u.endswith((".socket", ".timer"))] + ["nexora-session.service", "nexora-helper.service"]


class ServiceError(RuntimeError):
    pass


def _check_unit(unit: str, need_toggle: bool = False) -> dict:
    meta = SERVICES.get(unit)
    if meta is None:
        raise ServiceError("service non autorisé")
    if need_toggle and not meta["toggle"]:
        raise ServiceError("ce service est essentiel et ne peut pas être désactivé")
    return meta


def status(ctx: Context, unit: str) -> dict:
    meta = _check_unit(unit)
    res = ctx.runner.run(["systemctl", "show", unit, "--no-pager",
                          "-p", "ActiveState,SubState,UnitFileState,LoadState,ActiveEnterTimestamp"], timeout=10)
    props = dict(line.split("=", 1) for line in res.stdout.splitlines() if "=" in line)
    return {"unit": unit, **meta,
            "active": props.get("ActiveState") == "active",
            "state": props.get("ActiveState", "unknown"), "sub": props.get("SubState", ""),
            "enabled": props.get("UnitFileState") in ("enabled", "static", "enabled-runtime"),
            "installed": props.get("LoadState", "not-found") != "not-found",
            "since": props.get("ActiveEnterTimestamp", "")}


def list_all(ctx: Context) -> list[dict]:
    return [status(ctx, u) for u in SERVICES]


def set_enabled(ctx: Context, unit: str, enabled: bool) -> dict:
    """Privileged: enable+start or disable+stop an allow-listed unit."""
    _check_unit(unit, need_toggle=True)
    verb = ["enable", "--now"] if enabled else ["disable", "--now"]
    res = ctx.runner.run(["systemctl", *verb, unit], timeout=60)
    if not res.ok:
        raise ServiceError(res.stderr.strip() or "échec systemctl")
    return status(ctx, unit)


def restart(ctx: Context, unit: str) -> dict:
    _check_unit(unit)
    res = ctx.runner.run(["systemctl", "restart", unit], timeout=60)
    if not res.ok:
        raise ServiceError(res.stderr.strip() or "échec systemctl")
    return status(ctx, unit)


def journal(ctx: Context, unit: str | None = None, lines: int = 200, priority: str | None = None) -> list[dict]:
    lines = max(10, min(int(lines), 1000))
    argv = ["journalctl", "--no-pager", "-o", "json", "-n", str(lines)]
    if unit:
        if unit not in LOG_UNITS:
            raise ServiceError("journal non autorisé")
        argv += ["-u", unit]
    if priority:
        if not re.match(r"^[0-7]$", priority):
            raise ServiceError("priorité invalide")
        argv += ["-p", priority]
    res = ctx.runner.run(argv, timeout=20)
    out = []
    for line in res.stdout.splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        msg = e.get("MESSAGE", "")
        if isinstance(msg, list):  # binary payload
            msg = bytes(msg).decode("utf-8", "replace")
        out.append({"ts": int(e.get("__REALTIME_TIMESTAMP", "0")) / 1e6, "unit": e.get("_SYSTEMD_UNIT", e.get("SYSLOG_IDENTIFIER", "")),
                    "priority": int(e.get("PRIORITY", 6)), "message": msg})
    return out


def power(ctx: Context, action: str) -> None:
    """Privileged: reboot or poweroff (syncs disks first to protect the USB)."""
    if action not in ("reboot", "poweroff"):
        raise ServiceError("action d'alimentation invalide")
    ctx.runner.run(["sync"], timeout=120)
    res = ctx.runner.run(["systemctl", action], timeout=30)
    if not res.ok:
        raise ServiceError(res.stderr.strip() or "échec")
