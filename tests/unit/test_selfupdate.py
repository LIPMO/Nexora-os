import hashlib
import io
import json

import pytest

from nexora.runner import Result
from nexora.update import selfupdate as su

DEB = b"!<arch>\nfake nexora-core package" * 100


def manifest(version="9.0.0", data=DEB, **kw):
    m = {"version": version, "deb": f"nexora-core_{version}_all.deb", "size": len(data),
         "sha256": hashlib.sha256(data).hexdigest(), "notes": ["Moonlight corrigé", "Interface télé"]}
    m.update(kw)
    return json.dumps(m).encode()


@pytest.fixture
def web(monkeypatch):
    files = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(url, timeout=30):
        su._check_url(url)
        if url not in files:
            err = OSError("404")
            err.code = 404
            raise err
        return Resp(files[url])
    monkeypatch.setattr(su, "_open", fake_open)
    return files


def publish(web, version="9.0.0", data=DEB, **kw):
    web[su.MANIFEST_URL] = manifest(version, data, **kw)
    web[f"{su.BASE}/download/v{version}/nexora-core_{version}_all.deb"] = data


def test_only_project_releases_are_contacted():
    su._check_url("https://github.com/LIPMO/Nexora-os/releases/latest/download/nexora-update.json")
    su._check_url("https://objects.githubusercontent.com/github-production-release-asset/x")
    for bad in ("http://github.com/LIPMO/Nexora-os/releases/x", "https://github.com/evil/repo/releases/x",
                "https://example.com/nexora-core.deb", "https://github.com/LIPMO/Nexora-os/raw/main/x"):
        with pytest.raises(su.SelfUpdateError):
            su._check_url(bad)


def test_check_reports_newer_version(ctx, web):
    publish(web)
    info = su.check(ctx)
    assert info["available"] and info["latest"] == "9.0.0" and info["notes"][0] == "Moonlight corrigé"
    publish(web, "0.0.1")
    assert not su.check(ctx)["available"]


def test_check_without_release_or_network(ctx, web):
    with pytest.raises(su.SelfUpdateError, match="aucune version"):
        su.check(ctx)


@pytest.mark.parametrize("bad", [
    {"deb": "evil_9.0.0_all.deb"}, {"deb": "nexora-core_8.0.0_all.deb"}, {"sha256": "abc"},
    {"size": 10**9}, {"version": "9.0"}])
def test_invalid_manifests_are_refused(ctx, web, bad):
    publish(web, **bad)
    with pytest.raises(su.SelfUpdateError):
        su.check(ctx)


def test_apply_downloads_verifies_backs_up_and_installs(ctx, runner, web):
    publish(web)
    ctx.paths.etc.mkdir(parents=True, exist_ok=True)
    (ctx.paths.etc / "installed").write_text("{}")              # installed system: no persistence needed
    backups = []
    res = su.apply(ctx, lambda: backups.append(1))
    assert res["installed"] and backups == [1]
    inst = next(c for c in runner.calls if c[0] == "systemd-run")
    assert "--wait" in inst and inst[-1].endswith("nexora-core_9.0.0_all.deb") and "apt-get" in inst
    assert (ctx.paths.root / "var/cache/nexora/nexora-core_9.0.0_all.deb").read_bytes() == DEB


def test_apply_refuses_tampered_package(ctx, runner, web):
    publish(web)
    web[f"{su.BASE}/download/v9.0.0/nexora-core_9.0.0_all.deb"] = DEB[:-1] + b"X"
    ctx.paths.etc.mkdir(parents=True, exist_ok=True)
    (ctx.paths.etc / "installed").write_text("{}")
    with pytest.raises(su.SelfUpdateError, match="empreinte"):
        su.apply(ctx, lambda: None)
    assert not any(c[0] == "systemd-run" for c in runner.calls)
    assert not list((ctx.paths.root / "var/cache/nexora").glob("*.deb"))


def test_apply_waits_for_the_end_of_the_game(ctx, web):
    publish(web)
    with pytest.raises(su.SelfUpdateError, match="jeu"):
        su.apply(ctx, lambda: None, running_game=True)


def test_signature_required_when_a_key_is_installed(ctx, runner, web, tmp_path, monkeypatch):
    publish(web)
    signers = tmp_path / "update-signers"
    monkeypatch.setattr(su, "signers_file", lambda c: signers)
    signers.write_text('nexora-release namespaces="nexora-update" ssh-ed25519 AAAAtest\n')
    with pytest.raises(su.SelfUpdateError, match="aucune version"):    # no .sig published
        su.check(ctx)
    web[su.SIGNATURE_URL] = b"-----BEGIN SSH SIGNATURE-----\nx\n-----END SSH SIGNATURE-----\n"
    runner.on(["ssh-keygen", "-Y", "verify"], Result(255, "", "Could not verify signature"))
    with pytest.raises(su.SelfUpdateError, match="signature"):
        su.check(ctx)
    runner.on(["ssh-keygen", "-Y", "verify"], "Good \"nexora-update\" signature")
    assert su.check(ctx)["signed"]
