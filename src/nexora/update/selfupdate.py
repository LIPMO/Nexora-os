"""NEXORA self-update: new versions of NEXORA itself (interface, store, fixes), delivered remotely.

Debian packages are updated by :mod:`nexora.update.manager` (apt). NEXORA's own package,
``nexora-core``, does not come from a Debian repository: it is published with each validated
GitHub release of the project (built, unit-tested and VM-tested by CI before publication).

Trust chain, checked here (runs in the root helper):

* only ``https://github.com/LIPMO/Nexora-os/releases/...`` is contacted; redirects are followed
  only to GitHub's release-asset hosts, with certificate verification;
* the manifest gives the version, file name, size and SHA-256 of the package; the download must
  match exactly;
* when a signing key is installed (``/usr/share/nexora/update-signers``), the manifest must also
  carry a valid OpenSSH signature (``ssh-keygen -Y verify``), else nothing is installed;
* a backup is made first, and the installation runs in its own systemd unit so that the restart
  of NEXORA's services during the upgrade cannot interrupt it.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from .. import __version__
from ..context import Context

REPO = "LIPMO/Nexora-os"
BASE = f"https://github.com/{REPO}/releases"
MANIFEST_URL = f"{BASE}/latest/download/nexora-update.json"
SIGNATURE_URL = MANIFEST_URL + ".sig"
ALLOWED_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
MAX_MANIFEST = 64 * 1024
MAX_PACKAGE = 64 * 1024**2
DEB_RE = re.compile(r"^nexora-core_(\d+\.\d+\.\d+)_all\.deb$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
NAMESPACE, IDENTITY = "nexora-update", "nexora-release"


class SelfUpdateError(RuntimeError):
    pass


class _PinnedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check_url(url: str) -> None:
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
        raise SelfUpdateError(f"source de mise à jour refusée : {u.hostname}")
    if u.hostname == "github.com" and not u.path.lower().startswith(f"/{REPO}/releases/".lower()):
        raise SelfUpdateError("source de mise à jour refusée")


def _open(url: str, timeout: float = 30):
    """HTTPS GET restricted to the project's GitHub releases (tests replace this function)."""
    _check_url(url)
    opener = urllib.request.build_opener(_PinnedRedirects())
    req = urllib.request.Request(url, headers={"User-Agent": f"nexora-update/{__version__}"})  # noqa: S310
    return opener.open(req, timeout=timeout)  # noqa: S310 - https only, hosts pinned by _check_url


def _fetch(url: str, limit: int) -> bytes:
    try:
        with _open(url) as r:
            data = r.read(limit + 1)
    except SelfUpdateError:
        raise
    except Exception as e:  # noqa: BLE001 - network errors of every kind
        if getattr(e, "code", None) == 404:
            raise SelfUpdateError("aucune version publiée pour le moment") from e
        raise SelfUpdateError("serveur de mises à jour injoignable : vérifiez la connexion Internet") from e
    if len(data) > limit:
        raise SelfUpdateError("réponse trop volumineuse")
    return data


def version_tuple(v: str) -> tuple[int, ...]:
    if not VERSION_RE.match(v):
        raise SelfUpdateError(f"version invalide : {v!r}")
    return tuple(int(x) for x in v.split("."))


def signers_file(ctx: Context) -> Path:
    return ctx.paths.share / "update-signers"


def signing_required(ctx: Context) -> bool:
    f = signers_file(ctx)
    return f.is_file() and any(l.strip() and not l.startswith("#") for l in f.read_text().splitlines())


def _verify_signature(ctx: Context, manifest: bytes) -> None:
    sig = _fetch(SIGNATURE_URL, 8192)
    with tempfile.NamedTemporaryFile(suffix=".sig") as f:
        f.write(sig)
        f.flush()
        res = ctx.runner.run(["ssh-keygen", "-Y", "verify", "-f", str(signers_file(ctx)), "-I", IDENTITY,
                              "-n", NAMESPACE, "-s", f.name], input=manifest.decode("utf-8", "replace"), timeout=30)
    if not res.ok:
        raise SelfUpdateError("signature de la mise à jour invalide : rien n'a été installé")


def parse_manifest(data: bytes) -> dict:
    try:
        m = json.loads(data)
    except ValueError as e:
        raise SelfUpdateError("description de mise à jour illisible") from e
    if not isinstance(m, dict):
        raise SelfUpdateError("description de mise à jour invalide")
    version, deb, sha, size = m.get("version"), m.get("deb"), m.get("sha256"), m.get("size")
    match = DEB_RE.match(deb) if isinstance(deb, str) else None
    if not isinstance(version, str) or not match or match.group(1) != version:
        raise SelfUpdateError("description de mise à jour invalide (version ou paquet)")
    version_tuple(version)
    if not isinstance(sha, str) or not re.match(r"^[0-9a-f]{64}$", sha):
        raise SelfUpdateError("description de mise à jour invalide (empreinte)")
    if not isinstance(size, int) or not 0 < size <= MAX_PACKAGE:
        raise SelfUpdateError("description de mise à jour invalide (taille)")
    notes = [str(n)[:300] for n in (m.get("notes") or []) if isinstance(n, str)][:30]
    return {"version": version, "deb": deb, "sha256": sha, "size": size, "notes": notes,
            "url": f"{BASE}/download/v{version}/{deb}"}


def check(ctx: Context) -> dict:
    """Latest published version, and whether it is newer than the running one."""
    raw = _fetch(MANIFEST_URL, MAX_MANIFEST)
    if signing_required(ctx):
        _verify_signature(ctx, raw)
    m = parse_manifest(raw)
    available = version_tuple(m["version"]) > version_tuple(__version__)
    return {"current": __version__, "latest": m["version"], "available": available, "notes": m["notes"],
            "size": m["size"], "signed": signing_required(ctx), "manifest": m}


def download(ctx: Context, m: dict, progress=lambda p, msg: None) -> Path:
    cache = ctx.paths.root / "var/cache/nexora"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / m["deb"]
    h = hashlib.sha256()
    done = 0
    try:
        with _open(m["url"], timeout=60) as r, open(str(target) + ".part", "wb") as out:
            while chunk := r.read(256 * 1024):
                done += len(chunk)
                if done > m["size"]:
                    raise SelfUpdateError("paquet plus gros qu'annoncé : téléchargement refusé")
                h.update(chunk)
                out.write(chunk)
                progress(10 + 50 * done // m["size"], "Téléchargement")
    except SelfUpdateError:
        Path(str(target) + ".part").unlink(missing_ok=True)
        raise
    except Exception as e:  # noqa: BLE001
        Path(str(target) + ".part").unlink(missing_ok=True)
        raise SelfUpdateError("téléchargement interrompu : réessayez") from e
    if done != m["size"] or h.hexdigest() != m["sha256"]:
        Path(str(target) + ".part").unlink(missing_ok=True)
        raise SelfUpdateError("le fichier téléchargé ne correspond pas à l'empreinte publiée : rien n'a été installé")
    Path(str(target) + ".part").replace(target)
    return target


def apply(ctx: Context, do_backup, progress=lambda p, msg: None, running_game: bool = False) -> dict:
    """Download, verify, back up and install the latest NEXORA version."""
    from .manager import preflight
    if running_game:
        raise SelfUpdateError("un jeu est en cours : la mise à jour se fera après la partie")
    progress(2, "Recherche de la nouvelle version")
    info = check(ctx)
    if not info["available"]:
        return {**info, "installed": False, "message": "NEXORA est déjà à jour"}
    pf = preflight(ctx)
    if pf["problems"]:
        raise SelfUpdateError("; ".join(pf["problems"]))
    deb = download(ctx, info["manifest"], progress)
    progress(65, "Sauvegarde avant mise à jour")
    do_backup()
    progress(80, f"Installation de NEXORA {info['latest']}")
    # A separate unit survives the restart of NEXORA's services triggered by the package scripts.
    res = ctx.runner.run(["systemd-run", "--wait", "--collect", "--quiet", "--unit=nexora-selfupdate",
                          "--setenv=DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y",
                          "-o", "Dpkg::Options::=--force-confold", str(deb)], timeout=1800)
    if not res.ok:
        raise SelfUpdateError("installation du paquet impossible : " + (res.stderr or res.stdout).strip()[-300:])
    for old in deb.parent.glob("nexora-core_*_all.deb"):
        if old != deb:
            old.unlink(missing_ok=True)
    progress(100, f"NEXORA {info['latest']} installé")
    return {**info, "installed": True, "reboot_recommended": True}
