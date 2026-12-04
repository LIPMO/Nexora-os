import json

import pytest

from nexora.runner import Result
from nexora.system import disks, persistence, services


def test_classify_boot_internal_external(ctx):
    d = {x["path"]: x for x in disks.classify(ctx)}
    assert d["/dev/sda"]["role"] == "boot"
    assert d["/dev/nvme0n1"]["role"] == "internal"
    assert d["/dev/sdb"]["role"] == "external"
    assert d["/dev/nvme0n1"]["protected"] is False  # not read-only yet


def test_diskguard_sets_only_internal_disks_readonly(ctx, runner):
    report = disks.guard(ctx)
    assert report["skipped_boot"] == "/dev/sda"
    assert set(report["protected"]) == {"/dev/nvme0n1", "/dev/nvme0n1p1"}
    setro = [c[2] for c in runner.calls if c[:2] == ["blockdev", "--setro"]]
    assert "/dev/sda" not in setro and "/dev/sdb" not in setro and "/dev/sda1" not in setro


def test_internal_disk_mount_is_read_only(ctx, runner):
    target = disks.mount_partition(ctx, "/dev/nvme0n1p1")
    mount = next(c for c in runner.calls if c[0] == "mount")
    assert mount[2].split(",")[0] == "ro" and target.endswith("/media/nexora/Windows")
    with pytest.raises(disks.DiskError):
        disks.mount_partition(ctx, "/dev/nvme0n1p1", writable=True)
    with pytest.raises(disks.DiskError):
        disks.mount_partition(ctx, "/dev/sda1")  # the boot medium is never touched


def test_external_usb_can_be_mounted_writable(ctx, runner):
    disks.mount_partition(ctx, "/dev/sdb1", writable=True)
    mount = [c for c in runner.calls if c[0] == "mount"][-1]
    assert "rw" in mount[2] and "noexec" in mount[2]


def test_mount_rejects_bad_device(ctx):
    with pytest.raises(disks.DiskError):
        disks.mount_partition(ctx, "/dev/../etc/passwd")


def test_persistence_plan_uses_free_space_after_iso(ctx):
    plan = persistence.plan_partition(ctx, "/dev/sda")
    assert plan["start"] == 4194304 + 8192  # aligned on 2048 after the EFI partition
    assert plan["number"] == 3 and plan["size_bytes"] > 25 * 1024**3


def test_persistence_status_offers_creation(ctx):
    st = persistence.status(ctx)
    assert st["boot_disk"] == "/dev/sda" and st["can_create"] and not st["active"]


def test_persistence_refuses_non_usb_boot(ctx, runner):
    lsblk = json.loads(runner._match(["lsblk"], None).stdout)
    lsblk["blockdevices"][0]["tran"] = "sata"
    lsblk["blockdevices"][0]["rm"] = False
    runner.on(["lsblk"], json.dumps(lsblk))
    with pytest.raises(persistence.PersistenceError):
        persistence.plan_partition(ctx, "/dev/sda")


def test_persistence_setup_runs_expected_commands(ctx, runner, tmp_path, monkeypatch):
    monkeypatch.setattr(persistence.tempfile, "mkdtemp", lambda prefix: str(tmp_path))
    res = persistence.setup(ctx)
    assert res["device"] == "/dev/sda3" and res["reboot_required"]
    sf = next(i for i, c in enumerate(runner.calls) if c[:2] == ["sfdisk", "--append"])
    assert "type=83" in runner.inputs[sf]
    assert runner.called("mkfs.ext4", "-F", "-L", "nexora-data")
    assert (tmp_path / "persistence.conf").read_text() == "/ union\n"


def test_persistence_existing_partition_detected(ctx, runner):
    lsblk = json.loads(runner._match(["lsblk"], None).stdout)
    lsblk["blockdevices"][0]["children"].append({"name": "sda3", "kname": "sda3", "path": "/dev/sda3", "type": "part",
        "size": 20 * 1024**3, "rm": True, "ro": False, "tran": None, "model": None, "label": "nexora-data",
        "fstype": "ext4", "mountpoints": ["/run/live/persistence/sda3"], "pkname": "sda", "hotplug": True, "uuid": None})
    runner.on(["lsblk"], json.dumps(lsblk))
    st = persistence.status(ctx)
    assert st["active"] and st["device"] == "/dev/sda3" and st["state"] == "clean" and st["free"] == 400 * 4096
    with pytest.raises(persistence.PersistenceError):
        persistence.setup(ctx)


def test_services_allowlist(ctx):
    with pytest.raises(services.ServiceError):
        services.set_enabled(ctx, "sshd-evil.service", True)
    with pytest.raises(services.ServiceError):
        services.set_enabled(ctx, "nexora-api.service", False)  # essential
    assert services.status(ctx, "ssh.service")["active"]


def test_journal_parsing_and_allowlist(ctx, runner):
    runner.on(["journalctl"], json.dumps({"__REALTIME_TIMESTAMP": "1700000000000000", "_SYSTEMD_UNIT": "ssh.service",
                                          "PRIORITY": "4", "MESSAGE": "Failed password"}) + "\n")
    entries = services.journal(ctx, "ssh.service", 10)
    assert entries[0]["message"] == "Failed password" and entries[0]["priority"] == 4
    with pytest.raises(services.ServiceError):
        services.journal(ctx, "../../etc", 10)


def test_power_syncs_first(ctx, runner):
    services.power(ctx, "reboot")
    assert runner.calls[-2] == ["sync"] and runner.calls[-1] == ["systemctl", "reboot"]
    with pytest.raises(services.ServiceError):
        services.power(ctx, "format")


def test_power_failure_reported(ctx, runner):
    runner.on(["systemctl", "poweroff"], Result(1, "", "denied"))
    with pytest.raises(services.ServiceError):
        services.power(ctx, "poweroff")
