"""USB persistence: status, integrity and creation of the persistence partition.

The ISO is a hybrid image. Once written to a USB drive, the space after the
image is unallocated. :func:`setup` appends an ext4 partition labelled
``nexora-data`` in that free space and writes ``persistence.conf`` (``/ union``)
so that live-boot overlays the whole root filesystem on it at next boot.
Only the boot USB device is ever modified.
"""
from __future__ import annotations

import json
import tempfile

from ..context import Context
from ..runner import CommandError
from . import disks

LABEL = "nexora-data"
MIN_SIZE = 1024**3          # 1 GiB
ALIGN = 2048                # sectors (1 MiB with 512-byte sectors)


class PersistenceError(RuntimeError):
    pass


def status(ctx: Context) -> dict:
    out = {"active": False, "label": LABEL, "device": None, "size": None, "used": None,
           "free": None, "state": None, "boot_disk": None, "boot_transport": None,
           "can_create": False, "free_space": 0, "reason": None,
           "installed": (ctx.paths.etc / "installed").exists()}
    if out["installed"]:
        out["reason"] = "NEXORA est installé sur disque : la persistance USB n'est pas nécessaire"
        return out
    try:
        devs = disks.lsblk(ctx)
    except disks.DiskError as e:
        out["reason"] = str(e)
        return out
    for d in devs:
        if d.get("label") == LABEL and d.get("type") == "part":
            out["device"] = d["path"]
            out["size"] = d.get("size")
            mps = [m for m in (d.get("mountpoints") or []) if m]
            out["active"] = any("/run/live/persistence" in m for m in mps)
    if out["device"]:
        res = ctx.runner.run(["dumpe2fs", "-h", out["device"]], timeout=15)
        for line in res.stdout.splitlines():
            if line.startswith("Filesystem state:"):
                out["state"] = line.split(":", 1)[1].strip()
            elif line.startswith("Block count:"):
                blocks = int(line.split(":")[1])
                out["_blocks"] = blocks
            elif line.startswith("Free blocks:"):
                out["_free_blocks"] = int(line.split(":")[1])
            elif line.startswith("Block size:"):
                out["_bs"] = int(line.split(":")[1])
        if "_bs" in out and "_blocks" in out and "_free_blocks" in out:
            out["free"] = out["_free_blocks"] * out["_bs"]
            out["used"] = (out["_blocks"] - out["_free_blocks"]) * out["_bs"]
        for k in ("_blocks", "_free_blocks", "_bs"):
            out.pop(k, None)
    boot = disks.boot_disk(ctx, devs)
    out["boot_disk"] = boot
    if boot:
        rec = next((d for d in devs if d["path"] == boot), {})
        out["boot_transport"] = rec.get("tran")
        if not out["device"]:
            try:
                plan = plan_partition(ctx, boot)
                out["free_space"] = plan["size_bytes"]
                out["can_create"] = True
            except PersistenceError as e:
                out["reason"] = str(e)
    elif not out["device"]:
        out["reason"] = "support de démarrage Live introuvable"
    return out


def plan_partition(ctx: Context, disk: str) -> dict:
    """Compute where the persistence partition would go (free space at the end)."""
    devs = disks.lsblk(ctx)
    rec = next((d for d in devs if d["path"] == disk), None)
    if rec is None:
        raise PersistenceError("disque introuvable")
    if rec.get("tran") != "usb" and not rec.get("rm"):
        raise PersistenceError("le support de démarrage n'est pas un périphérique USB amovible : "
                               "NEXORA refuse de le modifier")
    res = ctx.runner.run(["sfdisk", "-J", disk], timeout=15)
    if not res.ok:
        raise PersistenceError("table de partitions illisible: " + res.stderr.strip())
    table = json.loads(res.stdout)["partitiontable"]
    if table.get("label") != "dos":
        raise PersistenceError(f"table de partitions '{table.get('label')}' non gérée (attendu: dos/MBR hybride)")
    parts = table.get("partitions", [])
    if len(parts) >= 4:
        raise PersistenceError("plus d'emplacement de partition primaire libre")
    sector = int(table.get("sectorsize", 512))
    total = int(ctx.runner.run(["blockdev", "--getsz", disk], timeout=10, check=True).stdout.strip())
    total = total * 512 // sector
    end = max((int(p["start"]) + int(p["size"]) for p in parts), default=0)
    start = ((end + ALIGN - 1) // ALIGN) * ALIGN
    size = total - start
    if size * sector < MIN_SIZE:
        raise PersistenceError(f"espace libre insuffisant sur la clé ({size * sector // 1024**2} Mo, minimum 1024 Mo)")
    return {"disk": disk, "start": start, "size": size, "size_bytes": size * sector,
            "number": len(parts) + 1, "sector_size": sector}


def partition_path(disk: str, number: int) -> str:
    return f"{disk}p{number}" if disk[-1].isdigit() else f"{disk}{number}"


def setup(ctx: Context, progress=lambda pct, msg: None) -> dict:
    st = status(ctx)
    if st["device"]:
        raise PersistenceError(f"une partition de persistance existe déjà ({st['device']})")
    if not st["boot_disk"]:
        raise PersistenceError(st["reason"] or "support de démarrage introuvable")
    plan = plan_partition(ctx, st["boot_disk"])
    disk, part = plan["disk"], partition_path(plan["disk"], plan["number"])
    r = ctx.runner
    try:
        progress(10, "Création de la partition")
        r.run(["sfdisk", "--append", "--no-reread", "--no-tell-kernel", disk],
              input=f"start={plan['start']}, size={plan['size']}, type=83\n", timeout=60, check=True)
        progress(30, "Mise à jour de la table du noyau")
        r.run(["partx", "-a", "--nr", str(plan["number"]), disk], timeout=30)
        r.run(["udevadm", "settle"], timeout=60)
        progress(45, "Formatage ext4")
        r.run(["mkfs.ext4", "-F", "-L", LABEL,
               "-E", "lazy_itable_init=1,lazy_journal_init=1", "-m", "1", part], timeout=1800, check=True)
        progress(80, "Configuration de la persistance")
        mnt = tempfile.mkdtemp(prefix="nexora-persist-")
        r.run(["mount", part, mnt], timeout=60, check=True)
        try:
            with open(f"{mnt}/persistence.conf", "w") as f:
                f.write("/ union\n")
        finally:
            r.run(["sync"], timeout=120)
            r.run(["umount", mnt], timeout=60)
    except CommandError as e:
        raise PersistenceError(str(e)) from e
    progress(100, "Persistance prête : redémarrez NEXORA")
    return {"device": part, "size_bytes": plan["size_bytes"], "reboot_required": True}
