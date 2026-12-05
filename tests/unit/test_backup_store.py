import json
import tarfile

import pytest

from nexora.backup import manager as backup
from nexora.runner import Result
from nexora.store import operations
from nexora.store.catalog import Catalog
from tests.conftest import REPO


def _seed(root):
    (root / "etc/nexora").mkdir(parents=True)
    (root / "etc/nexora/settings.json").write_text('{"hostname": "salon"}')
    saves = root / "home/player/Games/saves"
    saves.mkdir(parents=True)
    (saves / "zelda.srm").write_bytes(b"\x01" * 1000)
    (root / "etc/NetworkManager/system-connections").mkdir(parents=True)
    (root / "etc/NetworkManager/system-connections/home.nmconnection").write_text("[wifi]\n")


def test_backup_create_verify_restore(ctx, root):
    _seed(root)
    m = backup.create(ctx, "manual", store_state=["moonlight"])
    assert m["valid"] and m["file_count"] >= 3 and len(m["sha256"]) == 64
    assert backup.verify(ctx, m["id"])["valid"]
    (root / "home/player/Games/saves/zelda.srm").write_bytes(b"corrupted")
    (root / "etc/nexora/settings.json").write_text("{}")
    res = backup.restore(ctx, m["id"])
    assert (root / "home/player/Games/saves/zelda.srm").read_bytes() == b"\x01" * 1000
    assert json.loads((root / "etc/nexora/settings.json").read_text())["hostname"] == "salon"
    assert res["store_apps"] == ["moonlight"] and res["safety_backup"]


def test_corrupted_backup_is_detected_and_not_restored(ctx, root):
    _seed(root)
    m = backup.create(ctx)
    archive = ctx.paths.backups / m["id"] / "archive.tar.gz"
    data = bytearray(archive.read_bytes())
    data[len(data) // 2] ^= 0xFF
    archive.write_bytes(bytes(data))
    v = backup.verify(ctx, m["id"])
    assert not v["valid"] and "SHA-256" in v["problems"][0]
    with pytest.raises(backup.BackupError):
        backup.restore(ctx, m["id"])


def test_restore_blocks_path_traversal(ctx, root, tmp_path):
    _seed(root)
    m = backup.create(ctx)
    d = ctx.paths.backups / m["id"]
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        f = tmp_path / "x"
        f.write_text("pwned")
        tar.add(f, arcname="../../outside.txt")
        tar.add(f, arcname="etc/shadow")
    (d / "archive.tar.gz").write_bytes(evil.read_bytes())
    manifest = json.loads((d / "manifest.json").read_text())
    manifest["sha256"] = backup._sha256(d / "archive.tar.gz")
    manifest["files"] = []
    (d / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(backup.BackupError):
        backup.restore(ctx, m["id"])
    assert not (root.parent / "outside.txt").exists()
    assert not (root / "etc/shadow").exists()


def test_retention_never_deletes_newest_valid(ctx, root, monkeypatch):
    _seed(root)
    ids = []
    for i in range(4):
        monkeypatch.setattr(backup, "_new_id", lambda i=i: f"2026010{i}-000000-001")
        ids.append(backup.create(ctx, "auto")["id"])
    removed = backup.prune(ctx, keep=1)
    assert ids[0] in removed
    with pytest.raises(backup.BackupError):
        backup.delete(ctx, ids[-1])


def test_retention_keeps_newest_valid_even_when_old(ctx, root, monkeypatch):
    _seed(root)
    for i in range(3):
        monkeypatch.setattr(backup, "_new_id", lambda i=i: f"2026010{i}-000000-001")
        backup.create(ctx, "auto")
    for bid in ("20260102-000000-001", "20260101-000000-001"):
        mf = ctx.paths.backups / bid / "manifest.json"
        m = json.loads(mf.read_text())
        m["valid"] = False
        mf.write_text(json.dumps(m))
    removed = backup.prune(ctx, keep=1)
    assert "20260100-000000-001" not in removed  # the only valid backup survives


def test_export_requires_media_target(ctx, root):
    _seed(root)
    m = backup.create(ctx)
    with pytest.raises(backup.BackupError):
        backup.export(ctx, m["id"], "/etc")
    usb = root / "media/nexora/BACKUP"
    usb.mkdir(parents=True)
    out = backup.export(ctx, m["id"], str(usb))
    assert (usb / "NEXORA-backups" / m["id"] / "archive.tar.gz").exists() and out


# --- store ---------------------------------------------------------------------------
@pytest.fixture
def catalog():
    return Catalog(REPO / "store/catalog")


def test_installed_state_from_real_queries(ctx, catalog):
    st = operations.installed_state(ctx, catalog)
    assert st["retroarch"]["installed"] and st["core-nestopia"]["installed"]
    assert not st["core-snes9x"]["installed"] and st["flathub"]["installed"]


def test_install_resolves_dependencies_and_streams_progress(ctx, runner, catalog):
    runner.on(["apt-get", "install"], "dlstatus:1:50:Téléchargement\npmstatus:libretro-snes9x:100:Installé\n")
    progress = []
    res = operations.apply(ctx, catalog, "core-snes9x", "install", lambda p, m: progress.append(p))
    assert res["installed"] == ["core-snes9x"]  # retroarch already installed
    install = next(c for c in runner.calls if c[:2] == ["apt-get", "install"])
    assert install[-1] == "libretro-snes9x" and "--no-install-recommends" in install
    assert progress == sorted(progress) and progress[-1] == 100


def test_flatpak_install_uses_flathub_only(ctx, runner, catalog):
    operations.apply(ctx, catalog, "moonlight", "install", lambda p, m: None)
    assert runner.called("flatpak", "install", "--system", "-y", "--noninteractive", "flathub", "com.moonlight_stream.Moonlight")


def test_remove_protected_and_dependents(ctx, catalog):
    with pytest.raises(operations.StoreError):
        operations.apply(ctx, catalog, "retroarch", "remove", lambda p, m: None)
    with pytest.raises(operations.StoreError):
        operations.apply(ctx, catalog, "core-snes9x", "remove", lambda p, m: None)  # not installed


def test_failed_install_reported(ctx, runner, catalog):
    runner.on(["apt-get", "install"], Result(100, "E: Unable to locate package", ""))
    with pytest.raises(Exception) as e:
        operations.apply(ctx, catalog, "htop", "install", lambda p, m: None)
    assert "apt" in str(e.value)


def test_bad_signature_aborts(ctx, runner, catalog, root):
    runner.on(["apt-get", "update"], "W: GPG error: http://deb.debian.org NO_PUBKEY 1234\n")
    with pytest.raises(Exception) as e:
        operations.apply(ctx, catalog, "htop", "install", lambda p, m: None)
    assert "vérification" in str(e.value)
    assert not runner.called("apt-get", "install")


def test_prune_never_deletes_manual_backups(ctx, root, monkeypatch):
    _seed(root)
    monkeypatch.setattr(backup, "_new_id", lambda: "20260100-000000-001")
    manual = backup.create(ctx, "manual")["id"]
    for i in range(1, 5):
        monkeypatch.setattr(backup, "_new_id", lambda i=i: f"2026010{i}-000000-001")
        backup.create(ctx, "auto")
    removed = backup.prune(ctx, keep=2)
    assert manual not in removed and set(removed) == {"20260101-000000-001", "20260102-000000-001"}


def test_auto_backup_skipped_when_nothing_changed(ctx, root, monkeypatch):
    import os
    import time
    _seed(root)
    assert not backup.unchanged_since_last_auto(ctx)          # no automatic backup yet
    m = backup.create(ctx, "auto")
    past = m["created"] - 60
    for dirpath, _d, files in os.walk(root):
        for f in files:
            os.utime(os.path.join(dirpath, f), (past, past))
    assert backup.unchanged_since_last_auto(ctx)
    save = root / "home/player/Games/saves/new.srm"
    save.parent.mkdir(parents=True, exist_ok=True)
    save.write_bytes(b"x")
    os.utime(save, (time.time() + 5, time.time() + 5))
    assert not backup.unchanged_since_last_auto(ctx)
