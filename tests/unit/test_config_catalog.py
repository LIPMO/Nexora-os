import json

import pytest

from nexora.config import DEFAULTS, Settings, SettingsError
from nexora.store.catalog import Catalog, CatalogError, validate_app
from tests.conftest import REPO


def test_settings_defaults_and_atomic_update(tmp_path):
    f = tmp_path / "etc/settings.json"
    s = Settings(f)
    assert s.get()["language"] == DEFAULTS["language"]
    s.update({"theme": {"accent": "cyan"}})
    assert json.loads(f.read_text())["theme"]["accent"] == "cyan"
    assert Settings(f).get()["theme"]["wallpaper"] == "default"  # deep merge kept other keys
    assert not list(f.parent.glob(".settings.json.*"))  # no temp file left behind


@pytest.mark.parametrize("patch", [{"language": "xx"}, {"hostname": "Bad Host"}, {"theme": {"accent": "pink"}},
                                   {"theme": {"wallpaper": "../../etc/passwd"}}, {"home": {"tiles": ["nope"]}},
                                   {"server": {"admin_port": 80}}, {"unknown": 1}, {"backup": {"keep": 0}}])
def test_settings_validation(tmp_path, patch):
    with pytest.raises(SettingsError):
        Settings(tmp_path / "s.json").update(patch)


def test_corrupted_settings_fall_back(tmp_path):
    f = tmp_path / "s.json"
    f.write_text("{not json")
    assert Settings(f).get()["hostname"] == "nexora"
    assert (tmp_path / "s.corrupt").exists()


def test_shipped_catalog_is_valid():
    cat = Catalog(REPO / "store/catalog")
    assert len(cat.apps) >= 150
    from nexora.store.catalog import CATEGORIES
    assert list(cat.categories) == CATEGORIES                      # displayed in this order
    assert len([a for a in cat.apps.values() if a.get("featured")]) >= 8
    assert cat.resolve("moonlight") == ["flathub", "moonlight"]
    assert cat.resolve("core-snes9x") == ["retroarch", "core-snes9x"]
    assert "core-mgba" in cat.dependents("retroarch")
    assert [a["id"] for a in cat.search("moon")] == ["moonlight"]
    assert "supertuxkart" in [a["id"] for a in cat.search("KART")]
    assert "duckstation" in [a["id"] for a in cat.search("emulateur playstation")]   # accents, several words
    assert all(a.get("featured") for a in cat.search(featured=True))
    # every Flathub app depends on the flathub remote and launches through its own allow-listed id
    for a in cat.apps.values():
        if a["source"]["type"] == "flatpak":
            assert "flathub" in a.get("requires", []) and a["launch"]["app"] == a["source"]["ref"]


@pytest.mark.parametrize("bad", [
    {"id": "x y", "name": "n", "category": "gaming", "summary": "s", "source": {"type": "apt", "packages": ["a1"]}},
    {"id": "ok", "name": "n", "category": "gaming", "summary": "s", "source": {"type": "apt", "packages": ["rm -rf"]}},
    {"id": "ok", "name": "n", "category": "gaming", "summary": "s", "source": {"type": "flatpak", "remote": "evil", "ref": "a.b.c"}},
    {"id": "ok", "name": "n", "category": "gaming", "summary": "s", "source": {"type": "script", "url": "http://x"}},
    {"id": "ok", "name": "n", "category": "nope", "summary": "s", "source": {"type": "apt", "packages": ["aa"]}},
])
def test_catalog_rejects_unsafe_entries(bad):
    with pytest.raises(CatalogError):
        validate_app(bad)


def test_catalog_detects_cycles(tmp_path):
    apps = [{"id": "aa", "name": "A", "category": "system", "summary": "s", "source": {"type": "apt", "packages": ["aa"]}, "requires": ["bb"]},
            {"id": "bb", "name": "B", "category": "system", "summary": "s", "source": {"type": "apt", "packages": ["bb"]}, "requires": ["aa"]}]
    (tmp_path / "system.json").write_text(json.dumps({"category": "system", "name": "Système", "apps": apps}))
    with pytest.raises(CatalogError):
        Catalog(tmp_path)


def test_tv_settings_validation(tmp_path):
    import pytest as _pt

    from nexora.config import Settings, SettingsError
    st = Settings(tmp_path / "s.json")
    assert st.get()["tv"] == {"scale": 100, "overscan": 0, "screensaver_min": 10}
    assert st.update({"tv": {"scale": 120, "overscan": 3, "screensaver_min": 0}})["tv"]["scale"] == 120
    for bad in ({"scale": 101}, {"overscan": 9}, {"screensaver_min": 7}, {"overscan": "2"}):
        with _pt.raises(SettingsError):
            st.update({"tv": bad})


def test_moonlight_settings_validation(tmp_path):
    import pytest as _pt

    from nexora.config import Settings, SettingsError
    st = Settings(tmp_path / "s.json")
    ml = st.get()["moonlight"]
    assert ml["bitrate_kbps"] == 0 and ml["codec"] == "auto" and ml["vsync"] is True
    out = st.update({"moonlight": {"bitrate_kbps": 80000, "codec": "AV1", "yuv444": True, "fps": 144}})["moonlight"]
    assert (out["bitrate_kbps"], out["codec"], out["yuv444"], out["fps"]) == (80000, "AV1", True, 144)
    for bad in ({"bitrate_kbps": 151000}, {"bitrate_kbps": True}, {"codec": "h264"}, {"hdr": 1},
                {"fps": "60"}, {"audio": "mono"}, {"decoder": "fast"}):
        with _pt.raises(SettingsError):
            st.update({"moonlight": bad})
