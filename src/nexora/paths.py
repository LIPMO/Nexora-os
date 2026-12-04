"""Filesystem layout of NEXORA.

Every path is derived from a root (``NEXORA_ROOT``, default ``/``) so that the
whole stack can run in a sandbox directory during development and tests
without touching the real system.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Directory containing the source checkout (used as fallback for shared data).
_SRC_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Paths:
    root: Path
    share: Path

    @classmethod
    def from_env(cls) -> Paths:
        root = Path(os.environ.get("NEXORA_ROOT", "/"))
        share_env = os.environ.get("NEXORA_SHARE")
        if share_env:
            share = Path(share_env)
        elif (root / "usr/share/nexora/ui").is_dir():
            share = root / "usr/share/nexora"
        else:
            # Running from a source checkout.
            share = _SRC_ROOT
        return cls(root=root, share=share)

    def _r(self, p: str) -> Path:
        return self.root / p.lstrip("/")

    # --- configuration and state -------------------------------------------
    @property
    def etc(self) -> Path:
        return self._r("/etc/nexora")

    @property
    def settings_file(self) -> Path:
        return self.etc / "settings.json"

    @property
    def state(self) -> Path:
        return self._r("/var/lib/nexora")

    @property
    def db_file(self) -> Path:
        return self.state / "nexora.db"

    @property
    def backups(self) -> Path:
        return self.state / "backups"

    @property
    def tls_dir(self) -> Path:
        return self.etc / "tls"

    @property
    def run(self) -> Path:
        return self._r("/run/nexora")

    @property
    def helper_socket(self) -> Path:
        return self.run / "helper.sock"

    @property
    def session_run(self) -> Path:
        return self._r("/run/nexora-session")

    @property
    def session_socket(self) -> Path:
        return self.session_run / "session.sock"

    @property
    def vnc_run(self) -> Path:
        return self._r("/run/nexora-vnc")

    @property
    def log_dir(self) -> Path:
        return self._r("/var/log/nexora")

    # --- player data ----------------------------------------------------------
    @property
    def player_home(self) -> Path:
        return self._r("/home/player")

    @property
    def roms(self) -> Path:
        return self.player_home / "Games/roms"

    @property
    def bios(self) -> Path:
        return self.player_home / "Games/bios"

    @property
    def saves(self) -> Path:
        return self.player_home / "Games/saves"

    @property
    def states(self) -> Path:
        return self.player_home / "Games/states"

    @property
    def wallpapers(self) -> Path:
        return self.player_home / "Pictures/Wallpapers"

    # --- shared, read-only data (UI, catalog, definitions) ------------------
    @property
    def ui_dir(self) -> Path:
        return self.share / "ui"

    @property
    def admin_dir(self) -> Path:
        return self.share / "admin"

    @property
    def catalog_dir(self) -> Path:
        return self.share / "store/catalog"

    @property
    def gaming_dir(self) -> Path:
        return self.share / "gaming"

    # --- live system ------------------------------------------------------------
    @property
    def live_medium(self) -> Path:
        return self._r("/run/live/medium")

    @property
    def persistence_mount(self) -> Path:
        return self._r("/run/live/persistence")

    def ensure_runtime_dirs(self) -> None:
        for d in (self.etc, self.state, self.backups, self.log_dir):
            d.mkdir(parents=True, exist_ok=True)


def get_paths() -> Paths:
    return Paths.from_env()
