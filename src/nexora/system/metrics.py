"""Live system metrics from real sources (psutil, /proc, /sys, lspci)."""
from __future__ import annotations

import os
import platform
import re
import socket
import time
from pathlib import Path

try:
    import psutil
except ImportError:  # pragma: no cover - psutil is a hard dependency on the image
    psutil = None

from .. import __version__
from ..context import Context


def _read(path: str | Path, default: str = "") -> str:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def cpu() -> dict:
    if psutil is None:
        return {}
    freq = psutil.cpu_freq()
    model = ""
    for line in _read("/proc/cpuinfo").splitlines():
        if line.startswith("model name"):
            model = line.split(":", 1)[1].strip()
            break
    load = os.getloadavg() if hasattr(os, "getloadavg") else (0, 0, 0)
    return {
        "model": model or platform.processor(),
        "cores": psutil.cpu_count(logical=False) or 0,
        "threads": psutil.cpu_count() or 0,
        "percent": psutil.cpu_percent(interval=None),
        "per_core": psutil.cpu_percent(interval=None, percpu=True),
        "freq_mhz": round(freq.current) if freq else None,
        "load": [round(x, 2) for x in load],
    }


def memory() -> dict:
    if psutil is None:
        return {}
    vm, sw = psutil.virtual_memory(), psutil.swap_memory()
    return {"total": vm.total, "available": vm.available, "used": vm.total - vm.available,
            "percent": vm.percent, "swap_total": sw.total, "swap_used": sw.used}


def storage(paths) -> list[dict]:
    """Usage of the filesystems that matter on a live system."""
    out = []
    seen = set()
    # live-boot mounts each persistence partition under /run/live/persistence/<device>
    pers = paths.persistence_mount
    pers_mounts = sorted(str(d) for d in pers.iterdir() if d.is_dir()) if pers.is_dir() else []
    live = paths.live_medium.exists()
    candidates = [("Système (overlay)" if live else "Système", "/"), *[("Persistance", m) for m in pers_mounts],
                  ("Support Live", str(paths.live_medium)), ("Données joueur", str(paths.player_home))]
    if psutil is None:
        return out
    for label, mnt in candidates:
        if not os.path.exists(mnt):
            continue
        try:
            u = psutil.disk_usage(mnt)
        except OSError:
            continue
        key = (u.total, u.used)
        if key in seen:
            continue
        seen.add(key)
        out.append({"label": label, "mount": mnt, "total": u.total, "used": u.used,
                    "free": u.free, "percent": u.percent})
    return out


def temperatures() -> list[dict]:
    out = []
    if psutil is not None and hasattr(psutil, "sensors_temperatures"):
        try:
            for chip, entries in psutil.sensors_temperatures().items():
                for e in entries:
                    if e.current is None or e.current <= 0:
                        continue
                    out.append({"chip": chip, "label": e.label or chip, "current": round(e.current, 1),
                                "high": e.high, "critical": e.critical})
        except (OSError, RuntimeError):
            pass
    return out


def gpus(ctx: Context) -> list[dict]:
    """Detect GPUs through lspci and identify the kernel driver in use."""
    res = ctx.runner.run(["lspci", "-mm", "-nn", "-k"], timeout=10)
    gpus_found = []
    if not res.ok:
        return gpus_found
    current = None
    for line in res.stdout.splitlines():
        if line and not line.startswith(("\t", " ")):
            fields = re.findall(r'"([^"]*)"', line)
            if len(fields) >= 3 and re.search(r"VGA|3D|Display", fields[0]):
                current = {"slot": line.split()[0], "vendor": fields[1], "model": fields[2], "driver": None}
                gpus_found.append(current)
            else:
                current = None
        elif current is not None and "Kernel driver in use" in line:
            current["driver"] = line.split(":", 1)[1].strip()
    for g in gpus_found:
        g["notes"] = gpu_notes(g)
    return gpus_found


GT710_IDS = {"128b": "GK208B (Kepler)", "1288": "GK208B (Kepler)", "1289": "GK208 (Kepler)",
             "104a": "GF119 (Fermi)", "1281": "GK208 (Kepler)"}


def gpu_notes(gpu: dict) -> str:
    m = re.search(r"\[10de:([0-9a-f]{4})\]", gpu["model"])
    model = gpu["model"].lower()
    if m and m.group(1) in GT710_IDS or "gt 710" in model:
        chip = GT710_IDS.get(m.group(1), "") if m else ""
        if "Fermi" in chip:
            return ("GeForce GT 710 Fermi : pilote nouveau, OpenGL 4.3 max via Mesa, pas de Vulkan. "
                    "Réservé au rétro-gaming léger et au streaming.")
        return ("GeForce GT 710 Kepler : pilote libre nouveau (le pilote propriétaire 470, dernier à "
                "gérer Kepler, n'est plus fourni par Debian 13). Performances 3D limitées ; "
                "idéal pour rétro-gaming 2D/3D léger et streaming (Moonlight, cloud).")
    if gpu.get("driver") == "nouveau":
        return "Pilote libre nouveau (Mesa)."
    return ""


def network_addresses() -> list[dict]:
    out = []
    if psutil is None:
        return out
    stats = psutil.net_if_stats()
    for name, addrs in psutil.net_if_addrs().items():
        if name == "lo":
            continue
        ipv4 = [a.address for a in addrs if a.family == socket.AF_INET]
        ipv6 = [a.address.split("%")[0] for a in addrs if a.family == socket.AF_INET6
                and not a.address.startswith("fe80")]
        st = stats.get(name)
        out.append({"interface": name, "ipv4": ipv4, "ipv6": ipv6,
                    "up": bool(st and st.isup), "speed_mbps": st.speed if st else 0,
                    "kind": "wifi" if name.startswith(("wl", "wlan")) else "ethernet" if name.startswith(("en", "eth")) else "other"})
    return out


def primary_ip() -> str | None:
    """IP of the interface holding the default route (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # TEST-NET-1, UDP connect sends nothing
        ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None
    finally:
        s.close()


def net_io() -> dict:
    if psutil is None:
        return {}
    c = psutil.net_io_counters()
    return {"bytes_sent": c.bytes_sent, "bytes_recv": c.bytes_recv, "ts": time.time()}


def live_boot_info(ctx: Context) -> dict:
    cmdline = _read(ctx.paths.root / "proc/cmdline") if str(ctx.paths.root) != "/" else _read("/proc/cmdline")
    return {
        "live": ctx.paths.live_medium.exists(),
        "installed": (ctx.paths.etc / "installed").exists(),
        "persistence_requested": "persistence" in cmdline.split(),
        "toram": "toram" in cmdline.split(),
        "cmdline": cmdline,
    }


def overview(ctx: Context) -> dict:
    boot = psutil.boot_time() if psutil else time.time()
    return {
        "product": "NEXORA OS",
        "version": __version__,
        "hostname": socket.gethostname(),
        "kernel": platform.release(),
        "uptime_s": int(time.time() - boot),
        "time": time.time(),
        "ip": primary_ip(),
        "cpu": cpu(),
        "memory": memory(),
        "storage": storage(ctx.paths),
        "temperatures": temperatures(),
        "network": network_addresses(),
        "net_io": net_io(),
        "live": live_boot_info(ctx),
    }
