"""Store operations executed by the privileged helper, keyed by catalog ID."""
from __future__ import annotations

from ..context import Context
from . import backends
from .catalog import Catalog, CatalogError

ACTIONS = ("install", "remove", "update")


class StoreError(RuntimeError):
    pass


def installed_state(ctx: Context, catalog: Catalog) -> dict[str, dict]:
    """Return {app_id: {installed, version, update_available}} from real package databases."""
    apt_pkgs = sorted({p for a in catalog.apps.values() if a["source"]["type"] == "apt" for p in a["source"]["packages"]})
    apt_state = backends.apt_installed(ctx, apt_pkgs) if apt_pkgs else {}
    fp_state = backends.flatpak_installed(ctx)
    remotes = backends.flatpak_remotes(ctx)
    out = {}
    for app in catalog.apps.values():
        src = app["source"]
        if src["type"] == "apt":
            versions = [apt_state.get(p) for p in src["packages"]]
            installed = all(versions)
            out[app["id"]] = {"installed": installed, "version": versions[0] if installed else None}
        elif src["type"] == "flatpak":
            v = fp_state.get(src["ref"])
            out[app["id"]] = {"installed": src["ref"] in fp_state, "version": v or None}
        else:
            out[app["id"]] = {"installed": src["remote"] in remotes, "version": None}
    return out


def apply(ctx: Context, catalog: Catalog, app_id: str, action: str, progress) -> dict:
    if action not in ACTIONS:
        raise StoreError("action inconnue")
    try:
        app = catalog.get(app_id)
    except CatalogError as e:
        raise StoreError(str(e)) from e
    state = installed_state(ctx, catalog)

    if action == "install":
        order = [a for a in catalog.resolve(app_id) if not state[a]["installed"]]
        if not order:
            return {"app_id": app_id, "action": action, "changed": False, "message": "déjà installée"}
        n = len(order)
        for i, aid in enumerate(order):
            base, span = int(100 * i / n), int(100 / n)

            def sub(p, msg, base=base, span=span, aid=aid):
                progress(min(99, base + p * span // 100), f"{catalog.get(aid)['name']} : {msg}")

            _install_one(ctx, catalog.get(aid), sub)
        progress(100, "Installation terminée")
        return {"app_id": app_id, "action": action, "changed": True, "installed": order}

    if not state[app_id]["installed"]:
        raise StoreError("application non installée")

    if action == "remove":
        if app.get("protected"):
            raise StoreError("application système protégée : désinstallation impossible")
        blockers = [d for d in catalog.dependents(app_id) if state.get(d, {}).get("installed")]
        if blockers:
            names = ", ".join(catalog.get(b)["name"] for b in blockers)
            raise StoreError(f"utilisée par : {names}")
        src = app["source"]
        if src["type"] == "apt":
            backends.apt_remove(ctx, src["packages"], progress)
        elif src["type"] == "flatpak":
            backends.flatpak_remove(ctx, src["ref"], progress)
        progress(100, "Désinstallation terminée")
        return {"app_id": app_id, "action": action, "changed": True}

    # update
    src = app["source"]
    if src["type"] == "apt":
        backends.apt_upgrade_packages(ctx, src["packages"], progress)
    elif src["type"] == "flatpak":
        backends.flatpak_update(ctx, src["ref"], progress)
    progress(100, "Mise à jour terminée")
    return {"app_id": app_id, "action": action, "changed": True}


def _install_one(ctx: Context, app: dict, progress) -> None:
    src = app["source"]
    if src["type"] == "apt":
        backends.apt_install(ctx, src["packages"], progress)
    elif src["type"] == "flatpak":
        backends.flatpak_install(ctx, src["ref"], progress)
    elif src["type"] == "flatpak-remote":
        backends.flathub_ensure(ctx, progress)
