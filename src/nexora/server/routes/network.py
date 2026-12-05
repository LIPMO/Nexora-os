"""Network management routes. Wi-Fi passwords are write-only."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field

from ...network import nm
from ...security.auth import Principal
from ..deps import require, state
from ..state import AppState

router = APIRouter(prefix="/api/network")


class WifiIn(BaseModel):
    ssid: str = Field(min_length=1, max_length=32)
    password: str | None = Field(default=None, max_length=64)
    hidden: bool = False


@router.get("/bluetooth")
def bluetooth_status(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return st.helper.call("bluetooth.status", {}, timeout=60)


@router.post("/bluetooth/power")
def bluetooth_power(body: dict = Body(...), p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    if not isinstance(body.get("enabled"), bool):
        raise HTTPException(400, "enabled attendu")
    return st.helper.call("bluetooth.power", {"enabled": body["enabled"]})


@router.post("/bluetooth/scan")
def bluetooth_scan(p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    return st.helper.call("bluetooth.scan", {"seconds": 12}, timeout=90)


@router.post("/bluetooth/devices/{mac}/{op}")
def bluetooth_device(mac: str, op: str, p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    if op not in ("pair", "connect", "disconnect", "remove"):
        raise HTTPException(404, "opération inconnue")
    return st.helper.call("bluetooth.device", {"op": op, "mac": mac}, timeout=90)


@router.get("/status")
def status(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return nm.status(st.ctx)


@router.get("/wifi")
def wifi(rescan: bool = True, p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"networks": nm.wifi_scan(st.ctx, rescan)}


@router.post("/wifi/connect")
def wifi_connect(body: WifiIn, p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    res = st.helper.call("network.wifi_connect", body.model_dump(), timeout=120)
    st.db.log_event("network", f"connexion Wi-Fi « {body.ssid} »", actor=p.username)
    return res


@router.post("/wifi/radio")
def wifi_radio(body: dict = Body(...), p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    return st.helper.call("network.wifi_radio", {"enabled": bool(body.get("enabled"))})


@router.post("/disconnect")
def disconnect(body: dict = Body(...), p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    return st.helper.call("network.disconnect", {"device": body.get("device")})


@router.post("/reconnect")
def reconnect(body: dict = Body(...), p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    return st.helper.call("network.reconnect", {"device": body.get("device")}, timeout=90)


@router.get("/profiles")
def profiles(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return {"profiles": nm.profiles(st.ctx)}


@router.delete("/profiles/{uuid}")
def forget(uuid: str, p: Principal = Depends(require("network.manage")), st: AppState = Depends(state)):
    return st.helper.call("network.forget", {"uuid": uuid})


@router.post("/dns")
def dns(body: dict = Body(...), p: Principal = Depends(require("admin")), st: AppState = Depends(state)):
    return st.helper.call("network.dns", {"uuid": body.get("uuid"), "servers": body.get("servers", [])})


@router.get("/diagnose")
def diagnose(p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    return nm.diagnose(st.ctx)


@router.get("/ping")
def ping(host: str = "1.1.1.1", p: Principal = Depends(require("read")), st: AppState = Depends(state)):
    try:
        return nm.ping(st.ctx, host, 4)
    except nm.NetworkError as e:
        raise HTTPException(400, str(e)) from e
