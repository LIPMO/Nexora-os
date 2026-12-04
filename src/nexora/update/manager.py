"""Safe system update (runs in the helper).

Sequence: verify sources (apt signatures) -> check space -> backup ->
upgrade -> verify -> recover if needed. Updates are written to the
persistence partition (union overlay); without persistence they would be
lost at reboot and could exhaust RAM, so they are refused.
"""
from __future__ import annotations

import shutil

from ..context import Context
from ..store import backends
from ..system import persistence

MIN_FREE = 1536 * 1024**2


class UpdateError(RuntimeError):
    pass


def check(ctx: Context, progress=lambda p, m: None) -> dict:
    """Refresh sources (signature-verified) and list upgradable packages."""
    backends.apt_update(ctx, progress)
    upgradable = backends.apt_upgradable(ctx)
    flatpaks = backends.flatpak_updates(ctx)
    return {"apt": [{"package": k, "version": v} for k, v in sorted(upgradable.items())],
            "flatpak": flatpaks, "count": len(upgradable) + len(flatpaks)}


def preflight(ctx: Context, require_persistence: bool = True) -> dict:
    free = shutil.disk_usage(ctx.paths.root).free
    pers = persistence.status(ctx)
    problems = []
    installed = bool(pers.get("installed"))      # installed on a disk: changes are kept anyway
    if require_persistence and not installed and not pers["active"]:
        problems.append("persistance inactive : les mises à jour seraient perdues au redémarrage")
    if free < MIN_FREE:
        problems.append(f"espace libre insuffisant ({free // 1024**2} Mo, 1536 Mo requis)")
    if pers.get("state") and "clean" not in pers["state"]:
        problems.append(f"système de fichiers de persistance non sain ({pers['state']})")
    return {"ok": not problems, "problems": problems, "free": free, "persistence": pers["active"], "installed": installed}


def run(ctx: Context, backup_fn, progress=lambda p, m: None, require_persistence: bool = True) -> dict:
    pf = preflight(ctx, require_persistence)
    if not pf["ok"]:
        raise UpdateError("; ".join(pf["problems"]))
    progress(2, "Vérification des sources signées")
    backends.apt_update(ctx, progress)
    progress(8, "Sauvegarde avant mise à jour")
    backup = backup_fn()
    progress(15, "Installation des mises à jour")
    log: list[str] = []

    def on_line(line: str) -> None:
        log.append(line)
        del log[:-200]
        if line.startswith(("pmstatus:", "dlstatus:")):
            parts = line.split(":", 3)
            try:
                pct = float(parts[2])
            except (IndexError, ValueError):
                return
            progress(15 + int(pct * 0.75), parts[3][:100] if len(parts) > 3 else "")

    res = ctx.runner.stream(["apt-get", "dist-upgrade", "-y", *backends.APT_OPTS], on_line,
                            timeout=7200, env=backends.APT_ENV)
    recovered = False
    if not res.ok:
        progress(92, "Échec : tentative de réparation")
        ctx.runner.run(["dpkg", "--configure", "-a"], timeout=1800, env=backends.APT_ENV)
        fix = ctx.runner.run(["apt-get", "-f", "install", "-y", *backends.APT_OPTS], timeout=1800, env=backends.APT_ENV)
        recovered = fix.ok
    audit = ctx.runner.run(["dpkg", "--audit"], timeout=120)
    healthy = audit.ok and not audit.stdout.strip()
    if ctx.runner.which("flatpak"):
        progress(95, "Mise à jour des applications Flatpak")
        ctx.runner.run(["flatpak", "update", "--system", "-y", "--noninteractive"], timeout=3600)
    progress(100, "Mise à jour terminée" if res.ok and healthy else "Mise à jour incomplète")
    if not res.ok and not recovered:
        raise UpdateError(f"mise à jour échouée ; la sauvegarde {backup['id']} permet de restaurer la configuration")
    return {"ok": res.ok and healthy, "recovered": recovered, "backup": backup["id"],
            "healthy": healthy, "log_tail": log[-20:]}
