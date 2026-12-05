"""Backups, updates and remote access (SSH, screen sharing)."""
from __future__ import annotations

import time

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from ...backup import manager as backup
from ...security.auth import Principal
from ...system import remote
from ..deps import client_ip, principal, require, require_confirm, state
from ..state import AppState

router = APIRouter(prefix="/api")


# --- backups ---------------------------------------------------------------------
@router.get("/backups")
def list_backups(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"backups": st.helper.call("backup.list"), "sections": list(backup.SECTIONS),
            "default_sections": backup.DEFAULT_SECTIONS, "settings": st.settings.section("backup")}


@router.post("/backups")
def create_backup(body: dict = Body(default={}), p: Principal = Depends(require("backup")), st: AppState = Depends(state)):
    params = {"kind": "manual", "sections": body.get("sections"), "label": str(body.get("label", ""))[:80]}
    job = st.jobs.submit("backup", "Sauvegarde manuelle", lambda prog: st.helper.call("backup.create", params, prog),
                         queue="packages")
    st.db.log_event("backup", "sauvegarde manuelle lancée", actor=p.username)
    return job.to_dict()


@router.post("/backups/{bid}/verify")
def verify_backup(bid: str, p: Principal = Depends(require("backup")), st: AppState = Depends(state)):
    return st.helper.call("backup.verify", {"id": bid})


@router.post("/backups/{bid}/restore")
def restore_backup(bid: str, body: dict = Body(...), p: Principal = Depends(require("backup")), st: AppState = Depends(state)):
    require_confirm(body)

    def done(job):
        if job.status == "done":
            st.settings.reload()

    job = st.jobs.submit("backup", f"Restauration {bid}",
                         lambda prog: st.helper.call("backup.restore", {"id": bid, "sections": body.get("sections")}, prog),
                         queue="packages", on_done=done)
    st.db.log_event("backup", f"restauration {bid} lancée", actor=p.username, level="warning")
    return job.to_dict()


@router.post("/backups/{bid}/delete")
def delete_backup(bid: str, body: dict = Body(...), p: Principal = Depends(require("backup")), st: AppState = Depends(state)):
    require_confirm(body)
    return st.helper.call("backup.delete", {"id": bid})


@router.post("/backups/{bid}/export")
def export_backup(bid: str, body: dict = Body(...), p: Principal = Depends(require("backup")), st: AppState = Depends(state)):
    return st.helper.call("backup.export", {"id": bid, "target": body.get("target")})


# --- updates ---------------------------------------------------------------------
@router.get("/updates/preflight")
def preflight(p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    return st.helper.call("update.preflight")


@router.post("/updates/check")
def check_updates(p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    job = st.jobs.submit("update", "Recherche de mises à jour", lambda prog: st.helper.call("update.check", {}, prog),
                         queue="packages")
    return job.to_dict()


@router.post("/updates/run")
def run_updates(body: dict = Body(...), p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    require_confirm(body)
    job = st.jobs.submit("update", "Mise à jour du système", lambda prog: st.helper.call("update.run", {}, prog),
                         queue="packages")
    st.db.log_event("update", "mise à jour système lancée", actor=p.username, level="warning")
    return job.to_dict()


@router.get("/updates/nexora")
def nexora_update_status(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    """Is a newer NEXORA version published? (never fails: errors are returned as a message)."""
    from ... import __version__
    try:
        return st.helper.call("update.self_check", {}, timeout=60)
    except Exception as e:  # noqa: BLE001 - offline, nothing published yet...
        return {"current": __version__, "latest": None, "available": False, "error": str(e),
                "auto": st.settings.section("updates")["auto_nexora"]}


@router.post("/updates/nexora")
def nexora_update_run(body: dict = Body(...), p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    require_confirm(body)
    job = st.jobs.submit("update", "Mise à jour de NEXORA",
                         lambda prog: st.helper.call("update.self_apply", {}, prog, timeout=2400), queue="packages")
    st.db.log_event("update", "mise à jour de NEXORA lancée", actor=p.username, level="warning")
    return job.to_dict()


# --- remote access --------------------------------------------------------------------
@router.get("/remote/status")
def remote_status(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    vnc = st.helper.call("remote.vnc_status") if p.can("admin") else remote.vnc_status(st.ctx)
    if not p.can("admin"):
        vnc.pop("password", None)
    pending = st.db.query("SELECT * FROM vnc_requests WHERE status='pending' AND created > ?", (time.time() - 120,))
    return {"ssh": remote.ssh_status(st.ctx), "vnc": vnc, "requests": pending}


@router.post("/remote/ssh")
def remote_ssh(body: dict = Body(...), p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    enabled = bool(body.get("enabled"))
    res = st.helper.call("remote.ssh", {"enabled": enabled})
    st.settings.update({"remote": {"ssh": enabled}})
    st.db.log_event("security", f"SSH {'activé' if enabled else 'désactivé'}", actor=p.username, level="warning")
    return res


@router.post("/remote/vnc/start")
def vnc_start(p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    res = st.helper.call("remote.vnc_start", {"control": False})
    st.settings.update({"remote": {"vnc": True}})
    st.notifications.push("warning", "Partage d'écran", "L'écran est visible à distance (lecture seule)")
    st.db.log_event("security", "partage d'écran démarré (lecture seule)", actor=p.username, level="warning")
    return res


@router.post("/remote/vnc/stop")
def vnc_stop(p: Principal = Depends(principal), st: AppState = Depends(state)):
    # The console can always stop screen sharing (privacy), admins too.
    if not (p.role == "console" or p.can("admin")):
        raise HTTPException(403, "permission insuffisante")
    res = st.helper.call("remote.vnc_stop")
    st.settings.update({"remote": {"vnc": False, "vnc_allow_control": False}})
    st.notifications.push("info", "Partage d'écran", "Partage arrêté")
    return res


@router.post("/remote/vnc/request-control")
def vnc_request_control(request: Request, p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    st.db.execute("UPDATE vnc_requests SET status='expired' WHERE status='pending'")
    rid = st.db.execute("INSERT INTO vnc_requests (requester, ip, created) VALUES (?,?,?)",
                        (p.username, client_ip(request), time.time())).lastrowid
    st.notifications.push("warning", "Demande de contrôle à distance",
                          f"{p.username} demande à contrôler NEXORA", {"vnc_request": rid})
    return {"request": rid}


@router.post("/remote/vnc/requests/{rid}/answer")
def vnc_answer(rid: int, body: dict = Body(...), p: Principal = Depends(principal), st: AppState = Depends(state)):
    if st.mode != "console":
        raise HTTPException(403, "la décision se prend devant l'écran NEXORA")
    req = st.db.one("SELECT * FROM vnc_requests WHERE id=?", (rid,))
    if not req or req["status"] != "pending":
        raise HTTPException(404, "demande introuvable")
    if time.time() - req["created"] > 120:
        st.db.execute("UPDATE vnc_requests SET status='expired' WHERE id=?", (rid,))
        raise HTTPException(410, "demande expirée")
    accept = body.get("accept") is True
    status = "accepted" if accept else "refused"
    st.db.execute("UPDATE vnc_requests SET status=? WHERE id=?", (status, rid))
    if accept:
        st.helper.call("remote.vnc_start", {"control": True})
        st.settings.update({"remote": {"vnc": True, "vnc_allow_control": True}})
    st.db.log_event("security", f"contrôle à distance {'autorisé' if accept else 'refusé'} pour {req['requester']}", level="warning")
    return {"status": status}


@router.get("/remote/vnc/requests/{rid}")
def vnc_request_status(rid: int, p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    req = st.db.one("SELECT * FROM vnc_requests WHERE id=?", (rid,))
    if not req:
        raise HTTPException(404, "demande introuvable")
    return req
