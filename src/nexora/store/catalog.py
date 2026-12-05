"""Catalog loading and validation.

The catalog is shipped read-only in ``/usr/share/nexora/store/catalog``. The
privileged helper resolves application IDs to package names itself, from this
trusted catalog: callers can only ask for catalog IDs, never arbitrary
package names.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
PKG_RE = re.compile(r"^[a-z0-9][a-z0-9+.\-]{1,80}$")
FLATPAK_RE = re.compile(r"^[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-]+){2,}$")
CATEGORIES = ["gaming", "games", "emulators", "multimedia", "creation", "communication", "internet",
              "network", "administration", "utilities", "system", "personalization"]


def _fold(text: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


class CatalogError(ValueError):
    pass


def validate_app(app: dict) -> None:
    for k in ("id", "name", "category", "summary", "source"):
        if k not in app:
            raise CatalogError(f"{app.get('id', '?')}: champ manquant '{k}'")
    if not ID_RE.match(app["id"]):
        raise CatalogError(f"identifiant invalide: {app['id']}")
    if app["category"] not in CATEGORIES:
        raise CatalogError(f"{app['id']}: catégorie inconnue")
    src = app["source"]
    t = src.get("type")
    if t == "apt":
        pk = src.get("packages") or []
        if not pk or not all(PKG_RE.match(p) for p in pk):
            raise CatalogError(f"{app['id']}: paquets apt invalides")
    elif t == "flatpak":
        if src.get("remote") != "flathub" or not FLATPAK_RE.match(src.get("ref", "")):
            raise CatalogError(f"{app['id']}: référence flatpak invalide")
    elif t == "flatpak-remote":
        if src.get("remote") != "flathub":
            raise CatalogError(f"{app['id']}: dépôt flatpak inconnu")
    else:
        raise CatalogError(f"{app['id']}: type de source inconnu '{t}'")
    launch = app.get("launch")
    if launch:
        if launch.get("type") == "flatpak" and not FLATPAK_RE.match(launch.get("app", "")):
            raise CatalogError(f"{app['id']}: lancement flatpak invalide")
        if launch.get("type") == "command":
            cmd = launch.get("command") or []
            if not cmd or not re.match(r"^[a-z0-9][a-z0-9._+-]*$", cmd[0]):
                raise CatalogError(f"{app['id']}: commande de lancement invalide")


class Catalog:
    def __init__(self, directory: Path):
        self.directory = directory
        self.apps: dict[str, dict] = {}
        self.categories: dict[str, str] = {}
        self.load()

    def load(self) -> None:
        apps, cats = {}, {}
        for f in sorted(self.directory.glob("*.json")):
            data = json.loads(f.read_text("utf-8"))
            cats[data["category"]] = data["name"]
            for app in data["apps"]:
                validate_app(app)
                if app["id"] in apps:
                    raise CatalogError(f"identifiant dupliqué: {app['id']}")
                apps[app["id"]] = app
        for app in apps.values():
            for dep in app.get("requires", []):
                if dep not in apps:
                    raise CatalogError(f"{app['id']}: dépendance inconnue '{dep}'")
        order = {c: i for i, c in enumerate(CATEGORIES)}
        self.apps = apps
        self.categories = dict(sorted(cats.items(), key=lambda kv: order.get(kv[0], 99)))
        self._check_cycles()

    def _check_cycles(self) -> None:
        for app_id in self.apps:
            self.resolve(app_id)

    def get(self, app_id: str) -> dict:
        app = self.apps.get(app_id)
        if app is None:
            raise CatalogError("application inconnue")
        return app

    def resolve(self, app_id: str) -> list[str]:
        """Return install order (dependencies first) for ``app_id``."""
        order: list[str] = []
        visiting: set[str] = set()

        def visit(a: str) -> None:
            if a in order:
                return
            if a in visiting:
                raise CatalogError(f"dépendance circulaire autour de '{a}'")
            visiting.add(a)
            for d in self.get(a).get("requires", []):
                visit(d)
            visiting.discard(a)
            order.append(a)

        visit(app_id)
        return order

    def dependents(self, app_id: str) -> list[str]:
        return [a["id"] for a in self.apps.values() if app_id in a.get("requires", [])]

    def search(self, query: str = "", category: str | None = None, featured: bool = False) -> list[dict]:
        """Case- and accent-insensitive search on name, summary, id and category name."""
        q = _fold(query.strip())
        order = {c: i for i, c in enumerate(CATEGORIES)}
        out = []
        for app in self.apps.values():
            if category and app["category"] != category:
                continue
            if featured and not app.get("featured"):
                continue
            hay = _fold(f"{app['name']} {app['summary']} {app['id']} {self.categories.get(app['category'], '')}")
            if q and not all(w in hay for w in q.split()):
                continue
            out.append(app)
        return sorted(out, key=lambda a: (order.get(a["category"], 99), a["name"].lower()))
