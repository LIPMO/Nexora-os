"""Request authentication and authorisation dependencies."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from ..security.auth import AuthError, Principal
from ..security.netpolicy import is_local_network, is_loopback
from .state import AppState

COOKIE = "nexora_session"
TOKEN_HEADER = "x-nexora-token"  # noqa: S105 - header name
CSRF_HEADER = "x-nexora-csrf"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def state(request: Request) -> AppState:
    return request.app.state.nx


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def get_token(request: Request) -> str | None:
    return request.headers.get(TOKEN_HEADER) or request.cookies.get(COOKIE)


def principal(request: Request, st: AppState = Depends(state)) -> Principal:
    ip = client_ip(request)
    if st.mode == "console":
        if not is_loopback(ip):
            raise HTTPException(403, "la console n'est accessible que localement")
        p = st.auth.authenticate(request.headers.get(TOKEN_HEADER))
        if p is not None and p.elevated:
            return p
        return Principal("console", "console")
    # admin (network) mode
    if st.settings.section("server")["lan_only"] and not is_local_network(ip):
        raise HTTPException(403, "administration accessible uniquement depuis le réseau local")
    if request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(403, "en-tête anti-CSRF manquant")
    p = st.auth.authenticate(get_token(request))
    if p is None:
        raise HTTPException(401, "authentification requise")
    return p


def require(perm: str):
    def dep(p: Principal = Depends(principal)) -> Principal:
        if not p.can(perm):
            raise HTTPException(403, "permission insuffisante" + (" : déverrouillez l'administration (Y)" if p.role == "console" else ""))
        return p
    return dep


def require_confirm(body: dict) -> None:
    if not isinstance(body, dict) or body.get("confirm") is not True:
        raise HTTPException(428, "confirmation requise")


def auth_error(e: AuthError) -> HTTPException:
    headers = {"Retry-After": str(e.retry_after)} if e.retry_after else None
    return HTTPException(e.status, str(e), headers=headers)
