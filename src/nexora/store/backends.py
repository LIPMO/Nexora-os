"""Package backends. Privileged operations run inside the helper (root).

* apt: Debian repositories, signatures verified by apt (Release.gpg/InRelease).
* flatpak: Flathub, signatures verified by flatpak (OSTree GPG).
No script is ever downloaded and executed.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from collections.abc import Callable

from ..context import Context

Progress = Callable[[int, str], None]
APT_ENV = {"DEBIAN_FRONTEND": "noninteractive", "APT_LISTCHANGES_FRONTEND": "none", "LC_ALL": "C.UTF-8"}
APT_OPTS = ["-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold",
            "-o", "APT::Status-Fd=1", "-o", "Dpkg::Use-Pty=0"]
FLATHUB_REPO_FILE = "/usr/share/nexora/flathub.flatpakrepo"


class BackendError(RuntimeError):
    pass


# --- read-only queries (no privileges needed) --------------------------------

def apt_installed(ctx: Context, packages: list[str]) -> dict[str, str | None]:
    res = ctx.runner.run(["dpkg-query", "-W", "-f", "${Package}\t${db:Status-Status}\t${Version}\n", *packages], timeout=20)
    found = {p: None for p in packages}
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[1] == "installed":
            found[parts[0].split(":")[0]] = parts[2]
    return found


def apt_upgradable(ctx: Context) -> dict[str, str]:
    res = ctx.runner.run(["apt", "list", "--upgradable"], timeout=60, env={"LC_ALL": "C.UTF-8"})
    out = {}
    for line in res.stdout.splitlines():
        m = re.match(r"^([a-z0-9+.\-]+)/\S+\s+(\S+)\s", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def flatpak_installed(ctx: Context) -> dict[str, str]:
    if not ctx.runner.which("flatpak"):
        return {}
    res = ctx.runner.run(["flatpak", "list", "--system", "--app", "--columns=application,version"], timeout=30)
    out = {}
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if parts and parts[0] and "." in parts[0]:
            out[parts[0]] = parts[1] if len(parts) > 1 else ""
    return out


def flatpak_remotes(ctx: Context) -> list[str]:
    if not ctx.runner.which("flatpak"):
        return []
    res = ctx.runner.run(["flatpak", "remotes", "--system", "--columns=name"], timeout=20)
    return [l.strip() for l in res.stdout.splitlines() if l.strip()]


def flatpak_updates(ctx: Context) -> list[str]:
    if not ctx.runner.which("flatpak"):
        return []
    res = ctx.runner.run(["flatpak", "remote-ls", "--system", "--updates", "--app", "--columns=application"], timeout=90)
    return [l.strip() for l in res.stdout.splitlines() if l.strip()]


# --- privileged operations -----------------------------------------------------

def _apt_progress_parser(progress: Progress, base: int, span: int) -> Callable[[str], None]:
    def on_line(line: str) -> None:
        # pmstatus:<pkg>:<percent>:<description>  dlstatus:<pkg>:<percent>:<description>
        m = re.match(r"^(pm|dl)status:[^:]*:([\d.]+):(.*)$", line)
        if m:
            pct = min(float(m.group(2)), 100.0) / 100
            # Download = first 40 % of the bar, unpack/configure = remaining 60 %.
            weight = pct * 0.4 if m.group(1) == "dl" else 0.4 + pct * 0.6
            progress(base + int(span * weight), m.group(3).strip()[:120])
    return on_line


def apt_lists_age(ctx: Context) -> float:
    lists = ctx.paths.root / "var/lib/apt/lists"
    newest = 0.0
    if lists.is_dir():
        for f in lists.glob("*Release"):
            newest = max(newest, f.stat().st_mtime)
    return time.time() - newest if newest else float("inf")


def apt_update(ctx: Context, progress: Progress) -> None:
    progress(2, "Actualisation des sources (signatures vérifiées)")
    res = ctx.runner.stream(["apt-get", "update", "-o", "APT::Status-Fd=1"], lambda l: None, timeout=600, env=APT_ENV)
    out = res.stdout
    if not res.ok or re.search(r"NO_PUBKEY|GPG error|not signed|EXPKEYSIG|BADSIG", out):
        raise BackendError("échec de vérification des sources apt : " + (out.strip().splitlines() or ["?"])[-1])


def apt_install(ctx: Context, packages: list[str], progress: Progress) -> None:
    if apt_lists_age(ctx) > 24 * 3600:
        apt_update(ctx, progress)
    res = ctx.runner.stream(["apt-get", "install", "-y", "--no-install-recommends", *APT_OPTS, *packages],
                            _apt_progress_parser(progress, 5, 90), timeout=3600, env=APT_ENV)
    if not res.ok:
        raise BackendError("installation apt échouée : " + (res.stdout.strip().splitlines() or ["?"])[-1])


def apt_remove(ctx: Context, packages: list[str], progress: Progress) -> None:
    res = ctx.runner.stream(["apt-get", "remove", "-y", *APT_OPTS, *packages],
                            _apt_progress_parser(progress, 5, 85), timeout=1800, env=APT_ENV)
    if not res.ok:
        raise BackendError("désinstallation apt échouée : " + (res.stdout.strip().splitlines() or ["?"])[-1])
    ctx.runner.run(["apt-get", "autoremove", "-y"], timeout=900, env=APT_ENV)


def apt_upgrade_packages(ctx: Context, packages: list[str], progress: Progress) -> None:
    apt_update(ctx, progress)
    res = ctx.runner.stream(["apt-get", "install", "-y", "--only-upgrade", *APT_OPTS, *packages],
                            _apt_progress_parser(progress, 10, 85), timeout=3600, env=APT_ENV)
    if not res.ok:
        raise BackendError("mise à jour apt échouée")


def _flatpak_parser(progress: Progress, base: int, span: int) -> Callable[[str], None]:
    def on_line(line: str) -> None:
        m = re.findall(r"(\d{1,3})%", line)
        if m:
            progress(base + int(span * min(int(m[-1]), 100) / 100), line.strip()[-120:])
    return on_line


def flathub_ensure(ctx: Context, progress: Progress) -> None:
    if "flathub" in flatpak_remotes(ctx):
        return
    repo = Path(FLATHUB_REPO_FILE)
    if not (ctx.paths.root / repo.relative_to("/")).exists() and str(ctx.paths.root) == "/":
        raise BackendError("fichier de dépôt Flathub absent")
    progress(3, "Ajout du dépôt Flathub (clé GPG incluse)")
    res = ctx.runner.run(["flatpak", "remote-add", "--system", "--if-not-exists", "flathub", FLATHUB_REPO_FILE], timeout=60)
    if not res.ok:
        raise BackendError("impossible d'ajouter Flathub : " + res.stderr.strip())


def flatpak_install(ctx: Context, ref: str, progress: Progress) -> None:
    flathub_ensure(ctx, progress)
    res = ctx.runner.stream(["flatpak", "install", "--system", "-y", "--noninteractive", "flathub", ref],
                            _flatpak_parser(progress, 5, 92), timeout=3600)
    if not res.ok:
        raise BackendError("installation flatpak échouée : " + (res.stdout.strip().splitlines() or ["?"])[-1])


def flatpak_remove(ctx: Context, ref: str, progress: Progress) -> None:
    res = ctx.runner.stream(["flatpak", "uninstall", "--system", "-y", "--noninteractive", ref],
                            _flatpak_parser(progress, 5, 85), timeout=1800)
    if not res.ok:
        raise BackendError("désinstallation flatpak échouée")
    ctx.runner.run(["flatpak", "uninstall", "--system", "-y", "--noninteractive", "--unused"], timeout=900)


def flatpak_update(ctx: Context, ref: str, progress: Progress) -> None:
    res = ctx.runner.stream(["flatpak", "update", "--system", "-y", "--noninteractive", ref],
                            _flatpak_parser(progress, 5, 92), timeout=3600)
    if not res.ok:
        raise BackendError("mise à jour flatpak échouée")
