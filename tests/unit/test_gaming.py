import io

import pytest

from nexora.gaming import launch, library, moonlight
from nexora.store.catalog import Catalog
from tests.conftest import REPO


@pytest.fixture
def roms(paths):
    systems = library.load_systems(paths)
    library.ensure_dirs(paths, systems)
    (paths.roms / "snes/Legend of Zelda, The - A Link to the Past (USA).sfc").write_bytes(b"x" * 10)
    (paths.roms / "snes/notes.txt").write_text("ignored")
    (paths.roms / "psx/Game (Europe).cue").write_text("FILE")
    return systems


def always(e):
    return True


def test_clean_title():
    assert library.clean_title("Legend of Zelda, The - A Link to the Past (USA) [!].sfc") == "The Legend of Zelda - A Link to the Past"
    assert library.clean_title("Sonic_the_Hedgehog (Rev 1).md") == "Sonic the Hedgehog"


def test_scan_finds_games_and_bios_status(paths, roms):
    lib = library.scan(paths, roms, always)
    snes = next(s for s in lib["systems"] if s["id"] == "snes")
    assert snes["count"] == 1 and snes["games"][0]["title"].startswith("The Legend of Zelda")
    psx = next(s for s in lib["systems"] if s["id"] == "psx")
    assert set(psx["bios_missing"]) == {"scph5500.bin", "scph5501.bin", "scph5502.bin"}


def test_bios_md5_verification(paths, roms):
    (paths.bios / "scph5501.bin").write_bytes(b"not the real bios")
    psx = next(s for s in library.scan(paths, roms, always)["systems"] if s["id"] == "psx")
    entry = next(b for b in psx["bios"] if b["file"] == "scph5501.bin")
    assert entry["present"] and entry["valid"] is False


def test_retroarch_spec_and_config(paths, roms):
    gid = library.scan(paths, roms, always)["systems"][1]["games"][0]["id"]
    spec = launch.game_spec(paths, gid, avail=always)
    assert spec["argv"][0] == "retroarch" and spec["argv"][-1].endswith(".sfc")
    assert "/usr/lib/x86_64-linux-gnu/libretro/snes9x_libretro.so" in spec["argv"]
    assert spec["argv"][3] == str(launch.retroarch_config_path(paths))
    systems = library.load_systems(paths)
    cfg = launch.write_retroarch_config(paths, systems).read_text()
    assert f'system_directory = "{paths.bios}"' in cfg and 'autosave_interval = "10"' in cfg
    cat = Catalog(REPO / "store/catalog")
    assert launch.validate_spec(spec, paths, cat) == spec["argv"]


def test_missing_bios_blocks_psx(paths, roms):
    psx = next(s for s in library.scan(paths, roms, always)["systems"] if s["id"] == "psx")
    with pytest.raises(launch.LaunchError):
        launch.game_spec(paths, psx["games"][0]["id"], avail=always)


def test_no_emulator_points_to_store(paths, roms):
    gid = next(s for s in library.scan(paths, roms, always)["systems"] if s["id"] == "snes")["games"][0]["id"]
    with pytest.raises(launch.LaunchError) as e:
        launch.game_spec(paths, gid, avail=lambda e: False)
    assert "Store" in str(e.value)


@pytest.mark.parametrize("argv", [
    ["bash", "-c", "rm -rf /"],
    ["retroarch", "-L", "/tmp/evil.so", "/home/player/Games/roms/snes/a.sfc"],
    ["retroarch", "-L", "/usr/lib/x86_64-linux-gnu/libretro/snes9x_libretro.so", "/etc/passwd"],
    ["flatpak", "run", "org.evil.App"],
    ["chromium", "--app=https://evil.example"],
    ["chromium", "--app=https://www.xbox.com/play", "--remote-debugging-port=9222"],
    ["mupen64plus", "--fullscreen", "/etc/shadow"],
])
def test_session_agent_validation_rejects(paths, argv):
    cat = Catalog(REPO / "store/catalog")
    with pytest.raises(launch.LaunchError):
        launch.validate_spec({"argv": argv}, paths, cat)


def test_cloud_specs_are_valid(paths):
    cat = Catalog(REPO / "store/catalog")
    for sid in ("xbox", "geforcenow", "steam", "steamlink", "moonlight"):
        spec = launch.cloud_spec(paths, sid)
        assert launch.validate_spec(spec, paths, cat)
    xbox = launch.cloud_spec(paths, "xbox")
    assert any(a.startswith("--user-data-dir=") and a.endswith("cloud/xbox") for a in xbox["argv"])


def test_import_rom_and_bios(paths, roms):
    dest = library.import_file(paths, "gba", "../../Pokemon (FR).gba", io.BytesIO(b"rom"))
    assert dest.parent == paths.roms / "gba" and dest.name == "Pokemon (FR).gba"
    with pytest.raises(library.LibraryError):
        library.import_file(paths, "gba", "virus.exe", io.BytesIO(b"x"))
    with pytest.raises(library.LibraryError):
        library.import_file(paths, "gba", "random.bin", io.BytesIO(b"x"), kind="bios")
    assert library.import_file(paths, "psx", "scph5501.bin", io.BytesIO(b"b"), kind="bios").exists()


def test_moonlight_specs(paths):
    assert moonlight.pair_argv("192.168.1.10", "1234")[3:] == ["pair", "192.168.1.10", "--pin", "1234"]
    spec = moonlight.stream_spec("gaming-pc.local", "Desktop", {"resolution": "720", "fps": 60, "bitrate_kbps": 10000})
    assert "1280x720" in spec["argv"]
    assert launch.validate_spec(spec, paths, Catalog(REPO / "store/catalog"))
    for bad in ("-o evil", "a;b", ""):
        with pytest.raises(moonlight.MoonlightError):
            moonlight.check_address(bad)
    with pytest.raises(moonlight.MoonlightError):
        moonlight.stream_spec("host", "Desktop", {"fps": 1000})
    assert moonlight.parse_app_list("Name, ID\nDesktop, 1\n\"Steam\", 2\n") == ["Desktop", "Steam"]


def test_moonlight_discovery(ctx, runner):
    runner.on(["avahi-browse"], "+;eth0;IPv4;PC;_nvstream._tcp;local\n=;eth0;IPv4;PC;_nvstream._tcp;local;pc.local;192.168.1.30;47989;\"a\"\n")
    assert moonlight.discover(ctx) == [{"name": "PC", "address": "192.168.1.30", "port": 47989}]


def test_fast_save_keys_added_to_existing_config_without_overwriting(paths, roms):
    systems = library.load_systems(paths)
    cfg = launch.retroarch_config_path(paths)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text('video_driver = "vulkan"\nsavestate_auto_save = "false"')       # user's own choices
    launch.write_retroarch_config(paths, systems)
    text = cfg.read_text()
    assert 'video_driver = "vulkan"' in text and 'savestate_auto_save = "false"' in text
    assert text.count("autosave_interval") == 1 and 'autosave_interval = "10"' in text
    launch.write_retroarch_config(paths, systems)
    assert cfg.read_text() == text                                                   # idempotent


def test_moonlight_app_list_plain_and_csv():
    assert moonlight.list_argv("192.168.1.30")[-1] == "192.168.1.30"          # no --csv (cover lookups stall)
    assert moonlight.parse_app_list("Desktop\nSteam Big Picture\nJeux, vidéos & co\n") == \
        ["Desktop", "Steam Big Picture", "Jeux, vidéos & co"]
    csv_out = 'Name, ID, HDR Support, App Collection Game, Hidden, Direct Launch, Boxart URL\n' \
              '"Desktop",1,false,false,false,false,"file:///x"\n"Jeux, vidéos",2,true,false,false,false,""\n'
    assert moonlight.parse_app_list(csv_out) == ["Desktop", "Jeux, vidéos"]


def test_moonlight_list_errors_are_explained():
    msg, paired = moonlight.explain_list_error({"returncode": 255, "stdout": "", "stderr":
        "Computer GAMING-PC has not been paired. Please open Moonlight to pair before retrieving games list."})
    assert "appairé" in msg and paired is False
    msg, paired = moonlight.explain_list_error({"returncode": 255, "stdout": "", "stderr": "Failed to connect to 10.0.0.5"})
    assert "introuvable" in msg and paired is None
    assert "Store" in moonlight.explain_list_error({"returncode": 1, "stdout": "",
        "stderr": "error: app/com.moonlight_stream.Moonlight/x86_64/master not installed"})[0]
