"""Optional installation of NEXORA OS on a hard disk.

NEXORA is a Live USB system first: nothing is ever written to an internal disk
unless the user explicitly chooses to install. The installer:

* runs only from a Live session (it copies the read-only system image,
  ``live/filesystem.squashfs``, from the boot medium);
* erases **one whole disk**, chosen on the TV console: no resizing, no dual boot;
* never accepts the NEXORA boot medium, a disk with mounted partitions or a
  disk smaller than :data:`MIN_SIZE`;
* checks that the disk still has the size seen when it was chosen, so that a
  disk swapped in the meantime is refused;
* lays out GPT with a BIOS boot partition, an EFI system partition and an ext4
  root, then installs GRUB for both UEFI (Debian's signed shim + GRUB, so Secure
  Boot keeps working) and legacy BIOS.

The installed system has no live-boot: its own disk is the "boot" disk for
:mod:`nexora.system.disks`, every other internal disk stays read-only.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

from ..context import Context
from ..runner import CommandError
from . import disks
from .persistence import partition_path

MIN_SIZE = 14 * 1024**3          # "16 GB" disks are about 14.9 GiB
ROOT_LABEL = "nexora-root"
ESP_LABEL = "NEXORA-EFI"
CONFIRM_WORD = "EFFACER"
LIVE_PACKAGES = ("live-boot", "live-boot-initramfs-tools", "live-tools", "live-config", "live-config-systemd")
# User data copied on request: accounts and settings, games, saves, controller and RetroArch configuration.
DATA_PATHS = ("etc/nexora", "var/lib/nexora", "home/player")
# Kept when an existing installation is updated in place: user data, Flatpak apps (Steam...),
# Wi-Fi networks, paired Bluetooth controllers, SSH host keys and the machine identity.
PRESERVE_PATHS = ("home", "etc/nexora", "var/lib/nexora", "var/lib/flatpak", "etc/NetworkManager/system-connections",
                  "var/lib/bluetooth", "etc/ssh", "etc/machine-id")
KEEP_DIR = ".nexora-keep"
SYSTEM_FACTOR = 3                 # installed system ≈ 3 x the zstd squashfs
SPACE_MARGIN = 2 * 1024**3        # free room left after installation (logs, updates)
HIDDEN_DISK_RE = re.compile(r"^/dev/mmcblk\d+(boot\d+|rpmb)$")   # eMMC hardware areas, not real disks
BOOT_FILES = ("boot/grub/grub.cfg", "boot/efi/EFI/BOOT/BOOTX64.EFI")   # BOOTX64.EFI is the signed shim
SELFTEST_ARGS = "console=tty0 console=ttyS0,115200 nexora.selftest=1 nexora.selftest.poweroff=60"

LAYOUT = """label: gpt
size=1MiB, type=21686148-6449-6E6F-744E-656564454649, name="bios-boot"
size=512MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="efi"
type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name="nexora-root"
"""

SAFE_GRAPHICS_ENTRY = """#!/bin/sh
# NEXORA: extra boot entry with the GPU driver disabled (rescue for display problems).
cat <<'EOF'
menuentry "NEXORA OS (graphismes sans échec)" --class nexora {{
    search --no-floppy --fs-uuid --set=root {uuid}
    linux /vmlinuz root=UUID={uuid} ro quiet nomodeset nexora.safegfx=1
    initrd /initrd.img
}}
EOF
"""


class InstallError(RuntimeError):
    pass


def _cmdline(ctx: Context) -> str:
    path = Path("/proc/cmdline") if str(ctx.paths.root) == "/" else ctx.paths.root / "proc/cmdline"
    try:
        return path.read_text()
    except OSError:
        return ""


def squashfs_path(ctx: Context) -> Path:
    return ctx.paths.live_medium / "live/filesystem.squashfs"


def is_live(ctx: Context) -> bool:
    return squashfs_path(ctx).exists()


def marker(ctx: Context) -> Path:
    return ctx.paths.etc / "installed"


def is_installed(ctx: Context) -> bool:
    return marker(ctx).exists()


def installer_mode(ctx: Context) -> bool:
    return any(a == "nexora.installer" or a.startswith("nexora.installer=") for a in _cmdline(ctx).split())


def candidates(ctx: Context) -> list[dict]:
    """Disks that could receive NEXORA, with the reasons a disk is refused and warnings."""
    out = []
    for d in disks.classify(ctx):
        if d["role"] == "boot" or HIDDEN_DISK_RE.match(d["path"]):
            continue                      # the NEXORA key itself is never offered
        reasons, warnings = [], []
        if (d.get("size") or 0) < MIN_SIZE:
            reasons.append(f"trop petit (minimum {MIN_SIZE // 1024**3} Go)")
        # Active swap ("[SWAP]") is switched off by the installer itself; real mounts must be undone first.
        mounted = [mp for p in d["partitions"] for mp in p["mountpoints"] if mp and mp != "[SWAP]"]
        if mounted:
            reasons.append("partitions montées : " + ", ".join(mounted) + " (démontez-les d'abord)")
        fstypes = {(p.get("fstype") or "").lower() for p in d["partitions"]}
        if fstypes & {"ntfs", "bitlocker"}:
            warnings.append("contient des partitions Windows (NTFS ou BitLocker)")
        if fstypes & {"ext4", "ext3", "btrfs", "xfs"}:
            warnings.append("contient des partitions Linux")
        if d["partitions"]:
            warnings.append(f"{len(d['partitions'])} partition(s) et toutes leurs données seront supprimées")
        parts = {p["path"]: p for p in d["partitions"]}
        root_p, esp_p = parts.get(partition_path(d["path"], 3)), parts.get(partition_path(d["path"], 2))
        nexora = bool(root_p and root_p.get("label") == ROOT_LABEL and (root_p.get("fstype") or "") == "ext4"
                      and esp_p and (esp_p.get("fstype") or "") == "vfat")
        out.append({"path": d["path"], "model": d.get("model") or "", "size": d.get("size"), "nexora": nexora,
                    "transport": d.get("transport"), "removable": d.get("removable"), "role": d["role"],
                    "partitions": d["partitions"], "eligible": not reasons, "reasons": reasons,
                    "warnings": warnings})
    return out


def status(ctx: Context) -> dict:
    live = is_live(ctx)
    out = {"live": live, "installed": is_installed(ctx), "installer_mode": installer_mode(ctx),
           "firmware": "uefi" if Path("/sys/firmware/efi").exists() else "bios",
           "min_size": MIN_SIZE, "confirm_word": CONFIRM_WORD, "disks": [], "reason": None}
    if not live:
        out["reason"] = "l'installation se lance depuis la clé NEXORA (session Live)"
        return out
    try:
        out["disks"] = candidates(ctx)
    except disks.DiskError as e:
        out["reason"] = str(e)
    usable = lambda d: (d.get("size") or 0) - 520 * 1024**2  # noqa: E731
    need = {"system": space_needed(ctx, False), "with_data": space_needed(ctx, True)}
    out["space_needed"] = need
    for d in out["disks"]:
        d["fits_system"] = usable(d) >= need["system"]
        d["fits_data"] = usable(d) >= need["with_data"]
        if d["eligible"] and not d["fits_system"]:
            d["eligible"] = False
            d["reasons"].append(f"pas assez de place ({need['system'] / 1024**3:.1f} Go nécessaires)")
    return out


def _check_target(ctx: Context, disk: str, expected_size: int) -> dict:
    if not isinstance(disk, str) or not disks.DEV_RE.match(disk):
        raise InstallError("disque invalide")
    if not is_live(ctx):
        raise InstallError("l'installation se lance uniquement depuis la clé NEXORA (session Live)")
    cand = next((c for c in candidates(ctx) if c["path"] == disk), None)
    if cand is None:
        raise InstallError("disque introuvable ou non autorisé (la clé NEXORA ne peut pas être choisie)")
    if not cand["eligible"]:
        raise InstallError("; ".join(cand["reasons"]))
    if cand["size"] != expected_size:
        raise InstallError("le disque a changé depuis la sélection : recommencez")
    return cand


def _tree_size(path: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for f in files:
            try:
                st = os.lstat(os.path.join(dirpath, f))
            except OSError:
                continue
            total += st.st_size
    return total


def space_needed(ctx: Context, keep_data: bool) -> int:
    """Bytes the root partition needs: the uncompressed system, copied data and a margin."""
    need = squashfs_path(ctx).stat().st_size * SYSTEM_FACTOR + SPACE_MARGIN
    if keep_data:
        need += sum(_tree_size(ctx.paths.root / rel) for rel in DATA_PATHS)
    return need


def _check_space(ctx: Context, cand: dict, keep_data: bool) -> None:
    usable = (cand.get("size") or 0) - 520 * 1024**2           # minus BIOS boot + EFI partitions
    need = space_needed(ctx, keep_data)
    if need > usable:
        gib = 1024**3
        hint = " Décochez la copie des jeux ou choisissez un disque plus grand." if keep_data else ""
        raise InstallError(f"pas assez de place sur ce disque : {need / gib:.1f} Go nécessaires, "
                           f"{usable / gib:.1f} Go disponibles.{hint}")


def _wait_for(ctx: Context, devs: list[str], timeout: float = 20) -> None:
    """The kernel creates partition nodes asynchronously after repartitioning."""
    if str(ctx.paths.root) != "/":
        return                                       # test / development sandbox: no real devices
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if all(Path(d).exists() for d in devs):
            return
        ctx.runner.run(["udevadm", "settle", "--timeout=5"], timeout=10)
        time.sleep(0.5)
    raise InstallError("les nouvelles partitions n'apparaissent pas : débranchez puis rebranchez le disque, ou redémarrez")


def _remove_old_boot_entries(ctx: Context) -> None:
    """Drop "NEXORA OS" firmware entries left by an earlier installation (non-fatal)."""
    res = ctx.runner.run(["efibootmgr"], timeout=30)
    for line in res.stdout.splitlines():
        m = re.match(r"^Boot([0-9A-Fa-f]{4})\*?\s+NEXORA OS\b", line)
        if m:
            ctx.runner.run(["efibootmgr", "-q", "-b", m.group(1), "-B"], timeout=30)


def verify(target: Path) -> list[str]:
    """Files without which the installed disk cannot boot (UEFI shim + fallback, BIOS GRUB, kernel)."""
    missing = [f for f in BOOT_FILES if not (target / f).is_file()]
    if not any((target / "boot").glob("vmlinuz-*")):
        missing.append("boot/vmlinuz-*")
    if not any((target / "boot").glob("initrd.img-*")):
        missing.append("boot/initrd.img-*")
    return missing


def install(ctx: Context, disk: str, expected_size: int, keep_data: bool = False,
            progress=lambda pct, msg: None, extra_cmdline: str = "", upgrade: bool = False) -> dict:
    """Erase ``disk`` and install NEXORA OS on it, or (``upgrade``) replace the system of an existing
    NEXORA installation while keeping its data (:data:`PRESERVE_PATHS`). Runs as root in the helper."""
    cand = _check_target(ctx, disk, expected_size)
    if upgrade:
        if not cand.get("nexora"):
            raise InstallError("aucune installation NEXORA sur ce disque : choisissez une installation complète")
        keep_data = False                      # the disk's own data is kept; nothing is copied from the key
    else:
        _check_space(ctx, cand, keep_data)
    r = ctx.runner
    p_esp, p_root = partition_path(disk, 2), partition_path(disk, 3)
    lock = ctx.paths.run / "install-target"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(disk)                     # the disk guard leaves this disk alone meanwhile
    target = Path(tempfile.mkdtemp(prefix="nexora-install-"))
    efi_boot = Path("/sys/firmware/efi").exists()

    def run(argv, timeout=600, **kw):
        try:
            return r.run(argv, timeout=timeout, check=True, **kw)
        except CommandError as e:
            raise InstallError(str(e)) from e

    def chroot(*argv, timeout=1800):
        return run(["chroot", str(target), *argv], timeout=timeout,
                   env={"DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C.UTF-8"})

    try:
        kept: list[str] = []
        if upgrade:
            kept = _upgrade_in_place(ctx, disk, cand, target, p_root, run, progress)
        else:
            _fresh_layout(ctx, disk, cand, target, p_esp, p_root, run, progress)

        progress(10, "Copie du système")
        last = [10]

        def on_line(line: str) -> None:
            m = re.search(r"(\d{1,3})\s*%?\s*$", line.strip())
            if m and int(m.group(1)) <= 100:
                pct = 10 + int(m.group(1)) * 65 // 100
                if pct > last[0]:
                    last[0] = pct
                    progress(pct, "Copie du système")

        res = r.stream(["unsquashfs", "-f", "-percentage", "-d", str(target), str(squashfs_path(ctx))],
                       on_line, timeout=7200)
        if not res.ok:
            raise InstallError("copie du système impossible : " + res.stdout[-400:])
        if upgrade:
            progress(76, "Restauration de vos jeux, applications et réglages")
            _restore_preserved(target, kept, run)

        if keep_data:
            progress(76, "Copie de vos jeux, sauvegardes et réglages")
            for rel in DATA_PATHS:
                src = ctx.paths.root / rel
                if src.is_dir():
                    dst = target / rel
                    dst.mkdir(parents=True, exist_ok=True)
                    run(["cp", "-a", f"{src}/.", str(dst)], timeout=7200)

        progress(80, "Configuration du démarrage")
        (target / "boot/efi").mkdir(parents=True, exist_ok=True)
        run(["mount", p_esp, str(target / "boot/efi")], timeout=60)
        for d in ("dev", "sys"):
            run(["mount", "--rbind", f"/{d}", str(target / d)], timeout=30)
            run(["mount", "--make-rslave", str(target / d)], timeout=30)
        run(["mount", "-t", "proc", "proc", str(target / "proc")], timeout=30)
        if Path("/run/udev").is_dir():
            (target / "run/udev").mkdir(parents=True, exist_ok=True)
            run(["mount", "--bind", "/run/udev", str(target / "run/udev")], timeout=30)

        root_uuid = run(["blkid", "-s", "UUID", "-o", "value", p_root], timeout=30).stdout.strip()
        esp_uuid = run(["blkid", "-s", "UUID", "-o", "value", p_esp], timeout=30).stdout.strip()
        if not root_uuid or not esp_uuid:
            raise InstallError("identifiants des partitions introuvables")
        _write_config(target, root_uuid, esp_uuid, disk, cand, keep_data, extra_cmdline)

        progress(84, "Retrait des composants Live")
        installed = chroot("dpkg-query", "-W", "-f", "${Package}\n", timeout=120).stdout.split()
        live_pkgs = [p for p in LIVE_PACKAGES if p in installed]
        if live_pkgs:
            chroot("dpkg", "--purge", *live_pkgs)
        progress(87, "Génération de l'initramfs")
        chroot("update-initramfs", "-u", "-k", "all")

        progress(92, "Installation de GRUB (UEFI et BIOS)")
        efi_args = ["grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi", "--uefi-secure-boot"]
        chroot(*efi_args, "--bootloader-id=debian", "--no-nvram")
        chroot(*efi_args, "--removable", "--no-nvram")      # EFI/BOOT/BOOTX64.EFI fallback path
        chroot("grub-install", "--target=i386-pc", disk)
        chroot("grub-mkconfig", "-o", "/boot/grub/grub.cfg")
        progress(95, "Vérification de l'installation")
        missing = verify(target)
        if missing:
            raise InstallError("installation incomplète, le disque ne démarrerait pas (manque : "
                               + ", ".join(missing) + "). Relancez l'installation.")
        if efi_boot:
            _remove_old_boot_entries(ctx)
            # Boot entry in the firmware; non-fatal: the fallback path above boots anyway.
            r.run(["efibootmgr", "-q", "-c", "-d", disk, "-p", "2", "-L", "NEXORA OS",
                   "-l", "\\EFI\\debian\\shimx64.efi"], timeout=30)

        progress(97, "Finalisation")
        r.run(["sync"], timeout=600)
    finally:
        r.run(["umount", "-R", str(target)], timeout=300)
        try:
            target.rmdir()
        except OSError:
            pass
        lock.unlink(missing_ok=True)
        try:
            disks.guard(ctx)                   # back to read-only for the rest of the Live session
        except disks.DiskError:
            pass
    progress(100, ("Mise à jour terminée" if upgrade else "Installation terminée") + " : retirez la clé USB puis redémarrez")
    return {"disk": disk, "root": p_root, "efi": p_esp, "keep_data": keep_data, "upgrade": upgrade, "reboot_required": True}


def _fresh_layout(ctx, disk, cand, target, p_esp, p_root, run, progress) -> None:
    """Wipe the disk, create the GPT layout, format and mount the new root."""
    r = ctx.runner
    progress(2, "Préparation du disque")
    old_parts = [p["path"] for p in cand["partitions"]]
    for p in cand["partitions"]:
        if "[SWAP]" in (p.get("mountpoints") or []):
            run(["swapoff", p["path"]], timeout=120)     # e.g. a Linux swap partition activated at boot
    for dev in [disk, *old_parts]:
        r.run(["blockdev", "--setrw", dev], timeout=10)
    run(["wipefs", "-a", *old_parts, disk], timeout=120)

    progress(5, "Création des partitions (GPT)")
    run(["sfdisk", "-q", "--wipe", "always", "--wipe-partitions", "always", disk], input=LAYOUT, timeout=120)
    r.run(["partx", "-u", disk], timeout=30)
    r.run(["udevadm", "settle"], timeout=60)
    _wait_for(ctx, [partition_path(disk, 1), p_esp, p_root])
    for dev in (partition_path(disk, 1), p_esp, p_root):
        r.run(["blockdev", "--setrw", dev], timeout=10)

    progress(8, "Formatage")
    run(["mkfs.vfat", "-F", "32", "-n", ESP_LABEL, p_esp], timeout=300)
    run(["mkfs.ext4", "-F", "-q", "-L", ROOT_LABEL, p_root], timeout=1800)
    run(["mount", p_root, str(target)], timeout=60)


def _upgrade_in_place(ctx, disk, cand, target, p_root, run, progress) -> list[str]:
    """Mount the existing root, set the user's data aside on the same filesystem, remove the old system."""
    r = ctx.runner
    progress(2, "Vérification de l'installation existante")
    for dev in [disk, *[p["path"] for p in cand["partitions"]]]:
        r.run(["blockdev", "--setrw", dev], timeout=10)
    res = r.run(["e2fsck", "-p", p_root], timeout=1800)
    if res.returncode not in (0, 1):           # 1 = errors corrected
        raise InstallError("le système de fichiers de l'installation existante est endommagé : "
                           "faites une installation complète (vos données seraient perdues) ou demandez de l'aide")
    run(["mount", p_root, str(target)], timeout=60)
    run(["findmnt", "-n", "--mountpoint", str(target)], timeout=30)    # never clean a directory that is not the disk
    if not (target / "etc/nexora").is_dir():
        raise InstallError("ce disque ne contient pas d'installation NEXORA lisible")
    progress(5, "Mise de côté de vos données")
    keep = target / KEEP_DIR
    kept = []
    for rel in PRESERVE_PATHS:
        if os.path.lexists(target / rel):
            run(["mkdir", "-p", str((keep / rel).parent)], timeout=30)
            run(["mv", "-T", str(target / rel), str(keep / rel)], timeout=120)
            kept.append(rel)
    progress(8, "Retrait de l'ancien système")
    run(["find", str(target), "-mindepth", "1", "-maxdepth", "1", "!", "-name", KEEP_DIR, "!", "-name", "lost+found",
         "-exec", "rm", "-rf", "--one-file-system", "{}", "+"], timeout=1800)
    return kept


def _restore_preserved(target: Path, kept: list[str], run) -> None:
    keep = target / KEEP_DIR
    for rel in kept:
        run(["rm", "-rf", "--one-file-system", str(target / rel)], timeout=600)   # the fresh image's version
        run(["mkdir", "-p", str((target / rel).parent)], timeout=30)
        run(["mv", "-T", str(keep / rel), str(target / rel)], timeout=120)
    run(["rm", "-rf", "--one-file-system", str(keep)], timeout=600)


def _write_config(target: Path, root_uuid: str, esp_uuid: str, disk: str, cand: dict,
                  keep_data: bool, extra_cmdline: str) -> None:
    (target / "etc").mkdir(parents=True, exist_ok=True)
    (target / "etc/fstab").write_text(
        "# NEXORA OS (installé sur disque)\n"
        f"UUID={root_uuid} / ext4 noatime,errors=remount-ro 0 1\n"
        f"UUID={esp_uuid} /boot/efi vfat umask=0077 0 1\n")
    etc_nexora = target / "etc/nexora"
    etc_nexora.mkdir(parents=True, exist_ok=True)
    (etc_nexora / "installed").write_text(json.dumps({
        "installed_at": int(time.time()), "disk_model": cand.get("model"), "disk_size": cand.get("size"),
        "root_uuid": root_uuid, "data_copied": keep_data}, indent=1) + "\n")
    default = target / "etc/default/grub"
    if not default.exists() and (target / "usr/share/grub/default/grub").exists():
        default.parent.mkdir(parents=True, exist_ok=True)
        default.write_text((target / "usr/share/grub/default/grub").read_text())
    grub_d = target / "etc/default/grub.d"
    grub_d.mkdir(parents=True, exist_ok=True)
    cmdline = " ".join(x for x in ("quiet splash loglevel=3", extra_cmdline) if x)
    (grub_d / "nexora.cfg").write_text(
        'GRUB_DISTRIBUTOR="NEXORA OS"\n'
        "GRUB_TIMEOUT=3\n"
        f'GRUB_CMDLINE_LINUX_DEFAULT="{cmdline}"\n'
        "GRUB_DISABLE_OS_PROBER=true\n")
    entry = target / "etc/grub.d/41_nexora_safe_graphics"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(SAFE_GRAPHICS_ENTRY.format(uuid=root_uuid))
    os.chmod(entry, 0o755)  # noqa: S103 - grub.d scripts must be executable
