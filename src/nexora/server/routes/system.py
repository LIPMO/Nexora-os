"""System status, settings, services, logs, power, disks, persistence."""
from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from ...config import ACCENTS, HOME_TILES, SettingsError, atomic_write
from ...security.auth import Principal
from ...system import disks, installer, metrics, persistence, services
from ..deps import principal, require, require_confirm, state
from ..state import AppState

router = APIRouter(prefix="/api")

PERSONAL_KEYS = {"language", "theme", "home", "controller", "moonlight", "tv"}
SYSTEM_SIDE_EFFECTS = {"hostname": "system.hostname", "timezone": "system.timezone"}

_cache: dict = {}
_cache_lock = threading.Lock()


def cached(key: str, ttl: float, fn):
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _cache_lock:
        _cache[key] = (time.monotonic(), val)
    return val


@router.get("/health")
def health(st: AppState = Depends(state)):
    from ... import __version__
    return {"ok": True, "mode": st.mode, "version": __version__}


@router.get("/system/overview")
def overview(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    data = metrics.overview(st.ctx)
    try:
        data["session"] = st.session.call("status", timeout=2)
    except RuntimeError:
        data["session"] = None
    data["jobs"] = st.jobs.active()
    return data


@router.get("/system/hardware")
def hardware(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return cached("hardware", 300, lambda: {"gpus": metrics.gpus(st.ctx), "cpu": metrics.cpu(),
                                              "memory": metrics.memory()})


@router.get("/system/disks")
def get_disks(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    try:
        return {"disks": disks.classify(st.ctx)}
    except disks.DiskError as e:
        raise HTTPException(503, str(e)) from e


@router.post("/system/diskguard")
def diskguard(p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    return st.helper.call("system.diskguard")


@router.post("/disks/mount")
def mount(body: dict = Body(...), p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    return st.helper.call("disk.mount", {"device": body.get("device"), "writable": bool(body.get("writable"))})


@router.post("/disks/unmount")
def unmount(body: dict = Body(...), p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    return st.helper.call("disk.unmount", {"target": body.get("target")})


@router.get("/system/persistence")
def get_persistence(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return persistence.status(st.ctx)


@router.post("/system/persistence/setup")
def setup_persistence(body: dict = Body(...), p: Principal = Depends(principal), st: AppState = Depends(state)):
    # Allowed during first boot from the console, otherwise admin only.
    in_setup = not st.settings.section("setup")["done"] and st.mode == "console"
    if not (in_setup or p.can("admin")):
        raise HTTPException(403, "permission insuffisante")
    require_confirm(body)
    job = st.jobs.submit("persistence", "Création de la persistance USB",
                         lambda prog: st.helper.call("persistence.setup", {}, prog))
    return job.to_dict()


@router.get("/system/install")
def install_status(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return installer.status(st.ctx)


@router.post("/system/install")
def install(body: dict = Body(...), p: Principal = Depends(principal), st: AppState = Depends(state)):
    # Erasing a disk is only possible in front of the TV (console, loopback), never from the network
    # dashboard: from the installer boot entry, during first boot, or with administration unlocked.
    if st.mode != "console":
        raise HTTPException(403, "l'installation se lance uniquement depuis la console TV")
    allowed = installer.installer_mode(st.ctx) or not st.settings.section("setup")["done"] or p.can("admin")
    if not allowed:
        raise HTTPException(403, "permission insuffisante : déverrouillez l'administration (Y)")
    require_confirm(body)
    upgrade = body.get("upgrade", False)
    if not isinstance(upgrade, bool):
        raise HTTPException(400, "upgrade invalide")
    # Erasing needs the typed word; updating an existing installation keeps the data (simple confirmation).
    if not upgrade and str(body.get("confirm_text", "")).strip().upper() != installer.CONFIRM_WORD:
        raise HTTPException(428, f"tapez {installer.CONFIRM_WORD} pour confirmer")
    disk, size = body.get("disk"), body.get("size")
    if not isinstance(disk, str) or not isinstance(size, int) or isinstance(size, bool):
        raise HTTPException(400, "disque invalide")
    keep = body.get("keep_data", False)
    if not isinstance(keep, bool):
        raise HTTPException(400, "keep_data invalide")
    what = "mise à jour de l'installation" if upgrade else "installation"
    st.db.log_event("system", f"{what} sur {disk} demandée", actor=p.username)
    job = st.jobs.submit("install", f"{what.capitalize()} de NEXORA sur {disk}",
                         lambda prog: st.helper.call("system.install", {"disk": disk, "size": size, "keep_data": keep,
                                                                        "upgrade": upgrade}, prog, timeout=7200))
    return job.to_dict()


@router.get("/system/services")
def list_services(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"services": services.list_all(st.ctx)}


@router.post("/system/services/{unit}")
def toggle_service(unit: str, body: dict = Body(...), p: Principal = Depends(require("services")), st: AppState = Depends(state)):
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(400, "paramètre 'enabled' requis")
    res = st.helper.call("service.set", {"unit": unit, "enabled": enabled})
    st.db.log_event("services", f"{unit} {'activé' if enabled else 'désactivé'}", actor=p.username)
    return res


@router.post("/system/services/{unit}/restart")
def restart_service(unit: str, p: Principal = Depends(require("services")), st: AppState = Depends(state)):
    return st.helper.call("service.restart", {"unit": unit})


@router.get("/system/logs")
def logs(unit: str | None = None, lines: int = 200, priority: str | None = None,
         p: Principal = Depends(require("logs")), st: AppState = Depends(state)):
    try:
        return {"entries": services.journal(st.ctx, unit, lines, priority), "units": services.LOG_UNITS}
    except services.ServiceError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/system/events")
def events(limit: int = 100, category: str | None = None, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"events": st.db.events(limit, category)}


@router.post("/system/power")
def power(body: dict = Body(...), p: Principal = Depends(require("power")), st: AppState = Depends(state)):
    require_confirm(body)
    action = body.get("action")
    if action not in ("reboot", "poweroff"):
        raise HTTPException(400, "action invalide")
    st.db.log_event("power", f"{action} demandé", actor=p.username)

    def later():
        time.sleep(1.5)
        try:
            st.helper.call("power", {"action": action})
        except Exception as e:  # noqa: BLE001
            st.notifications.push("error", "Alimentation", str(e))

    threading.Thread(target=later, daemon=True).start()
    return {"ok": True, "action": action}


# --- settings ----------------------------------------------------------------------
@router.get("/settings")
def get_settings(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"settings": st.settings.get(), "accents": ACCENTS, "tiles": HOME_TILES}


@router.patch("/settings")
def patch_settings(patch: dict = Body(...), p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    keys = set(patch)
    if "setup" in keys:
        raise HTTPException(400, "utilisez l'assistant de configuration")
    if not p.can("admin") and not keys <= PERSONAL_KEYS:
        raise HTTPException(403, "ces réglages nécessitent l'administration")
    if not p.can("settings.personal"):
        raise HTTPException(403, "lecture seule")
    try:
        new = st.settings.update(patch)
    except SettingsError as e:
        raise HTTPException(400, str(e)) from e
    for key, action in SYSTEM_SIDE_EFFECTS.items():
        if key in patch:
            st.helper.call(action, {key: patch[key]})
    if "performance" in patch:
        st.helper.call("system.performance", {"profile": new["performance"]["profile"]})
    if "remote" in patch:
        pass  # remote access is changed through /api/remote endpoints
    st.db.log_event("settings", f"réglages modifiés: {', '.join(sorted(keys))}", actor=p.username)
    return {"settings": new}


# --- notifications -----------------------------------------------------------------
@router.get("/notifications")
def notifications(since: int = 0, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"items": st.notifications.since(since)}


@router.get("/notifications/stream")
def notifications_stream(since: int = 0, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    import json

    def gen():
        last = since
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            items = st.notifications.wait(last, 15)
            for it in items:
                last = it["id"]
                yield f"id: {it['id']}\ndata: {json.dumps(it, ensure_ascii=False)}\n\n"
            if not items:
                yield ": keep-alive\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@router.get("/jobs")
def jobs(kind: str | None = None, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"jobs": st.jobs.list(kind)}


@router.get("/jobs/{job_id}")
def job(job_id: int, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    j = st.jobs.get(job_id)
    if j is None:
        raise HTTPException(404, "tâche introuvable")
    return j.to_dict()


# --- user wallpapers --------------------------------------------------------------------
WALLPAPER_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
WALLPAPER_MAX = 15 * 1024 * 1024
WALLPAPER_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF")


def _wallpaper_file(st: AppState, name: str):
    base = st.ctx.paths.wallpapers.resolve()
    f = (base / name).resolve()
    if not f.is_relative_to(base) or f.suffix.lower() not in WALLPAPER_EXT:
        raise HTTPException(404, "image introuvable")
    return f


@router.get("/wallpapers")
def list_wallpapers(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    d = st.ctx.paths.wallpapers
    names = sorted(f.name for f in d.iterdir() if f.is_file() and f.suffix.lower() in WALLPAPER_EXT) if d.is_dir() else []
    return {"wallpapers": names[:200]}


@router.get("/wallpapers/{name}")
def get_wallpaper(name: str, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    f = _wallpaper_file(st, name)
    if not f.is_file():
        raise HTTPException(404, "image introuvable")
    return FileResponse(f, media_type=WALLPAPER_EXT[f.suffix.lower()], headers={"Cache-Control": "max-age=3600"})


@router.post("/wallpapers")
async def upload_wallpaper(file: UploadFile = File(...), p: Principal = Depends(require("settings.personal")), st: AppState = Depends(state)):
    import re
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", (file.filename or "image").rsplit("/", 1)[-1])[:60]
    if not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$", name):
        raise HTTPException(400, "nom de fichier invalide")
    data = await file.read(WALLPAPER_MAX + 1)
    if len(data) > WALLPAPER_MAX:
        raise HTTPException(413, "image trop volumineuse (15 Mo max)")
    if not data.startswith(WALLPAPER_MAGIC):
        raise HTTPException(400, "format non reconnu (PNG, JPEG ou WebP)")
    st.ctx.paths.wallpapers.mkdir(parents=True, exist_ok=True)
    f = _wallpaper_file(st, name)
    atomic_write(f, data, mode=0o644)
    st.db.log_event("settings", f"fond d'écran ajouté: {name}", actor=p.username)
    return {"name": name}
