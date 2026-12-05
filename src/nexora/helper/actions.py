"""Allow-list of privileged actions. Each action validates its own parameters.

There is deliberately no "run command" action: the API can only request
named, typed operations.
"""
from __future__ import annotations

import threading
from typing import Any
from collections.abc import Callable

from ..backup import manager as backup
from ..config import Settings
from ..context import Context
from ..network import nm
from ..store import operations as store_ops
from ..store.catalog import Catalog
from ..system import bluetooth, disks, installer, persistence, remote, services
from ..update import manager as update
from ..update import selfupdate

Progress = Callable[[int, str], None]
ACTIONS: dict[str, Callable[..., Any]] = {}
SECRET_KEYS = {"password", "pin"}
_heavy = threading.Lock()   # package/backup operations are serialised


class ActionError(RuntimeError):
    pass


class HelperContext(Context):
    _catalog: Catalog | None = None

    @property
    def catalog(self) -> Catalog:
        if self._catalog is None:
            self._catalog = Catalog(self.paths.catalog_dir)
        return self._catalog

    @property
    def settings(self) -> Settings:
        return Settings(self.paths.settings_file)


def action(name: str, heavy: bool = False):
    def deco(fn):
        def wrapper(ctx, params, progress):
            if heavy:
                if not _heavy.acquire(timeout=1):
                    raise ActionError("une autre opération système est déjà en cours")
                try:
                    return fn(ctx, params, progress)
                finally:
                    _heavy.release()
            return fn(ctx, params, progress)
        wrapper.__name__ = fn.__name__
        ACTIONS[name] = wrapper
        return wrapper
    return deco


def _str(params: dict, key: str, required: bool = True, max_len: int = 256) -> str | None:
    v = params.get(key)
    if v is None:
        if required:
            raise ActionError(f"paramètre manquant: {key}")
        return None
    if not isinstance(v, str) or len(v) > max_len:
        raise ActionError(f"paramètre invalide: {key}")
    return v


def _bool(params: dict, key: str, default: bool | None = None) -> bool:
    v = params.get(key, default)
    if not isinstance(v, bool):
        raise ActionError(f"paramètre booléen attendu: {key}")
    return v


def redact(params: dict) -> dict:
    return {k: ("***" if k in SECRET_KEYS else v) for k, v in params.items()}


# --- basic -------------------------------------------------------------------------
@action("ping")
def _ping(ctx, p, progress):
    return {"pong": True}


@action("power")
def _power(ctx, p, progress):
    services.power(ctx, _str(p, "action"))
    return {"ok": True}


@action("service.set")
def _service_set(ctx, p, progress):
    return services.set_enabled(ctx, _str(p, "unit"), _bool(p, "enabled"))


@action("service.restart")
def _service_restart(ctx, p, progress):
    return services.restart(ctx, _str(p, "unit"))


# --- store -------------------------------------------------------------------------
@action("store.apply", heavy=True)
def _store_apply(ctx, p, progress):
    return store_ops.apply(ctx, ctx.catalog, _str(p, "app_id", max_len=64), _str(p, "action"), progress)


# --- network -----------------------------------------------------------------------
@action("network.wifi_connect")
def _wifi(ctx, p, progress):
    return nm.wifi_connect(ctx, _str(p, "ssid", max_len=64), _str(p, "password", required=False, max_len=64),
                           bool(p.get("hidden", False)))


@action("network.disconnect")
def _disc(ctx, p, progress):
    nm.disconnect(ctx, _str(p, "device", max_len=64))
    return {"ok": True}


@action("network.reconnect")
def _reco(ctx, p, progress):
    nm.reconnect(ctx, _str(p, "device", max_len=64))
    return {"ok": True}


@action("network.forget")
def _forget(ctx, p, progress):
    nm.forget(ctx, _str(p, "uuid", max_len=36))
    return {"ok": True}


@action("network.wifi_radio")
def _radio(ctx, p, progress):
    nm.set_wifi(ctx, _bool(p, "enabled"))
    return {"ok": True}


@action("network.dns")
def _dns(ctx, p, progress):
    servers = p.get("servers", [])
    if not isinstance(servers, list) or len(servers) > 3:
        raise ActionError("liste DNS invalide")
    nm.set_dns(ctx, _str(p, "uuid", max_len=36), [str(s) for s in servers])
    return {"ok": True}


# --- bluetooth ---------------------------------------------------------------------
@action("bluetooth.status")
def _bt_status(ctx, p, progress):
    return bluetooth.status(ctx)


@action("bluetooth.power")
def _bt_power(ctx, p, progress):
    return bluetooth.set_power(ctx, _bool(p, "enabled"))


@action("bluetooth.scan")
def _bt_scan(ctx, p, progress):
    seconds = p.get("seconds", 12)
    if not isinstance(seconds, int) or isinstance(seconds, bool):
        raise ActionError("durée invalide")
    return bluetooth.scan(ctx, seconds)


@action("bluetooth.device")
def _bt_device(ctx, p, progress):
    ops = {"pair": bluetooth.pair, "connect": bluetooth.connect, "disconnect": bluetooth.disconnect, "remove": bluetooth.remove}
    op = _str(p, "op", max_len=16)
    if op not in ops:
        raise ActionError("opération Bluetooth inconnue")
    return ops[op](ctx, _str(p, "mac", max_len=17))


# --- system ------------------------------------------------------------------------
@action("system.hostname")
def _hostname(ctx, p, progress):
    remote.set_hostname(ctx, _str(p, "hostname", max_len=63))
    return {"ok": True}


@action("system.timezone")
def _tz(ctx, p, progress):
    remote.set_timezone(ctx, _str(p, "timezone", max_len=64))
    return {"ok": True}


@action("system.performance")
def _perf(ctx, p, progress):
    import psutil
    return remote.apply_performance(ctx, _str(p, "profile", max_len=16), psutil.virtual_memory().total)


@action("system.diskguard")
def _guard(ctx, p, progress):
    return disks.guard(ctx)


@action("disk.mount")
def _mount(ctx, p, progress):
    return {"mountpoint": disks.mount_partition(ctx, _str(p, "device", max_len=64), bool(p.get("writable", False)))}


@action("disk.unmount")
def _umount(ctx, p, progress):
    disks.unmount(ctx, _str(p, "target", max_len=200))
    return {"ok": True}


@action("persistence.setup", heavy=True)
def _persist(ctx, p, progress):
    return persistence.setup(ctx, progress)


@action("system.install", heavy=True)
def _install(ctx, p, progress):
    size = p.get("size")
    if not isinstance(size, int) or isinstance(size, bool):
        raise ActionError("taille du disque invalide")
    # The automated VM test boots the installed system with its self-test enabled; the API cannot ask for it.
    extra = installer.SELFTEST_ARGS if "nexora.selftest=install" in installer._cmdline(ctx).split() else ""
    try:
        return installer.install(ctx, _str(p, "disk", max_len=64), size, _bool(p, "keep_data", False),
                                 progress, extra_cmdline=extra, upgrade=_bool(p, "upgrade", False))
    except installer.InstallError as e:
        raise ActionError(str(e)) from e


@action("account.sync_password")
def _sync_pw(ctx, p, progress):
    remote.set_admin_password(ctx, _str(p, "password", max_len=256))
    return {"ok": True}


# --- remote access ----------------------------------------------------------------
@action("remote.ssh")
def _ssh(ctx, p, progress):
    return remote.set_ssh(ctx, _bool(p, "enabled"))


@action("remote.vnc_start")
def _vnc_start(ctx, p, progress):
    return remote.vnc_start(ctx, bool(p.get("control", False)))


@action("remote.vnc_stop")
def _vnc_stop(ctx, p, progress):
    return remote.vnc_stop(ctx)


@action("remote.vnc_status")
def _vnc_status(ctx, p, progress):
    return remote.vnc_status(ctx, include_password=True)


# --- backups -----------------------------------------------------------------------
def _installed_apps(ctx) -> list[str]:
    state = store_ops.installed_state(ctx, ctx.catalog)
    return [a for a, s in state.items() if s["installed"] and not ctx.catalog.get(a).get("protected")]


@action("backup.create", heavy=True)
def _bk_create(ctx, p, progress):
    sections = p.get("sections")
    if sections is not None and (not isinstance(sections, list) or not all(isinstance(s, str) for s in sections)):
        raise ActionError("sections invalides")
    kind = _str(p, "kind", required=False) or "manual"
    if kind == "auto" and backup.unchanged_since_last_auto(ctx, sections):
        return {"skipped": True, "reason": "aucun changement depuis la dernière sauvegarde automatique"}
    m = backup.create(ctx, kind, sections, _installed_apps(ctx), progress, _str(p, "label", False, 80) or "")
    if kind == "auto":
        backup.prune(ctx, ctx.settings.section("backup")["keep"])
    return m


@action("backup.list")
def _bk_list(ctx, p, progress):
    return backup.list_backups(ctx)


@action("backup.verify")
def _bk_verify(ctx, p, progress):
    return backup.verify(ctx, _str(p, "id", max_len=40))


@action("backup.restore", heavy=True)
def _bk_restore(ctx, p, progress):
    res = backup.restore(ctx, _str(p, "id", max_len=40), p.get("sections"), progress)
    _fix_permissions(ctx)
    return res


FIX_PERMISSIONS = "/usr/lib/nexora/fix-permissions"


def _fix_permissions(ctx) -> None:
    """Restored files are written by root: give them back to their service accounts."""
    script = ctx.paths.root / FIX_PERMISSIONS.lstrip("/")
    if str(ctx.paths.root) == "/" and script.exists():
        ctx.runner.run([FIX_PERMISSIONS], timeout=300)


@action("backup.delete")
def _bk_delete(ctx, p, progress):
    backup.delete(ctx, _str(p, "id", max_len=40))
    return {"ok": True}


@action("backup.prune")
def _bk_prune(ctx, p, progress):
    keep = p.get("keep")
    if not isinstance(keep, int):
        raise ActionError("keep invalide")
    return {"removed": backup.prune(ctx, keep)}


@action("backup.export")
def _bk_export(ctx, p, progress):
    return {"path": backup.export(ctx, _str(p, "id", max_len=40), _str(p, "target", max_len=200))}


# --- updates -----------------------------------------------------------------------
@action("update.check", heavy=True)
def _up_check(ctx, p, progress):
    return update.check(ctx, progress)


@action("update.preflight")
def _up_pre(ctx, p, progress):
    return update.preflight(ctx)


@action("update.run", heavy=True)
def _up_run(ctx, p, progress):
    def do_backup():
        return backup.create(ctx, "pre-update", None, _installed_apps(ctx))
    return update.run(ctx, do_backup, progress)


def _game_running(ctx) -> bool:
    try:
        from ..session.agent import SessionClient
        return bool(SessionClient(str(ctx.paths.session_socket)).call("status", timeout=3).get("running"))
    except Exception:  # noqa: BLE001 - no graphical session: nothing is running
        return False


@action("update.self_check")
def _self_check(ctx, p, progress):
    info = selfupdate.check(ctx)
    info.pop("manifest", None)
    return {**info, "auto": ctx.settings.section("updates")["auto_nexora"]}


@action("update.self_apply", heavy=True)
def _self_apply(ctx, p, progress):
    auto = bool(p.get("auto"))
    if auto and not ctx.settings.section("updates")["auto_nexora"]:
        return {"installed": False, "message": "mises à jour automatiques de NEXORA désactivées"}
    running = _game_running(ctx)
    if auto and running:
        return {"installed": False, "message": "un jeu est en cours : nouvel essai plus tard"}

    def do_backup():
        return backup.create(ctx, "pre-update", None, _installed_apps(ctx))
    res = selfupdate.apply(ctx, do_backup, progress, running_game=running)
    res.pop("manifest", None)
    return res


def dispatch(ctx: HelperContext, name: str, params: dict, progress: Progress) -> Any:
    fn = ACTIONS.get(name)
    if fn is None:
        raise ActionError(f"action inconnue: {name}")
    if not isinstance(params, dict):
        raise ActionError("paramètres invalides")
    return fn(ctx, params, progress)
