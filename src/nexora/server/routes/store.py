"""NEXORA Store routes."""
from __future__ import annotations

import time

from fastapi import APIRouter, Body, Depends, HTTPException

from ...security.auth import Principal
from ...store import backends, operations
from ...store.catalog import CatalogError
from ..deps import require, require_confirm, state
from ..state import AppState

router = APIRouter(prefix="/api/store")
_state_cache: dict = {"ts": 0, "data": None}


def installed(st: AppState, fresh: bool = False) -> dict:
    if fresh or not _state_cache["data"] or time.time() - _state_cache["ts"] > 20:
        _state_cache["data"] = operations.installed_state(st.ctx, st.catalog)
        _state_cache["ts"] = time.time()
    return _state_cache["data"]


def _decorate(st: AppState, app: dict, state_map: dict) -> dict:
    s = state_map.get(app["id"], {})
    busy = next((j for j in st.jobs.active() if j["kind"] == "store" and j["meta"].get("app_id") == app["id"]), None)
    return {**app, "installed": s.get("installed", False), "version": s.get("version"), "job": busy}


@router.get("/catalog")
def catalog(q: str = "", category: str | None = None, installed_only: bool = False, featured: bool = False,
            p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    sm = installed(st)
    apps = [_decorate(st, a, sm) for a in st.catalog.search(q, category, featured)]
    if installed_only:
        apps = [a for a in apps if a["installed"]]
    counts: dict[str, int] = {}
    for a in st.catalog.apps.values():
        counts[a["category"]] = counts.get(a["category"], 0) + 1
    return {"apps": apps, "categories": st.catalog.categories, "counts": counts, "total": len(st.catalog.apps)}


@router.get("/apps/{app_id}")
def app_detail(app_id: str, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    try:
        app = st.catalog.get(app_id)
    except CatalogError as e:
        raise HTTPException(404, str(e)) from e
    sm = installed(st)
    deps = [{"id": d, "name": st.catalog.get(d)["name"], "installed": sm.get(d, {}).get("installed", False)}
            for d in st.catalog.resolve(app_id) if d != app_id]
    history = st.db.query("SELECT * FROM store_history WHERE app_id=? ORDER BY id DESC LIMIT 10", (app_id,))
    return {**_decorate(st, app, sm), "dependencies": deps, "dependents": st.catalog.dependents(app_id), "history": history}


@router.post("/apps/{app_id}/{action}")
def apply(app_id: str, action: str, body: dict = Body(default={}), p: Principal = Depends(require("store.install")),
          st: AppState = Depends(state)):
    if action not in operations.ACTIONS:
        raise HTTPException(404, "action inconnue")
    try:
        app = st.catalog.get(app_id)
    except CatalogError as e:
        raise HTTPException(404, str(e)) from e
    if action == "remove":
        require_confirm(body)
    labels = {"install": "Installation", "remove": "Désinstallation", "update": "Mise à jour"}

    def done(job):
        st.db.execute("INSERT INTO store_history (ts, app_id, action, status, detail) VALUES (?,?,?,?,?)",
                      (time.time(), app_id, action, job.status, job.error or ""))
        st.db.log_event("store", f"{labels[action]} de {app['name']} : {job.status}", actor=p.username,
                        level="info" if job.status == "done" else "error")
        installed(st, fresh=True)

    job = st.jobs.submit("store", f"{labels[action]} : {app['name']}",
                         lambda prog: st.helper.call("store.apply", {"app_id": app_id, "action": action}, prog),
                         meta={"app_id": app_id, "action": action}, queue="packages", on_done=done)
    return job.to_dict()


@router.get("/history")
def history(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    rows = st.db.query("SELECT * FROM store_history ORDER BY id DESC LIMIT 100")
    for r in rows:
        r["name"] = st.catalog.apps.get(r["app_id"], {}).get("name", r["app_id"])
    return {"history": rows}


@router.get("/updates")
def updates(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    sm = installed(st, fresh=True)
    apt_up = backends.apt_upgradable(st.ctx)
    fp_up = set(backends.flatpak_updates(st.ctx))
    out = []
    for app in st.catalog.apps.values():
        if not sm.get(app["id"], {}).get("installed"):
            continue
        src = app["source"]
        if src["type"] == "apt" and any(pk in apt_up for pk in src["packages"]):
            out.append({"id": app["id"], "name": app["name"], "version": apt_up.get(src["packages"][0])})
        elif src["type"] == "flatpak" and src["ref"] in fp_up:
            out.append({"id": app["id"], "name": app["name"], "version": None})
    return {"updates": out}
