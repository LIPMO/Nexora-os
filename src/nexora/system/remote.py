"""Remote access: SSH terminal and screen sharing (x11vnc + noVNC).

* SSH and screen sharing are disabled by default and reachable from the local
  network only (nftables + sshd ``AllowGroups``).
* Screen sharing starts in **view-only** mode. Control requires an explicit
  approval on the TV (handled by the API), after which x11vnc is restarted
  without ``-viewonly`` for that session.
* The VNC password is random per start, stored in a 0600 tmpfs file.
"""
from __future__ import annotations

import re
import secrets
import string

from ..config import atomic_write
from ..context import Context
from . import services

SSH_USER = "nxadmin"


class RemoteError(RuntimeError):
    pass


def ssh_status(ctx: Context) -> dict:
    st = services.status(ctx, "ssh.service")
    fps = []
    for key in ("ssh_host_ed25519_key.pub", "ssh_host_ecdsa_key.pub", "ssh_host_rsa_key.pub"):
        path = ctx.paths.root / "etc/ssh" / key
        if path.exists():
            res = ctx.runner.run(["ssh-keygen", "-lf", str(path)], timeout=10)
            if res.ok:
                fps.append(res.stdout.strip())
    return {"enabled": st["enabled"], "active": st["active"], "user": SSH_USER, "port": 22, "fingerprints": fps}


def set_ssh(ctx: Context, enabled: bool) -> dict:
    if enabled:
        # Host keys are generated per installation (never shipped in the ISO).
        ctx.runner.run(["ssh-keygen", "-A"], timeout=60)
    services.set_enabled(ctx, "ssh.service", enabled)
    return ssh_status(ctx)


def set_admin_password(ctx: Context, password: str) -> None:
    """Sync the NEXORA admin password to the Linux SSH account (via stdin)."""
    if any(c in password for c in "\n\r\0"):
        raise RemoteError("mot de passe invalide")
    res = ctx.runner.run(["chpasswd"], input=f"{SSH_USER}:{password}\n", timeout=30)
    if not res.ok:
        raise RemoteError("impossible de définir le mot de passe SSH")


def _vnc_password(length: int = 8) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def vnc_start(ctx: Context, control: bool = False) -> dict:
    d = ctx.paths.vnc_run
    d.mkdir(parents=True, exist_ok=True)
    password = _vnc_password()
    atomic_write(d / "passwd", (password + "\n").encode(), mode=0o600)
    atomic_write(d / "mode", (b"control\n" if control else b"view\n"), mode=0o644)
    ctx.runner.run(["chown", "-R", "player:player", str(d)], timeout=10)
    res = ctx.runner.run(["systemctl", "restart", "nexora-vnc.service"], timeout=30)
    if not res.ok:
        raise RemoteError("impossible de démarrer le partage d'écran: " + res.stderr.strip())
    ctx.runner.run(["systemctl", "start", "nexora-novnc.service"], timeout=30)
    return vnc_status(ctx, include_password=True)


def vnc_stop(ctx: Context) -> dict:
    ctx.runner.run(["systemctl", "stop", "nexora-novnc.service", "nexora-vnc.service"], timeout=30)
    for f in ("passwd", "mode"):
        p = ctx.paths.vnc_run / f
        if p.exists():
            p.unlink()
    return vnc_status(ctx)


def vnc_status(ctx: Context, include_password: bool = False) -> dict:
    st = services.status(ctx, "nexora-vnc.service")
    mode_file = ctx.paths.vnc_run / "mode"
    mode = mode_file.read_text().strip() if mode_file.exists() else None
    clients = 0
    res = ctx.runner.run(["ss", "-Htn", "state", "established", "( sport = :5900 )"], timeout=5)
    if res.ok:
        clients = len([l for l in res.stdout.splitlines() if l.strip()])
    out = {"active": st["active"], "mode": mode, "port": 5900, "web_port": 6080, "clients": clients}
    if include_password:
        pw = ctx.paths.vnc_run / "passwd"
        out["password"] = pw.read_text().strip() if pw.exists() else None
    return out


def set_hostname(ctx: Context, hostname: str) -> None:
    if not re.match(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", hostname):
        raise RemoteError("nom d'hôte invalide")
    res = ctx.runner.run(["hostnamectl", "set-hostname", hostname], timeout=20)
    if not res.ok:
        raise RemoteError(res.stderr.strip())


def set_timezone(ctx: Context, tz: str) -> None:
    if not re.match(r"^[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}$", tz):
        raise RemoteError("fuseau horaire invalide")
    zoneinfo = ctx.paths.root / "usr/share/zoneinfo" / tz
    if str(ctx.paths.root) == "/" and not zoneinfo.exists():
        raise RemoteError("fuseau horaire inconnu")
    res = ctx.runner.run(["timedatectl", "set-timezone", tz], timeout=20)
    if not res.ok:
        raise RemoteError(res.stderr.strip())


def apply_performance(ctx: Context, profile: str, ram_bytes: int | None = None) -> dict:
    """Apply a performance profile: CPU governor + memory tuning."""
    if profile not in ("auto", "light", "performance"):
        raise RemoteError("profil inconnu")
    effective = profile
    if profile == "auto":
        effective = "light" if (ram_bytes or 0) and ram_bytes <= 4.5 * 1024**3 else "balanced"
    governor = {"light": "powersave", "balanced": "schedutil", "performance": "performance"}[effective]
    applied = 0
    cpu_root = ctx.paths.root / "sys/devices/system/cpu"
    for gov_file in sorted(cpu_root.glob("cpu[0-9]*/cpufreq/scaling_governor")):
        avail_file = gov_file.with_name("scaling_available_governors")
        avail = avail_file.read_text().split() if avail_file.exists() else []
        target = governor if governor in avail else ("schedutil" if "schedutil" in avail else None)
        if target:
            try:
                gov_file.write_text(target)
                applied += 1
            except OSError:
                pass
    swappiness = "10" if effective == "performance" else "60" if effective == "light" else "30"
    ctx.runner.run(["sysctl", "-q", f"vm.swappiness={swappiness}"], timeout=10)
    return {"profile": profile, "effective": effective, "governor": governor, "cpus": applied}
