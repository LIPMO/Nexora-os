"""Library, launching, running session, cloud gaming and Moonlight."""
from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ... import config
from ...gaming import launch, library, moonlight, playtime
from ...security.auth import Principal
from ...store import operations
from ..deps import require, state
from ..state import AppState

router = APIRouter(prefix="/api")


def _status(st: AppState) -> dict:
    """Session status, folding finished sessions into play time on the way."""
    try:
        status = st.session.call("status", timeout=3)
    except RuntimeError as e:
        return {"running": None, "error": str(e)}
    playtime.sync(st.db, status)
    return status


def _launch(st: AppState, spec: dict, kind: str) -> dict:
    try:
        res = st.session.call("launch", spec=spec)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    started = res.get("started") if isinstance(res, dict) else None
    playtime.record_start(st.db, spec["item_id"], kind, spec["title"],
                          started if isinstance(started, (int, float)) else time.time())
    return res


# --- library -----------------------------------------------------------------------
@router.get("/games/library")
def get_library(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    systems = library.load_systems(st.ctx.paths)
    library.ensure_dirs(st.ctx.paths, systems)
    lib = library.scan(st.ctx.paths, systems, launch.emulator_available(systems))
    favs = {r["item_id"] for r in st.db.query("SELECT item_id FROM favorites")}
    played = {r["item_id"]: r for r in st.db.query("SELECT item_id, total, sessions, last FROM play_time")}
    for s in lib["systems"]:
        for g in s["games"]:
            g["favorite"] = g["id"] in favs
            pt = played.get(g["id"])
            g["play_seconds"], g["last_played"] = (round(pt["total"]), pt["last"]) if pt else (0, None)
    lib["usage"] = library.disk_usage(st.ctx.paths)
    return lib


@router.get("/games/recent")
def recent(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    _status(st)
    rows = st.db.query("SELECT h.item_id, h.kind, h.title, MAX(h.ts) AS ts, COALESCE(t.total, 0) AS play_seconds "
                       "FROM play_history h LEFT JOIN play_time t ON t.item_id = h.item_id "
                       "GROUP BY h.item_id ORDER BY ts DESC LIMIT 12")
    for r in rows:
        r["play_seconds"] = round(r["play_seconds"])
    return {"recent": rows}


@router.get("/games/stats")
def play_stats(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    status = _status(st)
    return playtime.stats(st.db, status.get("running"))


@router.post("/games/{gid}/launch")
def launch_game(gid: str, body: dict = Body(default={}), p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    try:
        spec = launch.game_spec(st.ctx.paths, gid, body.get("emulator"))
    except (library.LibraryError, launch.LaunchError) as e:
        raise HTTPException(400, str(e)) from e
    return _launch(st, spec, "game")


@router.post("/games/{gid}/favorite")
def favorite(gid: str, body: dict = Body(default={}), p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    if body.get("favorite", True):
        st.db.execute("INSERT OR REPLACE INTO favorites (item_id, ts) VALUES (?,?)", (gid, time.time()))
    else:
        st.db.execute("DELETE FROM favorites WHERE item_id=?", (gid,))
    return {"ok": True}


@router.delete("/games/{gid}")
def delete_game(gid: str, p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    try:
        library.delete_game(st.ctx.paths, gid)
    except library.LibraryError as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True}


@router.post("/games/import")
def import_game(system: str = Form(...), kind: str = Form("rom"), file: UploadFile = File(...),
                p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    try:
        dest = library.import_file(st.ctx.paths, system, file.filename or "", file.file, kind)
    except library.LibraryError as e:
        raise HTTPException(400, str(e)) from e
    st.db.log_event("games", f"import {kind}: {dest.name} ({system})", actor=p.username)
    return {"ok": True, "file": dest.name}


@router.get("/games/cover/{system}/media/{name}")
def cover(system: str, name: str, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    base = (st.ctx.paths.roms / system / "media").resolve()
    f = (base / name).resolve()
    if not f.is_relative_to(base) or not f.is_file() or f.suffix.lower() not in library.COVER_EXT:
        raise HTTPException(404, "jaquette introuvable")
    return FileResponse(f, headers={"Cache-Control": "max-age=3600"})


# --- running application -------------------------------------------------------------
@router.get("/session/status")
def session_status(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return _status(st)


@router.post("/session/stop")
def session_stop(p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    try:
        return st.session.call("stop", timeout=15)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/session/focus/{target}")
def session_focus(target: str, p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    if target not in ("ui", "app"):
        raise HTTPException(404, "cible inconnue")
    try:
        return st.session.call("focus_ui" if target == "ui" else "focus_app", timeout=5)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/session/display")
def session_display(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return _session(st, "display")


@router.post("/session/display")
def session_set_display(body: dict = Body(...), p: Principal = Depends(require("settings.personal")), st: AppState = Depends(state)):
    return _session(st, "set_display", output=str(body.get("output", "")), mode=str(body.get("mode", "")))


@router.get("/session/audio")
def session_audio(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return _session(st, "audio")


@router.post("/session/audio")
def session_set_audio(body: dict = Body(...), p: Principal = Depends(require("settings.personal")), st: AppState = Depends(state)):
    volume = body.get("volume")
    if volume is not None and (not isinstance(volume, int) or isinstance(volume, bool) or not 0 <= volume <= 150):
        raise HTTPException(400, "volume invalide (0 à 150)")
    muted = body.get("muted")
    return _session(st, "set_audio", volume=volume, muted=None if muted is None else bool(muted))


def _session(st: AppState, op: str, **kw):
    try:
        return st.session.call(op, timeout=15, **kw)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


# --- apps and cloud -----------------------------------------------------------------
@router.post("/apps/{app_id}/launch")
def launch_app(app_id: str, p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    try:
        spec = launch.app_spec(st.catalog, app_id)
    except (launch.LaunchError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return _launch(st, spec, "app")


@router.get("/cloud/services")
def cloud_services(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    services = launch.load_cloud(st.ctx.paths)["services"]
    sm = operations.installed_state(st.ctx, st.catalog)
    for s in services:
        s["installed"] = True if s["kind"] == "web" else sm.get(s.get("store", ""), {}).get("installed", False)
    return {"services": services}


@router.post("/cloud/{service_id}/launch")
def launch_cloud(service_id: str, p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    try:
        spec = launch.cloud_spec(st.ctx.paths, service_id)
    except launch.LaunchError as e:
        raise HTTPException(404, str(e)) from e
    return _launch(st, spec, "cloud")


# --- Moonlight ------------------------------------------------------------------------
def _hosts(st: AppState) -> list[dict]:
    return st.settings.section("moonlight")["hosts"]


@router.get("/moonlight")
def ml_overview(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    ml = st.settings.section("moonlight")
    sm = operations.installed_state(st.ctx, st.catalog)
    return {**ml, "installed": sm.get("moonlight", {}).get("installed", False), "pairing": st.pairing,
            "resolutions": list(moonlight.RESOLUTIONS),
            "auto_bitrate_kbps": moonlight.recommended_bitrate(ml["resolution"], ml["fps"], ml["hdr"], ml["yuv444"]),
            "options": {"resolution": list(config.ML_RESOLUTIONS), "fps": list(config.ML_FPS),
                        "audio": list(config.ML_AUDIO), "codec": list(config.ML_CODECS),
                        "decoder": list(config.ML_DECODERS), "max_bitrate_kbps": config.ML_MAX_BITRATE}}


@router.get("/moonlight/discover")
def ml_discover(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"hosts": moonlight.discover(st.ctx)}


@router.post("/moonlight/hosts")
def ml_add(body: dict = Body(...), p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    try:
        address = moonlight.check_address(str(body.get("address", "")))
    except moonlight.MoonlightError as e:
        raise HTTPException(400, str(e)) from e
    name = str(body.get("name") or address)[:40]
    hosts = [h for h in _hosts(st) if h["address"] != address] + [{"name": name, "address": address, "paired": False}]
    if len(hosts) > 16:
        raise HTTPException(400, "16 hôtes maximum")
    st.settings.update({"moonlight": {"hosts": hosts}})
    return {"hosts": hosts}


@router.delete("/moonlight/hosts/{address}")
def ml_delete(address: str, p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    hosts = [h for h in _hosts(st) if h["address"] != address]
    st.settings.update({"moonlight": {"hosts": hosts}})
    return {"hosts": hosts}


@router.post("/moonlight/hosts/{address}/pair")
def ml_pair(address: str, p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    if st.pairing.get("status") == "running":
        raise HTTPException(409, "un appairage est déjà en cours")
    try:
        pin = moonlight.new_pin()
        argv = moonlight.pair_argv(address, pin)
    except moonlight.MoonlightError as e:
        raise HTTPException(400, str(e)) from e
    st.pairing.clear()
    st.pairing.update({"address": address, "pin": pin, "status": "running", "started": time.time()})

    def run():
        try:
            res = st.session.call("capture", timeout=160, spec={"argv": argv})
            ok = res["returncode"] == 0
            st.pairing.update({"status": "done" if ok else "failed",
                               "message": (res["stdout"] or res["stderr"]).strip().splitlines()[-1:] or [""]})
            if ok:
                hosts = [{**h, "paired": True} if h["address"] == address else h for h in _hosts(st)]
                st.settings.update({"moonlight": {"hosts": hosts}})
                st.notifications.push("success", "Moonlight", f"Hôte {address} appairé")
        except Exception as e:  # noqa: BLE001
            st.pairing.update({"status": "failed", "message": [str(e)]})

    threading.Thread(target=run, daemon=True).start()
    return {"pin": pin, "address": address,
            "instructions": "Ouvrez l'interface web de Sunshine sur l'hôte (onglet PIN) et saisissez ce code."}


@router.get("/moonlight/hosts/{address}/apps")
def ml_apps(address: str, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    try:
        # Moonlight itself searches the PC for up to 30 s before giving up.
        res = st.session.call("capture", timeout=100, spec={"argv": moonlight.list_argv(address)})
    except (RuntimeError, moonlight.MoonlightError) as e:
        raise HTTPException(409, str(e)) from e
    apps = moonlight.parse_app_list(res["stdout"]) if res["returncode"] == 0 else []
    paired = True if res["returncode"] == 0 else None
    if res["returncode"] != 0:
        message, paired = moonlight.explain_list_error(res)
    if paired is not None and any(h["address"] == address and h.get("paired") != paired for h in _hosts(st)):
        st.settings.update({"moonlight": {"hosts": [{**h, "paired": paired} if h["address"] == address else h
                                                   for h in _hosts(st)]}})
    if res["returncode"] != 0:
        raise HTTPException(502, message)
    if not apps:
        raise HTTPException(502, "le PC n'a renvoyé aucune application : ajoutez-en dans Sunshine (onglet Applications)")
    return {"apps": apps}


@router.post("/moonlight/hosts/{address}/stream")
def ml_stream(address: str, body: dict = Body(...), p: Principal = Depends(require("play")), st: AppState = Depends(state)):
    opts = {**st.settings.section("moonlight"), **{k: v for k, v in body.items() if k != "app"}}
    try:
        spec = moonlight.stream_spec(address, str(body.get("app", "Desktop")), opts)
    except (moonlight.MoonlightError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return _launch(st, spec, "moonlight")


@router.get("/moonlight/hosts/{address}/diagnose")
def ml_diag(address: str, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    try:
        return moonlight.diagnose(st.ctx, address)
    except moonlight.MoonlightError as e:
        raise HTTPException(400, str(e)) from e
