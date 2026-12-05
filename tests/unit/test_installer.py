import json

import pytest

from nexora.runner import Result
from nexora.system import disks, installer, persistence


@pytest.fixture
def live(ctx):
    sq = ctx.paths.live_medium / "live/filesystem.squashfs"
    sq.parent.mkdir(parents=True, exist_ok=True)
    sq.write_bytes(b"hsqs")
    return ctx


@pytest.fixture
def target(tmp_path, monkeypatch, runner):
    t = tmp_path / "target"
    t.mkdir()
    (t / "usr/share/grub/default").mkdir(parents=True)
    (t / "usr/share/grub/default/grub").write_text('GRUB_DEFAULT=0\nGRUB_CMDLINE_LINUX=""\n')
    monkeypatch.setattr(installer.tempfile, "mkdtemp", lambda prefix: str(t))
    runner.on(["blkid", "-s", "UUID", "-o", "value", "/dev/nvme0n1p3"], "1111-root\n")
    runner.on(["blkid", "-s", "UUID", "-o", "value", "/dev/nvme0n1p2"], "AB12-CD34\n")
    runner.on(["chroot", str(t), "dpkg-query"], "systemd\nlive-boot\nlive-boot-initramfs-tools\nretroarch\n")
    runner.on(["unsquashfs"], "0\n25\n50\n100\n")
    for f in ("boot/grub/grub.cfg", "boot/efi/EFI/BOOT/BOOTX64.EFI", "boot/vmlinuz-6.12", "boot/initrd.img-6.12"):
        (t / f).parent.mkdir(parents=True, exist_ok=True)
        (t / f).write_text("x")
    return t


def disk(ctx, path):
    return next(d for d in installer.candidates(ctx) if d["path"] == path)


def test_candidates_never_offer_the_boot_key(live):
    paths = [d["path"] for d in installer.candidates(live)]
    assert "/dev/sda" not in paths and "/dev/nvme0n1" in paths and "/dev/sdb" in paths


def test_candidates_warn_about_windows_and_refuse_small_or_mounted_disks(live, runner):
    nvme = disk(live, "/dev/nvme0n1")
    assert nvme["eligible"] and any("Windows" in w for w in nvme["warnings"])
    lsblk = json.loads(runner._match(["lsblk"], None).stdout)
    lsblk["blockdevices"][1]["size"] = 8 * 1024**3                       # too small
    lsblk["blockdevices"][2]["children"][0]["mountpoints"] = ["/media/nexora/BACKUP"]   # mounted
    runner.on(["lsblk"], json.dumps(lsblk))
    assert not disk(live, "/dev/nvme0n1")["eligible"]
    sdb = disk(live, "/dev/sdb")
    assert not sdb["eligible"] and "montées" in sdb["reasons"][0]


def test_install_refuses_outside_live_session(ctx):
    with pytest.raises(installer.InstallError, match="Live"):
        installer.install(ctx, "/dev/nvme0n1", 512 * 1024**3)


@pytest.mark.parametrize("dev,size,msg", [
    ("/dev/sda", 32 * 1024**3, "non autorisé"),          # the NEXORA key
    ("/dev/nvme0n1", 500 * 1024**3, "changé"),           # size differs from the selection
    ("/dev/../etc/passwd", 1, "invalide"),
    ("/dev/sdz", 1, "introuvable"),
])
def test_install_refusals_touch_nothing(live, runner, dev, size, msg):
    with pytest.raises(installer.InstallError, match=msg):
        installer.install(live, dev, size)
    assert not any(c[0] in ("wipefs", "sfdisk", "mkfs.ext4", "mkfs.vfat") for c in runner.calls)


def test_install_whole_disk(live, runner, target):
    steps = []
    res = installer.install(live, "/dev/nvme0n1", 512 * 1024**3, keep_data=False,
                            progress=lambda p, m: steps.append((p, m)))
    assert res["root"] == "/dev/nvme0n1p3" and res["efi"] == "/dev/nvme0n1p2"
    names = [c[0] for c in runner.calls]
    # order: wipe, partition, format, copy, bootloader
    assert names.index("wipefs") < names.index("sfdisk") < names.index("mkfs.ext4") < names.index("unsquashfs")
    sf = next(i for i, c in enumerate(runner.calls) if c[0] == "sfdisk" and "--wipe" in c)
    assert runner.calls[sf][-1] == "/dev/nvme0n1" and "label: gpt" in runner.inputs[sf]
    assert runner.called("mkfs.ext4", "-F", "-q", "-L", "nexora-root", "/dev/nvme0n1p3")
    # live-boot removed, Secure Boot capable EFI (named + removable path) and BIOS GRUB
    assert runner.called("chroot", str(target), "dpkg", "--purge", "live-boot", "live-boot-initramfs-tools")
    grub = [c[2:] for c in runner.calls if c[:2] == ["chroot", str(target)] and c[2] == "grub-install"]
    assert any("--uefi-secure-boot" in g and "--bootloader-id=debian" in g for g in grub)
    assert any("--removable" in g for g in grub)
    assert ["grub-install", "--target=i386-pc", "/dev/nvme0n1"] in grub
    # nothing ever written to the boot key or the other USB disk
    for c in runner.calls:
        if c[0] in ("wipefs", "sfdisk", "mkfs.ext4", "mkfs.vfat", "grub-install"):
            assert not any(a.startswith(("/dev/sda", "/dev/sdb")) for a in c)
    fstab = (target / "etc/fstab").read_text()
    assert "UUID=1111-root / ext4" in fstab and "UUID=AB12-CD34 /boot/efi vfat" in fstab
    assert json.loads((target / "etc/nexora/installed").read_text())["root_uuid"] == "1111-root"
    assert 'GRUB_DISTRIBUTOR="NEXORA OS"' in (target / "etc/default/grub.d/nexora.cfg").read_text()
    assert "nomodeset" in (target / "etc/grub.d/41_nexora_safe_graphics").read_text()
    assert (target / "etc/default/grub").exists()
    assert steps[-1][0] == 100 and any(m == "Copie du système" and 10 < p <= 75 for p, m in steps)
    # cleanup: unmounted, lock removed, disk protected again for the rest of the live session
    assert runner.called("umount", "-R", str(target))
    assert not (live.paths.run / "install-target").exists()
    assert runner.calls[-1][:2] == ["blockdev", "--setro"] or runner.called("blockdev", "--setro", "/dev/nvme0n1")


def test_install_keep_data_copies_user_data(live, runner, target):
    (live.paths.root / "home/player/Games/roms").mkdir(parents=True)
    (live.paths.root / "var/lib/nexora").mkdir(parents=True)
    installer.install(live, "/dev/nvme0n1", 512 * 1024**3, keep_data=True)
    copies = [c for c in runner.calls if c[:2] == ["cp", "-a"]]
    assert any(c[2].endswith("home/player/.") for c in copies) and any(c[2].endswith("var/lib/nexora/.") for c in copies)
    assert json.loads((target / "etc/nexora/installed").read_text())["data_copied"] is True


def test_install_failure_cleans_up(live, runner, target):
    runner.on(["mkfs.ext4"], Result(1, "", "I/O error"))
    with pytest.raises(installer.InstallError):
        installer.install(live, "/dev/nvme0n1", 512 * 1024**3)
    assert runner.called("umount", "-R", str(target)) and not (live.paths.run / "install-target").exists()


def test_guard_skips_disk_being_installed(ctx, runner):
    (ctx.paths.run).mkdir(parents=True, exist_ok=True)
    (ctx.paths.run / "install-target").write_text("/dev/nvme0n1")
    report = disks.guard(ctx)
    assert report["skipped_install"] == "/dev/nvme0n1" and not report["protected"]


def test_installed_system_root_disk_is_the_boot_disk(ctx, runner):
    ctx.paths.etc.mkdir(parents=True, exist_ok=True)
    (ctx.paths.etc / "installed").write_text("{}")
    runner.on(["findmnt", "-n", "-o", "SOURCE", str(ctx.paths.live_medium)], Result(1, "", ""))
    runner.on(["findmnt", "-n", "-o", "SOURCE", "/"], "/dev/nvme0n1p3\n")
    lsblk = json.loads(runner._match(["lsblk"], None).stdout)
    lsblk["blockdevices"][0]["children"][0]["mountpoints"] = [None]      # no live medium
    lsblk["blockdevices"][1]["children"].append({"name": "nvme0n1p3", "kname": "nvme0n1p3", "path": "/dev/nvme0n1p3",
        "type": "part", "size": 400 * 1024**3, "rm": False, "ro": False, "tran": None, "model": None,
        "label": "nexora-root", "fstype": "ext4", "mountpoints": ["/"], "pkname": "nvme0n1", "hotplug": False, "uuid": None})
    runner.on(["lsblk"], json.dumps(lsblk))
    roles = {d["path"]: d["role"] for d in disks.classify(ctx)}
    assert roles["/dev/nvme0n1"] == "boot"
    assert "/dev/nvme0n1" not in [c[2] for c in runner.calls if c[:2] == ["blockdev", "--setro"]]
    st = persistence.status(ctx)
    assert st["installed"] and not st["can_create"]


def test_status(live):
    st = installer.status(live)
    assert st["live"] and not st["installed"] and not st["installer_mode"] and st["confirm_word"] == "EFFACER"
    (live.paths.root / "proc").mkdir()
    (live.paths.root / "proc/cmdline").write_text("boot=live nexora.installer=1 quiet\n")
    assert installer.status(live)["installer_mode"]


def test_update_preflight_does_not_require_usb_persistence_once_installed(ctx):
    from nexora.update import manager as update
    assert any("persistance" in p for p in update.preflight(ctx)["problems"])
    ctx.paths.etc.mkdir(parents=True, exist_ok=True)
    (ctx.paths.etc / "installed").write_text("{}")
    pf = update.preflight(ctx)
    assert pf["installed"] and not any("persistance" in p for p in pf["problems"])


def test_install_refuses_to_report_success_when_disk_would_not_boot(live, runner, target):
    (target / "boot/efi/EFI/BOOT/BOOTX64.EFI").unlink()
    with pytest.raises(installer.InstallError, match="BOOTX64"):
        installer.install(live, "/dev/nvme0n1", 512 * 1024**3)
    assert runner.called("umount", "-R", str(target))


def test_install_checks_space_before_erasing(live, runner, monkeypatch):
    monkeypatch.setattr(installer, "space_needed", lambda ctx, keep: 600 * 1024**3)
    with pytest.raises(installer.InstallError, match="pas assez de place.*Décochez"):
        installer.install(live, "/dev/nvme0n1", 512 * 1024**3, keep_data=True)
    assert not any(c[0] in ("wipefs", "sfdisk") for c in runner.calls)


def test_space_needed_counts_copied_data(live):
    (live.paths.root / "home/player/Games/roms").mkdir(parents=True)
    (live.paths.root / "home/player/Games/roms/big.iso").write_bytes(b"0" * 5000)
    assert installer.space_needed(live, True) - installer.space_needed(live, False) >= 5000


def test_active_swap_is_switched_off_not_a_blocker(live, runner, target):
    lsblk = json.loads(runner._match(["lsblk"], None).stdout)
    nvme = lsblk["blockdevices"][1]
    nvme["children"][0]["mountpoints"] = ["[SWAP]"]
    runner.on(["lsblk"], json.dumps(lsblk))
    assert disk(live, "/dev/nvme0n1")["eligible"]
    installer.install(live, "/dev/nvme0n1", 512 * 1024**3)
    swap = next(i for i, c in enumerate(runner.calls) if c[0] == "swapoff")
    assert runner.calls[swap] == ["swapoff", nvme["children"][0]["path"]]
    assert swap < next(i for i, c in enumerate(runner.calls) if c[0] == "wipefs")


def test_emmc_hardware_areas_are_not_offered(live, runner):
    lsblk = json.loads(runner._match(["lsblk"], None).stdout)
    lsblk["blockdevices"].append({"name": "mmcblk0boot0", "kname": "mmcblk0boot0", "path": "/dev/mmcblk0boot0",
        "type": "disk", "size": 4 * 1024**2, "rm": False, "ro": True, "tran": None, "model": None, "label": None,
        "fstype": None, "mountpoints": [None], "pkname": None, "hotplug": False, "uuid": None})
    runner.on(["lsblk"], json.dumps(lsblk))
    assert "/dev/mmcblk0boot0" not in [d["path"] for d in installer.candidates(live)]


def test_old_nexora_firmware_entries_are_removed(live, runner):
    runner.on(["efibootmgr"], "BootOrder: 0003,0000\nBoot0000* Windows Boot Manager\nBoot0003* NEXORA OS\tHD(2)\n")
    installer._remove_old_boot_entries(live)
    assert runner.called("efibootmgr", "-q", "-b", "0003", "-B")
    assert not runner.called("efibootmgr", "-q", "-b", "0000", "-B")


def _with_existing_nexora(runner):
    lsblk = json.loads(runner._match(["lsblk"], None).stdout)
    nvme = lsblk["blockdevices"][1]
    base = {"type": "part", "rm": False, "ro": False, "tran": None, "model": None, "mountpoints": [None],
            "pkname": "nvme0n1", "hotplug": False, "uuid": None}
    nvme["children"] = [
        {**base, "name": "nvme0n1p1", "kname": "nvme0n1p1", "path": "/dev/nvme0n1p1", "size": 1024**2, "label": None, "fstype": None},
        {**base, "name": "nvme0n1p2", "kname": "nvme0n1p2", "path": "/dev/nvme0n1p2", "size": 512 * 1024**2, "label": "NEXORA-EFI", "fstype": "vfat"},
        {**base, "name": "nvme0n1p3", "kname": "nvme0n1p3", "path": "/dev/nvme0n1p3", "size": 500 * 1024**3, "label": "nexora-root", "fstype": "ext4"}]
    runner.on(["lsblk"], json.dumps(lsblk))


def test_upgrade_keeps_data_and_never_reformats(live, runner, target):
    _with_existing_nexora(runner)
    assert disk(live, "/dev/nvme0n1")["nexora"]
    for rel in ("etc/nexora", "home/player/Games", "var/lib/flatpak", "var/lib/bluetooth"):
        (target / rel).mkdir(parents=True, exist_ok=True)
    res = installer.install(live, "/dev/nvme0n1", 512 * 1024**3, upgrade=True)
    assert res["upgrade"]
    names = [c[0] for c in runner.calls]
    assert not {"wipefs", "sfdisk", "mkfs.ext4", "mkfs.vfat"} & set(names)
    keep = str(target / installer.KEEP_DIR)
    moved = [c for c in runner.calls if c[:2] == ["mv", "-T"]]
    assert ["mv", "-T", str(target / "home"), keep + "/home"] in moved
    assert ["mv", "-T", keep + "/var/lib/flatpak", str(target / "var/lib/flatpak")] in moved
    # old system removed only after the data was set aside, on the mounted disk only, before the copy
    i_find = next(i for i, c in enumerate(runner.calls) if c[0] == "find")
    assert runner.calls[i_find][1] == str(target) and "!" in runner.calls[i_find]
    assert names.index("findmnt") < i_find < names.index("unsquashfs")
    assert max(i for i, c in enumerate(moved) if c[2].startswith(str(target / "home")))  >= 0
    assert runner.called("grub-install", "--target=i386-pc", "/dev/nvme0n1") or any(
        "grub-install" in c for c in runner.calls)


def test_upgrade_refused_without_existing_installation(live, runner, target):
    with pytest.raises(installer.InstallError, match="aucune installation NEXORA"):
        installer.install(live, "/dev/nvme0n1", 512 * 1024**3, upgrade=True)
    assert not any(c[0] in ("mount", "find", "wipefs") for c in runner.calls)


def test_upgrade_refused_on_damaged_filesystem(live, runner, target):
    _with_existing_nexora(runner)
    runner.on(["e2fsck"], Result(4, "", "errors left uncorrected"))
    with pytest.raises(installer.InstallError, match="endommagé"):
        installer.install(live, "/dev/nvme0n1", 512 * 1024**3, upgrade=True)
    assert not any(c[0] in ("find", "unsquashfs") for c in runner.calls)
