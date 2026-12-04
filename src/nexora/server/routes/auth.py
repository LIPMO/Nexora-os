"""Authentication, first-boot setup and account management."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ...helper.client import HelperError
from ...security.auth import AuthError, Principal
from ...security.netpolicy import is_loopback
from ..deps import COOKIE, auth_error, client_ip, principal, require, state
from ..state import AppState

router = APIRouter(prefix="/api")

SETUP_STEPS = ["language", "network", "controller", "persistence", "admin", "preferences", "services"]


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class PinIn(BaseModel):
    pin: str = Field(max_length=8)


class UserIn(BaseModel):
    username: str = Field(max_length=32)
    password: str = Field(max_length=256)
    role: str = "admin"
    pin: str | None = Field(default=None, max_length=8)


class PasswordIn(BaseModel):
    old_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, st: AppState = Depends(state)):
    ip = client_ip(request)
    if st.mode == "console" and not is_loopback(ip):
        raise HTTPException(403, "accès refusé")
    try:
        token, p = st.auth.login(body.username, body.password, ip, origin=st.mode)
    except AuthError as e:
        raise auth_error(e) from e
    if st.mode == "admin":
        response.set_cookie(COOKIE, token, httponly=True, secure=True, samesite="strict", max_age=12 * 3600, path="/")
    return {"token": token if st.mode == "console" else None, "user": p.to_dict()}


@router.post("/auth/pin")
def pin_unlock(body: PinIn, request: Request, st: AppState = Depends(state)):
    ip = client_ip(request)
    if st.mode != "console" or not is_loopback(ip):
        raise HTTPException(403, "le code PIN n'est utilisable que sur la console")
    try:
        token, p = st.auth.elevate_with_pin(body.pin, ip)
    except AuthError as e:
        raise auth_error(e) from e
    return {"token": token, "user": p.to_dict()}


@router.post("/auth/logout")
def logout(response: Response, p: Principal = Depends(principal), st: AppState = Depends(state)):
    if p.token_hash:
        st.auth.logout(p.token_hash)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(p: Principal = Depends(principal), st: AppState = Depends(state)):
    return {"user": p.to_dict(), "mode": st.mode, "setup_done": st.settings.section("setup")["done"]}


@router.post("/auth/password")
def change_password(body: PasswordIn, p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    try:
        st.auth.change_password(p.username, body.old_password, body.new_password)
        st.helper.call("account.sync_password", {"password": body.new_password})
    except AuthError as e:
        raise auth_error(e) from e
    except HelperError:
        pass  # the NEXORA account is updated even if the SSH account sync is unavailable
    return {"ok": True}


@router.post("/auth/pin/set")
def set_pin(body: PinIn, p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    try:
        st.auth.set_pin(p.username, body.pin)
    except AuthError as e:
        raise auth_error(e) from e
    return {"ok": True}


# --- accounts ------------------------------------------------------------------
@router.get("/users")
def users(p: Principal = Depends(require("users")), st: AppState = Depends(state)):
    return {"users": st.auth.list_users(), "sessions": st.auth.active_sessions()}


@router.post("/users")
def create_user(body: UserIn, p: Principal = Depends(require("users")), st: AppState = Depends(state)):
    try:
        uid = st.auth.create_user(body.username, body.password, body.role, body.pin)
    except AuthError as e:
        raise auth_error(e) from e
    return {"id": uid}


@router.delete("/users/{username}")
def delete_user(username: str, p: Principal = Depends(require("users")), st: AppState = Depends(state)):
    if username == p.username:
        raise HTTPException(400, "vous ne pouvez pas supprimer votre propre compte")
    try:
        st.auth.delete_user(username)
    except AuthError as e:
        raise auth_error(e) from e
    return {"ok": True}


# --- first boot wizard ------------------------------------------------------------
@router.get("/setup/status")
def setup_status(st: AppState = Depends(state), p: Principal = Depends(principal)):
    s = st.settings.section("setup")
    return {"done": s["done"], "completed_steps": s["completed_steps"], "steps": SETUP_STEPS,
            "has_admin": st.auth.has_admin()}


@router.post("/setup/admin")
def setup_admin(body: UserIn, request: Request, st: AppState = Depends(state)):
    """Create the first administrator: console only, and only while none exists."""
    if st.mode != "console" or not is_loopback(client_ip(request)):
        raise HTTPException(403, "le compte administrateur se crée sur la console")
    if st.auth.has_admin():
        raise HTTPException(409, "un administrateur existe déjà")
    if not body.pin:
        raise HTTPException(400, "un code PIN est requis pour l'administration à la manette")
    try:
        st.auth.create_user(body.username, body.password, "admin", body.pin)
    except AuthError as e:
        raise auth_error(e) from e
    try:
        st.helper.call("account.sync_password", {"password": body.password})
    except HelperError:
        st.db.log_event("setup", "synchronisation du compte SSH impossible", "warning")
    _complete_step(st, "admin")
    return {"ok": True}


def _complete_step(st: AppState, step: str) -> dict:
    s = st.settings.section("setup")
    if step not in s["completed_steps"]:
        s["completed_steps"].append(step)
    return st.settings.update({"setup": s})


@router.post("/setup/step/{step}")
def setup_step(step: str, p: Principal = Depends(principal), st: AppState = Depends(state)):
    if step not in SETUP_STEPS:
        raise HTTPException(404, "étape inconnue")
    if st.settings.section("setup")["done"] and not p.can("admin"):
        raise HTTPException(403, "configuration déjà terminée")
    _complete_step(st, step)
    return {"ok": True}


@router.post("/setup/complete")
def setup_complete(p: Principal = Depends(principal), st: AppState = Depends(state)):
    if not st.auth.has_admin():
        raise HTTPException(400, "créez d'abord le compte administrateur")
    s = st.settings.section("setup")
    s["done"] = True
    st.settings.update({"setup": s})
    st.db.log_event("setup", "premier démarrage terminé")
    st.notifications.push("success", "Bienvenue sur NEXORA", "Configuration terminée")
    return {"ok": True}
