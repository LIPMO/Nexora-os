"""Build and validate launch specifications.

The API builds a *launch spec* (argv + metadata). The session agent, which
runs inside the player's graphical session, re-validates every spec against
the same trusted definitions before executing it: only known emulators, known
Flatpak applications and allow-listed HTTPS cloud URLs can be started.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from ..paths import Paths
from ..store.catalog import Catalog
from . import library

CHROMIUM = "chromium"
CHROMIUM_FLAGS = ["--kiosk", "--start-fullscreen", "--no-first-run", "--noerrdialogs",
                  "--disable-translate", "--disable-session-crashed-bubble", "--password-store=basic",
                  "--autoplay-policy=no-user-gesture-required", "--enable-features=VaapiVideoDecoder"]
FLATPAK_ID_RE = re.compile(r"^[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-]+){2,}$")


class LaunchError(ValueError):
    pass


def load_cloud(paths: Paths) -> dict:
    return json.loads((paths.gaming_dir / "cloud-services.json").read_text("utf-8"))


def core_path(systems: dict, core: str) -> str:
    return f"{systems['core_dir']}/{core}"


def emulator_available(systems: dict, which=shutil.which, exists=lambda p: Path(p).exists()):
    def check(e: dict) -> bool:
        if e["type"] == "libretro":
            return bool(which("retroarch")) and exists(core_path(systems, e["core"]))
        return bool(which(e["command"][0]))
    return check


def retroarch_config_path(paths: Paths) -> Path:
    return paths.player_home / ".config/retroarch/retroarch.cfg"


def write_retroarch_config(paths: Paths, systems: dict) -> Path:
    """Create RetroArch defaults once; never overwrite the user's tuned config."""
    cfg = retroarch_config_path(paths)
    tpl = (paths.gaming_dir / "retroarch/retroarch.cfg.template").read_text()
    autoconf = paths.player_home / ".config/retroarch/autoconfig"
    autoconf.mkdir(parents=True, exist_ok=True)
    for f in (paths.gaming_dir / "retroarch/autoconfig").glob("*.cfg"):
        target = autoconf / f.name
        if not target.exists():
            target.write_text(f.read_text())
    if not cfg.exists():
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(tpl.format(autoconfig=autoconf, bios=paths.bios, saves=paths.saves,
                                  states=paths.states, core_dir=systems["core_dir"]))
    else:
        _ensure_keys(cfg, FAST_SAVE_KEYS)
    return cfg


# Saves are written while playing (not only when quitting), so a power cut loses seconds, not hours.
FAST_SAVE_KEYS = {"autosave_interval": "10", "savestate_auto_save": "true"}


def _ensure_keys(cfg: Path, keys: dict) -> None:
    """Add NEXORA's safety keys to an existing config without touching the user's other choices."""
    text = cfg.read_text(errors="replace")
    present = {line.split("=", 1)[0].strip() for line in text.splitlines() if "=" in line}
    missing = {k: v for k, v in keys.items() if k not in present}
    if missing:
        sep = "" if text.endswith("\n") or not text else "\n"
        cfg.write_text(text + sep + "".join(f'{k} = "{v}"\n' for k, v in missing.items()))


def game_spec(paths: Paths, gid: str, emulator_index: int | None = None, avail=None) -> dict:
    systems = library.load_systems(paths)
    game, rom = library.find_game(paths, gid, systems)
    sysdef = game["sysdef"]
    avail = avail or emulator_available(systems)
    emus = sysdef["emulators"]
    if emulator_index is not None:
        if not 0 <= emulator_index < len(emus):
            raise LaunchError("émulateur invalide")
        emus = [emus[emulator_index]]
    emu = next((e for e in emus if avail(e)), None)
    if emu is None:
        need = emus[0].get("store")
        raise LaunchError(f"aucun émulateur installé pour {sysdef['short']} (installez « {need} » depuis le Store)")
    missing = [b["file"] for b in sysdef.get("bios", []) if b["required"] and not (paths.bios / b["file"]).exists()]
    if missing:
        raise LaunchError("BIOS manquant : " + ", ".join(missing) + " (à placer dans Games/bios)")
    if emu["type"] == "libretro":
        cfg = retroarch_config_path(paths)  # written by the session agent (player) before launch
        argv = ["retroarch", "--fullscreen", "--config", str(cfg), "-L", core_path(systems, emu["core"]), str(rom)]
    else:
        argv = [a.format(rom=str(rom), bios=str(paths.bios), romdir=str(rom.parent)) for a in emu["command"]]
    return {"kind": "game", "item_id": gid, "title": game["title"], "system": sysdef["id"], "argv": argv}


def cloud_spec(paths: Paths, service_id: str) -> dict:
    svc = next((s for s in load_cloud(paths)["services"] if s["id"] == service_id), None)
    if svc is None:
        raise LaunchError("service inconnu")
    if svc["kind"] == "web":
        profile = paths.player_home / ".config/nexora/cloud" / svc["id"]
        argv = [CHROMIUM, f"--user-data-dir={profile}", *CHROMIUM_FLAGS, f"--app={svc['url']}"]
    elif svc["kind"] == "flatpak":
        argv = ["flatpak", "run", svc["app"], *svc.get("args", [])]
    else:
        argv = ["flatpak", "run", svc["app"]]
    return {"kind": "cloud", "item_id": svc["id"], "title": svc["name"], "argv": argv}


def app_spec(catalog: Catalog, app_id: str) -> dict:
    app = catalog.get(app_id)
    launch = app.get("launch")
    if not launch:
        raise LaunchError("cette application ne se lance pas depuis l'interface")
    if launch["type"] == "flatpak":
        argv = ["flatpak", "run", launch["app"], *launch.get("args", [])]
    else:
        argv = list(launch["command"])
    return {"kind": "app", "item_id": app_id, "title": app["name"], "argv": argv}


def validate_spec(spec: dict, paths: Paths, catalog: Catalog) -> list[str]:
    """Re-validate a spec inside the session agent. Returns the argv to run."""
    argv = spec.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and "\0" not in a for a in argv):
        raise LaunchError("commande invalide")
    systems = library.load_systems(paths)
    cloud = load_cloud(paths)
    prog = argv[0]
    roms = str(paths.roms.resolve())

    def under_roms(p: str) -> bool:
        try:
            return Path(p).resolve().is_relative_to(roms)
        except (OSError, ValueError):
            return False

    if prog == "retroarch":
        if "-L" not in argv:
            raise LaunchError("cœur manquant")
        core = argv[argv.index("-L") + 1]
        cores = {core_path(systems, e["core"]) for s in systems["systems"] for e in s["emulators"] if e["type"] == "libretro"}
        if core not in cores or not under_roms(argv[-1]):
            raise LaunchError("lancement RetroArch refusé")
        return argv
    standalone = {e["command"][0] for s in systems["systems"] for e in s["emulators"] if e["type"] == "standalone"}
    if prog in standalone:
        targets = [a.split("=", 1)[1] if a.startswith("--path=") else a for a in argv[1:]]
        if not any(t.startswith("/") and under_roms(t) for t in targets):
            raise LaunchError("lancement d'émulateur refusé")
        return argv
    if prog == "flatpak":
        if len(argv) < 3 or argv[1] != "run" or not FLATPAK_ID_RE.match(argv[2]):
            raise LaunchError("lancement flatpak refusé")
        allowed = {s["app"] for s in cloud["services"] if "app" in s}
        allowed |= {a["launch"]["app"] for a in catalog.apps.values() if a.get("launch", {}).get("type") == "flatpak"}
        if argv[2] not in allowed:
            raise LaunchError("application flatpak non autorisée")
        return argv
    if prog == CHROMIUM:
        apps = [a for a in argv if a.startswith("--app=")]
        urls = {s["url"] for s in cloud["services"] if s["kind"] == "web"}
        if len(apps) != 1 or apps[0][6:] not in urls:
            raise LaunchError("URL non autorisée")
        if any(a.startswith(("--remote-debugging", "--load-extension", "--disable-web-security")) for a in argv):
            raise LaunchError("option de navigateur refusée")
        return argv
    commands = {a["launch"]["command"][0]: a["launch"]["command"] for a in catalog.apps.values()
                if a.get("launch", {}).get("type") == "command"}
    if prog in commands and argv == commands[prog]:
        return argv
    raise LaunchError("programme non autorisé")
