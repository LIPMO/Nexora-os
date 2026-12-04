"""Block device classification and internal-disk protection (Disk Guard).

Rule: NEXORA runs from its USB medium (or, once explicitly installed, from its
own disk). Every disk that is neither the boot disk nor an external USB device
is *internal* and must stay unmounted or read-only. Disk Guard sets internal disks read-only at the block layer
(``blockdev --setro``), which also blocks accidental formatting.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..context import Context
from ..runner import CommandError

LSBLK_COLS = "NAME,KNAME,PATH,TYPE,SIZE,RM,RO,TRAN,MODEL,LABEL,FSTYPE,MOUNTPOINTS,PKNAME,HOTPLUG,UUID"
DEV_RE = re.compile(r"^/dev/[a-zA-Z0-9_\-]+$")


class DiskError(RuntimeError):
    pass


def _flat(devs: list[dict], parent: dict | None = None) -> list[dict]:
    out = []
    for d in devs:
        d = dict(d)
        children = d.pop("children", []) or []
        d["parent"] = parent["path"] if parent else None
        out.append(d)
        out.extend(_flat(children, d))
    return out


def lsblk(ctx: Context) -> list[dict]:
    res = ctx.runner.run(["lsblk", "-J", "-b", "-o", LSBLK_COLS], timeout=15)
    if not res.ok:
        raise DiskError("lsblk indisponible: " + res.stderr.strip())
    data = json.loads(res.stdout or '{"blockdevices": []}')
    return _flat(data.get("blockdevices", []))


def _mountpoints(d: dict) -> list[str]:
    mps = d.get("mountpoints") or []
    return [m for m in mps if m]


def boot_disk(ctx: Context, devices: list[dict] | None = None) -> str | None:
    """Return the path of the whole disk NEXORA booted from (``/dev/sdX``).

    Live session: the disk holding the live medium. Installed system: the disk holding ``/``.
    """
    devices = devices if devices is not None else lsblk(ctx)
    medium = str(ctx.paths.live_medium)
    res = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE", medium], timeout=5)
    src = res.stdout.strip() if res.ok else ""
    if not src and (ctx.paths.etc / "installed").exists():
        res = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE", "/"], timeout=5)
        src = res.stdout.strip() if res.ok else ""
        medium = "/"
    by_path = {d["path"]: d for d in devices}
    if not src:
        for d in devices:
            if medium in _mountpoints(d):
                src = d["path"]
                break
    if not src or src not in by_path:
        return None
    dev = by_path[src]
    while dev.get("type") != "disk" and dev.get("parent"):
        dev = by_path.get(dev["parent"], dev)
        if dev.get("parent") is None:
            break
    return dev["path"] if dev.get("type") == "disk" else None


def classify(ctx: Context) -> list[dict]:
    devices = lsblk(ctx)
    boot = boot_disk(ctx, devices)
    disks = []
    for d in devices:
        if d.get("type") not in ("disk",) or d["name"].startswith(("loop", "zram", "sr", "ram")):
            continue
        parts = [p for p in devices if p.get("parent") == d["path"]]
        if d["path"] == boot:
            role = "boot"
        elif d.get("tran") == "usb" or (d.get("rm") and d.get("hotplug")):
            role = "external"
        else:
            role = "internal"
        mounted_rw = []
        for p in [d] + parts:
            for mp in _mountpoints(p):
                if mp != "[SWAP]" and not p.get("ro"):
                    mounted_rw.append(mp)
        disks.append({
            "path": d["path"], "model": (d.get("model") or "").strip(), "size": d.get("size"),
            "transport": d.get("tran"), "removable": bool(d.get("rm")), "read_only": bool(d.get("ro")),
            "role": role,
            "protected": role != "internal" or (bool(d.get("ro")) and not mounted_rw),
            "mounted_rw": mounted_rw if role == "internal" else [],
            "partitions": [{"path": p["path"], "label": p.get("label"), "fstype": p.get("fstype"),
                            "size": p.get("size"), "read_only": bool(p.get("ro")),
                            "mountpoints": _mountpoints(p)} for p in parts],
        })
    return disks


def guard(ctx: Context) -> dict:
    """Set every internal disk and its partitions read-only. Returns a report."""
    report = {"protected": [], "errors": [], "skipped_boot": None, "skipped_install": None}
    lock = ctx.paths.run / "install-target"
    installing = lock.read_text().strip() if lock.exists() else None
    disks = classify(ctx)
    for d in disks:
        if d["role"] == "boot":
            report["skipped_boot"] = d["path"]
            continue
        if d["path"] == installing:           # disk being written by the installer, chosen by the user
            report["skipped_install"] = d["path"]
            continue
        if d["role"] != "internal":
            continue
        for path in [d["path"]] + [p["path"] for p in d["partitions"]]:
            res = ctx.runner.run(["blockdev", "--setro", path], timeout=10)
            (report["protected"] if res.ok else report["errors"]).append(path)
        if d["mounted_rw"]:
            report["errors"].append(f"{d['path']} monté en écriture: {', '.join(d['mounted_rw'])}")
    return report


def find_partition(ctx: Context, dev: str) -> tuple[dict, dict]:
    """Return (disk, partition) records for a partition path."""
    if not DEV_RE.match(dev):
        raise DiskError("périphérique invalide")
    for d in classify(ctx):
        for p in d["partitions"]:
            if p["path"] == dev:
                return d, p
    raise DiskError("partition introuvable")


SAFE_FS = {"ext4", "ext3", "ext2", "vfat", "exfat", "ntfs", "btrfs", "xfs", "iso9660"}


def mount_partition(ctx: Context, dev: str, writable: bool = False) -> str:
    """Mount a partition under /media/nexora. Internal disks: read-only only."""
    disk, part = find_partition(ctx, dev)
    if disk["role"] == "boot":
        raise DiskError("le support NEXORA est géré par le système")
    if part["fstype"] not in SAFE_FS:
        raise DiskError(f"système de fichiers non pris en charge: {part['fstype']}")
    if writable and disk["role"] != "external":
        raise DiskError("les disques internes ne peuvent être montés qu'en lecture seule")
    if part["mountpoints"]:
        return part["mountpoints"][0]
    name = re.sub(r"[^A-Za-z0-9_-]", "_", part["label"] or Path(dev).name)[:32]
    target = ctx.paths.root / "media/nexora" / name
    target.mkdir(parents=True, exist_ok=True)
    opts = ["ro"] if not writable else ["rw", "nosuid", "nodev", "noexec"]
    if not writable and part["fstype"] in ("ext4", "ext3"):
        opts.append("noload")  # do not replay the journal: zero writes
    if part["fstype"] in ("vfat", "exfat", "ntfs"):
        opts += ["uid=1000", "gid=1000", "umask=022"]
    try:
        ctx.runner.run(["mount", "-o", ",".join(opts), dev, str(target)], timeout=30, check=True)
    except CommandError as e:
        raise DiskError(str(e)) from e
    return str(target)


def unmount(ctx: Context, target: str) -> None:
    base = str(ctx.paths.root / "media/nexora")
    if not target.startswith(base + "/") or ".." in target:
        raise DiskError("point de montage non géré par NEXORA")
    ctx.runner.run(["sync"], timeout=60)
    try:
        ctx.runner.run(["umount", target], timeout=60, check=True)
    except CommandError as e:
        raise DiskError(str(e)) from e
