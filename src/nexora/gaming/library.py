"""Game library: user-supplied ROMs and BIOS (NEXORA ships no commercial game or BIOS)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from ..paths import Paths

COVER_EXT = (".png", ".jpg", ".jpeg", ".webp")
MAX_UPLOAD = 4 * 1024**3


class LibraryError(ValueError):
    pass


def load_systems(paths: Paths) -> dict:
    return json.loads((paths.gaming_dir / "systems.json").read_text("utf-8"))


def clean_title(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"[\(\[][^\)\]]*[\)\]]", "", stem)   # (USA) [!] (Rev 1)...
    stem = re.sub(r"[_]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" -.")
    # "Legend of Zelda, The" -> "The Legend of Zelda"
    m = re.match(r"^(.*?), (The|A|An|Le|La|Les)( - .*)?$", stem)
    if m:
        stem = f"{m.group(2)} {m.group(1)}{m.group(3) or ''}"
    return stem or filename


def game_id(system: str, rel: str) -> str:
    return hashlib.sha1(f"{system}/{rel}".encode(), usedforsecurity=False).hexdigest()[:16]


def ensure_dirs(paths: Paths, systems: dict) -> None:
    for s in systems["systems"]:
        (paths.roms / s["id"]).mkdir(parents=True, exist_ok=True)
    for d in (paths.bios, paths.saves, paths.states):
        d.mkdir(parents=True, exist_ok=True)


def _bios_status(paths: Paths, system: dict) -> list[dict]:
    out = []
    for b in system.get("bios", []):
        f = paths.bios / b["file"]
        present = f.is_file()
        valid = None
        if present and b.get("md5"):
            h = hashlib.md5(usedforsecurity=False)  # BIOS identification only
            with f.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            valid = h.hexdigest() == b["md5"]
        out.append({**b, "present": present, "valid": valid})
    return out


def scan(paths: Paths, systems: dict | None = None, emulator_available=lambda e: True) -> dict:
    """Scan ``~/Games/roms/<system>/`` and return the library grouped by system."""
    systems = systems or load_systems(paths)
    result = []
    for s in systems["systems"]:
        folder = paths.roms / s["id"]
        games = []
        if folder.is_dir():
            exts = tuple(s["extensions"])
            media = folder / "media"
            for root, dirs, files in os.walk(folder):
                dirs[:] = [d for d in dirs if d != "media" and not d.startswith(".")]
                for fn in files:
                    if not fn.lower().endswith(exts) or fn.startswith("."):
                        continue
                    full = Path(root) / fn
                    rel = str(full.relative_to(folder))
                    # For multi-file CD games, hide .bin when a .cue/.m3u exists next to it.
                    cover = next((media / (full.stem + e) for e in COVER_EXT if (media / (full.stem + e)).is_file()), None)
                    games.append({"id": game_id(s["id"], rel), "system": s["id"], "title": clean_title(fn),
                                  "file": rel, "size": full.stat().st_size,
                                  "cover": f"{s['id']}/media/{cover.name}" if cover else None})
        games.sort(key=lambda g: g["title"].lower())
        emulators = [{**e, "available": emulator_available(e)} for e in s["emulators"]]
        bios = _bios_status(paths, s)
        result.append({
            "id": s["id"], "name": s["name"], "short": s["short"], "year": s.get("year"), "color": s.get("color"),
            "extensions": s["extensions"], "games": games, "count": len(games), "emulators": emulators,
            "ready": any(e["available"] for e in emulators), "bios": bios,
            "bios_missing": [b["file"] for b in bios if b["required"] and not b["present"]],
            "notes": s.get("notes"),
        })
    return {"systems": result, "total": sum(r["count"] for r in result), "rom_dir": str(paths.roms)}


def find_game(paths: Paths, gid: str, systems: dict | None = None) -> tuple[dict, Path]:
    systems = systems or load_systems(paths)
    lib = scan(paths, systems)
    for s in lib["systems"]:
        for g in s["games"]:
            if g["id"] == gid:
                sysdef = next(x for x in systems["systems"] if x["id"] == s["id"])
                return {**g, "sysdef": sysdef}, paths.roms / s["id"] / g["file"]
    raise LibraryError("jeu introuvable")


def safe_filename(name: str) -> str:
    name = Path(name.replace("\\", "/")).name
    name = re.sub(r"[^\w\s.\-()\[\]!,'&+]", "_", name, flags=re.UNICODE).strip()
    if not name or name.startswith(".") or len(name) > 200:
        raise LibraryError("nom de fichier invalide")
    return name


def import_file(paths: Paths, system_id: str, filename: str, src_fileobj, kind: str = "rom") -> Path:
    """Store an uploaded ROM or BIOS (streamed, size-limited, no path traversal)."""
    systems = load_systems(paths)
    sysdef = next((s for s in systems["systems"] if s["id"] == system_id), None)
    if kind == "rom":
        if sysdef is None:
            raise LibraryError("système inconnu")
        fn = safe_filename(filename)
        allowed = tuple(sysdef["extensions"]) + ((".bin",) if ".cue" in sysdef["extensions"] else ())
        if not fn.lower().endswith(allowed):
            raise LibraryError(f"extension non prise en charge pour {sysdef['short']}")
        dest_dir = paths.roms / system_id
    elif kind == "bios":
        fn = safe_filename(filename)
        known = {b["file"] for s in systems["systems"] for b in s.get("bios", [])}
        if fn not in known:
            raise LibraryError("fichier BIOS non référencé par NEXORA")
        dest_dir = paths.bios
    else:
        raise LibraryError("type d'import inconnu")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / fn
    tmp = dest_dir / f".{fn}.part"
    written = 0
    with tmp.open("wb") as out:
        while True:
            chunk = src_fileobj.read(1 << 20)
            if not chunk:
                break
            written += len(chunk)
            if written > MAX_UPLOAD:
                out.close()
                tmp.unlink(missing_ok=True)
                raise LibraryError("fichier trop volumineux (4 Go maximum)")
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, dest)
    os.chmod(dest, 0o664)
    return dest


def delete_game(paths: Paths, gid: str) -> None:
    game, path = find_game(paths, gid)
    root = (paths.roms / game["system"]).resolve()
    if not path.resolve().is_relative_to(root):
        raise LibraryError("chemin invalide")
    path.unlink()


def disk_usage(paths: Paths) -> dict:
    total = 0
    for root, _, files in os.walk(paths.roms):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    free = shutil.disk_usage(paths.roms if paths.roms.exists() else paths.root).free
    return {"roms_bytes": total, "free_bytes": free}
