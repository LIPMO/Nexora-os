"""Backup manager (runs as root inside the helper).

Layout: ``/var/lib/nexora/backups/<id>/{archive.tar.gz,manifest.json}``.
The manifest records the archive SHA-256 and the per-file list; every
restore verifies it first. Retention never deletes the newest valid backup.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
import time
from pathlib import Path

from .. import __version__
from ..config import atomic_write
from ..context import Context

# Section -> paths relative to the root filesystem.
SECTIONS: dict[str, list[str]] = {
    "config": ["etc/nexora"],
    "profiles": ["home/player/.config/nexora", "home/player/Pictures/Wallpapers"],
    "games": ["home/player/Games/saves", "home/player/Games/states", "home/player/.config/retroarch"],
    "network": ["etc/NetworkManager/system-connections"],
    "controllers": ["home/player/.config/retroarch/autoconfig"],
    "store": [],          # generated manifest of installed catalog apps
    "roms": ["home/player/Games/roms", "home/player/Games/bios"],
}
DEFAULT_SECTIONS = ["config", "profiles", "games", "network", "controllers", "store"]
KINDS = ("manual", "auto", "pre-update", "pre-restore")
EXCLUDE_NAMES = {".cache", "Cache", "GPUCache", "Code Cache", "cloud"}


class BackupError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _new_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid() % 1000:03d}"


def _iter_files(base: Path, rel: str):
    p = base / rel
    if p.is_file() and not p.is_symlink():
        yield p
    elif p.is_dir():
        for root, dirs, files in os.walk(p):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES]
            for f in files:
                fp = Path(root) / f
                if fp.is_file() and not fp.is_symlink() and not f.endswith((".part", "-wal", "-shm")):
                    yield fp


def list_backups(ctx: Context) -> list[dict]:
    out = []
    base = ctx.paths.backups
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir(), reverse=True):
        mf = d / "manifest.json"
        if not mf.is_file():
            continue
        try:
            m = json.loads(mf.read_text())
        except json.JSONDecodeError:
            out.append({"id": d.name, "valid": False, "error": "manifeste illisible"})
            continue
        m.pop("files", None)
        m["archive_present"] = (d / "archive.tar.gz").is_file()
        out.append(m)
    return out


def create(ctx: Context, kind: str = "manual", sections: list[str] | None = None,
           store_state: list[str] | None = None, progress=lambda p, m: None, label: str = "") -> dict:
    if kind not in KINDS:
        raise BackupError("type de sauvegarde invalide")
    sections = sections or list(DEFAULT_SECTIONS)
    unknown = set(sections) - set(SECTIONS)
    if unknown:
        raise BackupError(f"sections inconnues: {', '.join(sorted(unknown))}")
    root = ctx.paths.root
    ctx.paths.backups.mkdir(parents=True, exist_ok=True)
    os.chmod(ctx.paths.backups, 0o700)
    bid = _new_id()
    while (ctx.paths.backups / bid).exists():
        time.sleep(1)
        bid = _new_id()
    tmpdir = Path(tempfile.mkdtemp(prefix=f".{bid}.", dir=ctx.paths.backups))
    archive = tmpdir / "archive.tar.gz"
    files: list[dict] = []
    progress(5, "Préparation")
    # Free-space check: estimated size x1.1 must fit.
    candidates = {fp for s in sections for rel in SECTIONS[s] for fp in _iter_files(root, rel)}
    est = sum(f.stat().st_size for f in candidates)
    if shutil.disk_usage(ctx.paths.backups).free < est * 1.1 + 50 * 1024**2:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise BackupError("espace disque insuffisant pour la sauvegarde")
    try:
        with tarfile.open(archive, "w:gz", compresslevel=1) as tar:
            done = 0
            for fp in sorted(candidates):
                rel = str(fp.relative_to(root))
                if fp == ctx.paths.db_file:
                    continue  # consistent snapshot added below
                tar.add(fp, arcname=rel, recursive=False)
                files.append({"path": rel, "size": fp.stat().st_size})
                done += 1
                if done % 50 == 0:
                    progress(5 + int(80 * done / max(1, len(candidates))), f"{done} fichiers")
            if "config" in sections and ctx.paths.db_file.exists():
                snap = tmpdir / "nexora.db"
                src = sqlite3.connect(str(ctx.paths.db_file))
                dst = sqlite3.connect(str(snap))
                with dst:
                    src.backup(dst)
                src.close()
                dst.close()
                rel = str(ctx.paths.db_file.relative_to(root))
                tar.add(snap, arcname=rel, recursive=False)
                files.append({"path": rel, "size": snap.stat().st_size})
                snap.unlink()
            if "store" in sections:
                data = json.dumps({"apps": sorted(store_state or [])}, indent=1).encode()
                info = tarfile.TarInfo("nexora-store-state.json")
                info.size = len(data)
                info.mtime = int(time.time())
                tar.addfile(info, io.BytesIO(data))
                files.append({"path": "nexora-store-state.json", "size": len(data)})
        progress(90, "Vérification")
        with archive.open("rb") as f:
            os.fsync(f.fileno())
        manifest = {"id": bid, "created": time.time(), "kind": kind, "label": label[:80],
                    "sections": sections, "version": __version__, "file_count": len(files),
                    "size": archive.stat().st_size, "sha256": _sha256(archive), "valid": True, "files": files}
        atomic_write(tmpdir / "manifest.json", json.dumps(manifest, indent=1).encode(), mode=0o600)
        os.chmod(archive, 0o600)
        final = ctx.paths.backups / bid
        os.replace(tmpdir, final)
        os.chmod(final, 0o700)
    except BaseException:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    progress(100, "Sauvegarde terminée")
    manifest.pop("files")
    return manifest


def _load(ctx: Context, bid: str) -> tuple[Path, dict]:
    if not bid or "/" in bid or bid.startswith("."):
        raise BackupError("identifiant invalide")
    d = ctx.paths.backups / bid
    mf = d / "manifest.json"
    if not mf.is_file():
        raise BackupError("sauvegarde introuvable")
    return d, json.loads(mf.read_text())


def verify(ctx: Context, bid: str) -> dict:
    d, m = _load(ctx, bid)
    archive = d / "archive.tar.gz"
    problems = []
    if not archive.is_file():
        problems.append("archive absente")
    else:
        if _sha256(archive) != m.get("sha256"):
            problems.append("empreinte SHA-256 différente : archive corrompue")
        else:
            try:
                with tarfile.open(archive, "r:gz") as tar:
                    names = set(tar.getnames())
                expected = {f["path"] for f in m.get("files", [])}
                if expected - names:
                    problems.append(f"{len(expected - names)} fichier(s) manquant(s) dans l'archive")
            except (tarfile.TarError, OSError, EOFError) as e:
                problems.append(f"archive illisible: {e}")
    return {"id": bid, "valid": not problems, "problems": problems}


def _member_filter(root: Path, allowed_prefixes: list[str]):
    def flt(member: tarfile.TarInfo, dest: str):
        member = tarfile.tar_filter(member, dest)   # blocks absolute paths, '..', setuid bits
        if member.isdev() or member.issym() or member.islnk():
            return None
        name = member.name
        if name == "nexora-store-state.json":
            return None
        if not any(name == p or name.startswith(p + "/") for p in allowed_prefixes):
            return None
        return member
    return flt


def restore(ctx: Context, bid: str, sections: list[str] | None = None, progress=lambda p, m: None) -> dict:
    v = verify(ctx, bid)
    if not v["valid"]:
        raise BackupError("sauvegarde invalide : " + "; ".join(v["problems"]))
    d, m = _load(ctx, bid)
    sections = sections or m["sections"]
    if set(sections) - set(m["sections"]):
        raise BackupError("section absente de cette sauvegarde")
    progress(10, "Sauvegarde de sécurité avant restauration")
    safety = create(ctx, "pre-restore", [s for s in sections if s not in ("roms", "store")] or ["config"])
    prefixes = [p for s in sections for p in SECTIONS[s]]
    progress(40, "Restauration")
    store_apps: list[str] = []
    with tarfile.open(d / "archive.tar.gz", "r:gz") as tar:
        # Validate every member before writing anything: no partial restore of a malicious archive.
        for member in tar.getmembers():
            try:
                tarfile.tar_filter(member, str(ctx.paths.root))
            except tarfile.FilterError as e:
                raise BackupError(f"archive refusée (contenu dangereux) : {e}") from e
        if "store" in sections:
            try:
                f = tar.extractfile("nexora-store-state.json")
                if f:
                    store_apps = json.loads(f.read()).get("apps", [])
            except KeyError:
                pass
        tar.extractall(path=ctx.paths.root, filter=  # noqa: S202 - members filtered below
                       _member_filter(ctx.paths.root, prefixes))
    os.sync()
    progress(100, "Restauration terminée")
    return {"restored": bid, "sections": sections, "safety_backup": safety["id"], "store_apps": store_apps}


def delete(ctx: Context, bid: str) -> None:
    d, _ = _load(ctx, bid)
    valid = [b for b in list_backups(ctx) if b.get("valid") and b.get("archive_present")]
    if valid and valid[0]["id"] == bid:
        raise BackupError("impossible de supprimer la dernière sauvegarde valide")
    shutil.rmtree(d)


SAFETY_KEEP = 3          # pre-update / pre-restore backups kept per kind


def prune(ctx: Context, keep: int) -> list[str]:
    """Delete old *automatic* backups beyond ``keep`` (and safety backups beyond 3 per kind).

    Manual backups are never deleted automatically, and the newest valid backup is always kept.
    """
    keep = max(1, keep)
    backups = list_backups(ctx)                       # newest first
    valid = [b for b in backups if b.get("valid") and b.get("archive_present")]
    newest_valid = valid[0]["id"] if valid else None
    limits = {"auto": keep, "pre-update": SAFETY_KEEP, "pre-restore": SAFETY_KEEP}
    seen: dict[str, int] = {}
    removed = []
    for b in backups:
        kind = b.get("kind", "auto")
        if kind not in limits:
            continue                                  # manual (or unreadable manifest): the user decides
        seen[kind] = seen.get(kind, 0) + 1
        if seen[kind] <= limits[kind] or b["id"] == newest_valid:
            continue
        shutil.rmtree(ctx.paths.backups / b["id"], ignore_errors=True)
        removed.append(b["id"])
    return removed


def unchanged_since_last_auto(ctx: Context, sections: list[str] | None = None) -> bool:
    """True when no backed-up file changed since the newest valid automatic backup."""
    sections = sections or list(DEFAULT_SECTIONS)
    last = next((b for b in list_backups(ctx) if b.get("kind") == "auto" and b.get("valid")
                 and b.get("archive_present") and sorted(b.get("sections", [])) == sorted(sections)), None)
    if not last:
        return False
    root = ctx.paths.root
    newest = 0.0
    for s in sections:
        for rel in SECTIONS[s]:
            for fp in _iter_files(root, rel):
                try:
                    newest = max(newest, fp.stat().st_mtime)
                except OSError:
                    continue
    for extra in (ctx.paths.db_file, Path(str(ctx.paths.db_file) + "-wal")):
        if "config" in sections and extra.exists():
            newest = max(newest, extra.stat().st_mtime)
    return newest < last["created"]


def export(ctx: Context, bid: str, target_dir: str) -> str:
    """Copy a backup to a mounted external USB drive (under /media/nexora)."""
    d, m = _load(ctx, bid)
    base = (ctx.paths.root / "media/nexora").resolve()
    target = Path(target_dir).resolve()
    if not target.is_relative_to(base) or target == base or not target.is_dir():
        raise BackupError("destination invalide : choisissez un support USB monté")
    dest = target / "NEXORA-backups" / bid
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("archive.tar.gz", "manifest.json"):
        shutil.copy2(d / name, dest / name)
    if _sha256(dest / "archive.tar.gz") != m["sha256"]:
        raise BackupError("copie corrompue sur le support de destination")
    os.sync()
    return str(dest)
