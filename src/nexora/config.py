"""Persistent settings (``/etc/nexora/settings.json``).

Settings are deep-merged with defaults, validated, and written atomically
(write to temp file + fsync + rename) so that an unexpected power loss never
leaves a truncated file behind.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

ACCENTS = {
    "green": "#22e07a",
    "emerald": "#10b981",
    "cyan": "#22d3ee",
    "violet": "#a78bfa",
    "orange": "#fb923c",
    "red": "#f43f5e",
}

HOME_TILES = ["games", "cloud", "moonlight", "store", "settings", "admin"]

DEFAULTS: dict[str, Any] = {
    "language": "fr",
    "hostname": "nexora",
    "timezone": "Europe/Paris",
    "theme": {"accent": "green", "wallpaper": "default", "animations": True},
    "home": {"tiles": list(HOME_TILES), "show_clock": True},
    # TV: interface size (%), overscan margin (% of the screen), screensaver delay (min, 0 = off)
    "tv": {"scale": 100, "overscan": 0, "screensaver_min": 10},
    "console": {"can_install": True, "admin_timeout_min": 10},
    "server": {"admin_enabled": True, "admin_port": 8443, "lan_only": True},
    "remote": {"ssh": False, "vnc": False, "vnc_allow_control": False},
    "backup": {"auto": True, "keep": 8},
    # NEXORA itself: install new validated versions automatically (when no game is running).
    "updates": {"auto_nexora": True},
    "performance": {"profile": "auto"},
    "controller": {
        "swap_ab": False,
        "deadzone": 0.35,
        "active_profile": "xbox",
        "profiles": {
            "xbox": {"accept": 0, "back": 1, "options": 2, "admin": 3,
                     "lb": 4, "rb": 5, "view": 8, "menu": 9, "guide": 16},
        },
    },
    "moonlight": {"hosts": [], "resolution": "1080", "fps": 60, "bitrate_kbps": 0, "audio": "stereo",
                  "codec": "auto", "decoder": "auto", "hdr": False, "yuv444": False, "vsync": True,
                  "frame_pacing": False, "game_optimization": True, "audio_on_host": False,
                  "multi_controller": True, "performance_overlay": False, "quit_after": False},
    "setup": {"done": False, "completed_steps": []},
}

# Moonlight stream settings (moonlight-qt command-line options). bitrate_kbps 0 = automatic.
ML_RESOLUTIONS = ("720", "1080", "1440", "2160")
ML_FPS = (30, 60, 90, 120, 144)
ML_AUDIO = ("stereo", "5.1-surround", "7.1-surround")
ML_CODECS = ("auto", "H.264", "HEVC", "AV1")
ML_DECODERS = ("auto", "hardware", "software")
ML_TOGGLES = ("hdr", "yuv444", "vsync", "frame_pacing", "game_optimization", "audio_on_host",
              "multi_controller", "performance_overlay", "quit_after")
ML_MAX_BITRATE = 150000


def validate_moonlight(ml: dict) -> None:
    if str(ml.get("resolution")) not in ML_RESOLUTIONS:
        raise SettingsError("résolution Moonlight invalide")
    if ml.get("fps") not in ML_FPS or isinstance(ml.get("fps"), bool):
        raise SettingsError("fréquence d'images Moonlight invalide")
    b = ml.get("bitrate_kbps")
    if not isinstance(b, int) or isinstance(b, bool) or not (b == 0 or 500 <= b <= ML_MAX_BITRATE):
        raise SettingsError("débit Moonlight invalide (0 = automatique, sinon 500 à 150000 kb/s)")
    if ml.get("audio") not in ML_AUDIO:
        raise SettingsError("configuration audio Moonlight invalide")
    if ml.get("codec") not in ML_CODECS:
        raise SettingsError("codec vidéo Moonlight invalide")
    if ml.get("decoder") not in ML_DECODERS:
        raise SettingsError("décodeur Moonlight invalide")
    for k in ML_TOGGLES:
        if not isinstance(ml.get(k), bool):
            raise SettingsError(f"réglage Moonlight invalide : {k}")


_HOSTNAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
LANGUAGES = ("fr", "en")
PROFILES = ("auto", "light", "performance")
TV_SCALES = (80, 90, 100, 110, 120, 135, 150)
SCREENSAVER_MIN = (0, 5, 10, 20, 30, 60)


class SettingsError(ValueError):
    pass


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def validate(s: dict) -> dict:
    if s["language"] not in LANGUAGES:
        raise SettingsError(f"langue inconnue: {s['language']}")
    if not _HOSTNAME_RE.match(str(s["hostname"])):
        raise SettingsError("nom d'hôte invalide")
    if s["theme"]["accent"] not in ACCENTS:
        raise SettingsError("couleur d'accent inconnue")
    if not re.match(r"^[A-Za-z0-9_\-./]{1,64}$", str(s["theme"]["wallpaper"])) or ".." in s["theme"]["wallpaper"]:
        raise SettingsError("fond d'écran invalide")
    tiles = s["home"]["tiles"]
    if not isinstance(tiles, list) or any(t not in HOME_TILES for t in tiles):
        raise SettingsError("tuiles d'accueil invalides")
    if s["performance"]["profile"] not in PROFILES:
        raise SettingsError("profil de performance inconnu")
    port = s["server"]["admin_port"]
    if not isinstance(port, int) or not (1024 <= port <= 65535):
        raise SettingsError("port d'administration invalide")
    keep = s["backup"]["keep"]
    if not isinstance(keep, int) or not (1 <= keep <= 50):
        raise SettingsError("nombre de sauvegardes conservées invalide (1-50)")
    dz = s["controller"]["deadzone"]
    if not isinstance(dz, (int, float)) or not (0.05 <= dz <= 0.9):
        raise SettingsError("zone morte invalide")
    if not isinstance(s["updates"]["auto_nexora"], bool):
        raise SettingsError("réglage de mise à jour invalide")
    validate_moonlight(s["moonlight"])
    tv = s["tv"]
    if not isinstance(tv["scale"], int) or tv["scale"] not in TV_SCALES:
        raise SettingsError("taille d'interface invalide")
    if not isinstance(tv["overscan"], int) or not (0 <= tv["overscan"] <= 8):
        raise SettingsError("marge d'écran invalide (0 à 8 %)")
    if not isinstance(tv["screensaver_min"], int) or tv["screensaver_min"] not in SCREENSAVER_MIN:
        raise SettingsError("délai d'écran de veille invalide")
    tz = str(s["timezone"])
    if not re.match(r"^[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}$", tz):
        raise SettingsError("fuseau horaire invalide")
    return s


def atomic_write(path: Path, data: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        dfd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class Settings:
    """Thread-safe settings store."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._mtime = self._stat()
        self._data = self._load()

    def _stat(self) -> float:
        try:
            return self.path.stat().st_mtime_ns
        except OSError:
            return 0

    def _refresh(self) -> None:
        """Reload when another process (console/dashboard) changed the file."""
        m = self._stat()
        if m != self._mtime:
            self._mtime = m
            self._data = self._load()

    def _load(self) -> dict:
        data: dict = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text("utf-8"))
                if not isinstance(data, dict):
                    data = {}
            except (OSError, json.JSONDecodeError):
                # Corrupted file: keep a copy for diagnosis, fall back to defaults.
                try:
                    self.path.replace(self.path.with_suffix(".corrupt"))
                except OSError:
                    pass
                data = {}
        merged = deep_merge(DEFAULTS, data)
        try:
            return validate(merged)
        except SettingsError:
            return copy.deepcopy(DEFAULTS)

    def get(self) -> dict:
        with self._lock:
            self._refresh()
            return copy.deepcopy(self._data)

    def section(self, name: str) -> Any:
        with self._lock:
            self._refresh()
            return copy.deepcopy(self._data[name])

    def update(self, patch: dict) -> dict:
        unknown = set(patch) - set(DEFAULTS)
        if unknown:
            raise SettingsError(f"clés inconnues: {', '.join(sorted(unknown))}")
        with self._lock:
            self._refresh()
            new = validate(deep_merge(self._data, patch))
            atomic_write(self.path, json.dumps(new, indent=2, ensure_ascii=False).encode())
            self._data = new
            self._mtime = self._stat()
            return copy.deepcopy(new)

    def reload(self) -> None:
        with self._lock:
            self._mtime = self._stat()
            self._data = self._load()
