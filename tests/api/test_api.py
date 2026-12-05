import time

import pytest
from fastapi.testclient import TestClient


def wait_job(client, job_id, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.05)
    raise AssertionError("job timeout")


def setup_admin(console):
    r = console.post("/api/setup/admin", json={"username": "admin", "password": "Sup3r-Secret", "pin": "2580"})
    assert r.status_code == 200, r.text


# --- console (TV) mode ----------------------------------------------------------
def test_health_and_security_headers(console):
    r = console.get("/api/health")
    assert r.json()["ok"] is True and r.json()["mode"] == "console" and r.json()["version"]
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_console_serves_ui(console):
    r = console.get("/")
    assert r.status_code == 200 and "NEXORA" in r.text


def test_console_rejects_non_loopback(ctx, session):
    from nexora.helper.client import InProcessHelper
    from nexora.server.app import create_app
    from nexora.server.state import AppState
    st = AppState.create("console", ctx, helper=InProcessHelper(ctx), session=session)
    c = TestClient(create_app(st), client=("192.168.1.66", 1234))
    assert c.get("/api/system/overview").status_code == 403


def test_first_boot_wizard(console):
    st = console.get("/api/setup/status").json()
    assert not st["done"] and not st["has_admin"]
    assert console.post("/api/setup/complete").status_code == 400  # admin required first
    assert console.post("/api/setup/admin", json={"username": "admin", "password": "Sup3r-Secret"}).status_code == 400  # PIN
    setup_admin(console)
    assert console.post("/api/setup/admin", json={"username": "x2", "password": "Sup3r-Secret", "pin": "2580"}).status_code == 409
    assert console.post("/api/setup/step/language").status_code == 200
    assert console.post("/api/setup/complete").status_code == 200
    assert console.get("/api/setup/status").json()["done"]
    # the SSH account password was synchronised through the helper (stdin, not argv)
    assert ("account.sync_password", {"password": "Sup3r-Secret"}) in console.nx.helper.calls


def test_console_permissions_and_pin_elevation(console):
    setup_admin(console)
    assert console.get("/api/system/services").status_code == 200        # read OK
    r = console.post("/api/system/services/ssh.service", json={"enabled": True})
    assert r.status_code == 403 and "Y" in r.json()["detail"]
    assert console.post("/api/auth/pin", json={"pin": "0000"}).status_code == 401
    tok = console.post("/api/auth/pin", json={"pin": "2580"}).json()["token"]
    me = console.get("/api/auth/me", headers={"X-Nexora-Token": tok}).json()
    assert me["user"]["elevated"] and "admin" in me["user"]["permissions"]
    r = console.post("/api/system/services/ssh.service", json={"enabled": True}, headers={"X-Nexora-Token": tok})
    assert r.status_code == 200


def test_personal_settings_vs_admin_settings(console):
    assert console.patch("/api/settings", json={"theme": {"accent": "violet"}}).status_code == 200
    assert console.get("/api/settings").json()["settings"]["theme"]["accent"] == "violet"
    assert console.patch("/api/settings", json={"hostname": "evil"}).status_code == 403
    assert console.patch("/api/settings", json={"theme": {"accent": "nope"}}).status_code == 400


def test_overview_has_real_metrics(console):
    o = console.get("/api/system/overview").json()
    assert o["memory"]["total"] > 0 and "percent" in o["cpu"] and o["product"] == "NEXORA OS"


def test_power_requires_confirmation(console):
    assert console.post("/api/system/power", json={"action": "reboot"}).status_code == 428
    assert console.post("/api/system/power", json={"action": "format", "confirm": True}).status_code == 400


def test_disks_and_persistence_endpoints(console):
    d = console.get("/api/system/disks").json()["disks"]
    assert {x["role"] for x in d} == {"boot", "internal", "external"}
    p = console.get("/api/system/persistence").json()
    assert p["can_create"] and p["boot_disk"] == "/dev/sda"


def test_network_endpoints(console):
    assert console.get("/api/network/status").json()["connectivity"] == "full"
    nets = console.get("/api/network/wifi").json()["networks"]
    assert nets and all("password" not in n and "psk" not in n for n in nets)
    r = console.post("/api/network/wifi/connect", json={"ssid": "Maison", "password": "tr0p-S3cret!"})
    assert r.status_code == 200 and r.json()["connected"]
    diag = console.get("/api/network/diagnose").json()
    assert [s["name"] for s in diag["steps"]][0] == "Interface réseau"


def test_store_install_job_and_history(console, runner):
    runner.on(["apt-get", "install"], "pmstatus:libretro-snes9x:100:Installé\n")
    cat = console.get("/api/store/catalog", params={"category": "emulators"}).json()
    assert any(a["id"] == "core-snes9x" and not a["installed"] for a in cat["apps"])
    job = console.post("/api/store/apps/core-snes9x/install").json()
    j = wait_job(console, job["id"])
    assert j["status"] == "done", j
    hist = console.get("/api/store/history").json()["history"]
    assert hist[0]["app_id"] == "core-snes9x" and hist[0]["status"] == "done"
    detail = console.get("/api/store/apps/core-snes9x").json()
    assert detail["dependencies"][0]["id"] == "retroarch"


def test_store_remove_needs_confirm(console):
    assert console.post("/api/store/apps/htop/remove").status_code == 428
    assert console.post("/api/store/apps/nope/install").status_code == 404


def test_library_launch_and_session(console, paths, session):
    (paths.roms / "gba").mkdir(parents=True, exist_ok=True)
    lib = console.get("/api/games/library").json()  # creates folders
    (paths.roms / "nes/Super Game (France).nes").write_bytes(b"n")
    lib = console.get("/api/games/library").json()
    nes = next(s for s in lib["systems"] if s["id"] == "nes")
    gid = nes["games"][0]["id"]
    r = console.post(f"/api/games/{gid}/launch")
    # retroarch/core are not installed on the test host: launch must explain why
    if r.status_code == 400:
        assert "Store" in r.json()["detail"]
    else:
        assert session.calls[-1][0] == "launch"
    assert console.post(f"/api/games/{gid}/favorite", json={"favorite": True}).status_code == 200


def test_cloud_launch_goes_through_session(console, session):
    services = console.get("/api/cloud/services").json()["services"]
    assert {s["id"] for s in services} >= {"xbox", "geforcenow", "steam", "moonlight"}
    r = console.post("/api/cloud/xbox/launch")
    assert r.status_code == 200
    op, kw = session.calls[-1]
    assert op == "launch" and "--app=https://www.xbox.com/play" in kw["spec"]["argv"]
    assert console.get("/api/games/recent").json()["recent"][0]["item_id"] == "xbox"
    assert console.post("/api/session/stop").json()["stopped"]


def test_moonlight_host_pair_list_stream(console, session):
    assert console.post("/api/moonlight/hosts", json={"address": "-rf"}).status_code == 400
    console.post("/api/moonlight/hosts", json={"name": "PC", "address": "192.168.1.30"})
    pair = console.post("/api/moonlight/hosts/192.168.1.30/pair").json()
    assert len(pair["pin"]) == 4
    for _ in range(50):
        if console.get("/api/moonlight").json()["pairing"].get("status") == "done":
            break
        time.sleep(0.05)
    ml = console.get("/api/moonlight").json()
    assert ml["hosts"][0]["paired"]
    assert console.get("/api/moonlight/hosts/192.168.1.30/apps").json()["apps"] == ["Desktop", "Steam Big Picture"]
    r = console.post("/api/moonlight/hosts/192.168.1.30/stream", json={"app": "Desktop", "fps": 60})
    assert r.status_code == 200 and "--fps" in session.calls[-1][1]["spec"]["argv"]


def test_vnc_control_requires_tv_approval(console, admin_client, runner):
    setup_admin(console)
    admin_client.post("/api/auth/login", json={"username": "admin", "password": "Sup3r-Secret"})
    rid = admin_client.post("/api/remote/vnc/request-control").json()["request"]
    # The dashboard cannot approve its own request.
    assert admin_client.post(f"/api/remote/vnc/requests/{rid}/answer", json={"accept": True}).status_code == 403
    # The console (separate process in production) sees the request through the shared database.
    assert console.get("/api/remote/status").json()["requests"][0]["id"] == rid
    assert console.post(f"/api/remote/vnc/requests/{rid}/answer", json={"accept": True}).json()["status"] == "accepted"
    assert runner.called("systemctl", "restart", "nexora-vnc.service")


# --- admin (LAN dashboard) mode --------------------------------------------------------
def test_admin_requires_auth_csrf_and_lan(console, admin_client, ctx, session):
    setup_admin(console)
    assert admin_client.get("/api/system/overview").status_code == 401
    r = admin_client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert r.status_code == 401
    r = admin_client.post("/api/auth/login", json={"username": "admin", "password": "Sup3r-Secret"})
    assert r.status_code == 200 and r.json()["token"] is None  # token only in HttpOnly cookie
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie
    assert admin_client.get("/api/system/overview").status_code == 200
    # Missing anti-CSRF header on a mutating request
    assert admin_client.post("/api/backups", headers={"X-Nexora-CSRF": ""}).status_code == 403

    from nexora.helper.client import InProcessHelper
    from nexora.server.app import create_app
    from nexora.server.state import AppState
    st = AppState.create("admin", ctx, helper=InProcessHelper(ctx), session=session)
    wan = TestClient(create_app(st), base_url="https://testserver", client=("8.8.8.8", 1234))
    assert wan.get("/api/health").status_code == 200
    assert wan.post("/api/auth/login", json={"username": "admin", "password": "Sup3r-Secret"}).status_code == 200
    assert wan.get("/api/system/overview").status_code == 403  # public IP refused


def test_setup_admin_impossible_remotely(admin_client):
    r = admin_client.post("/api/setup/admin", json={"username": "admin", "password": "Sup3r-Secret", "pin": "2580"})
    assert r.status_code == 403


def test_admin_bruteforce_lockout(console, admin_client):
    setup_admin(console)
    codes = [admin_client.post("/api/auth/login", json={"username": "admin", "password": "nope-nope"}).status_code
             for _ in range(6)]
    assert codes[-1] == 429


def test_backup_flow_via_api(console, admin_client, root):
    setup_admin(console)
    admin_client.post("/api/auth/login", json={"username": "admin", "password": "Sup3r-Secret"})
    (root / "home/player/Games/saves").mkdir(parents=True, exist_ok=True)
    (root / "home/player/Games/saves/a.srm").write_text("save")
    job = admin_client.post("/api/backups", json={"label": "test"}).json()
    j = wait_job(admin_client, job["id"])
    assert j["status"] == "done", j
    bid = j["result"]["id"]
    assert admin_client.post(f"/api/backups/{bid}/verify").json()["valid"]
    assert admin_client.post(f"/api/backups/{bid}/delete", json={"confirm": True}).status_code == 400  # newest valid kept
    lst = admin_client.get("/api/backups").json()
    assert lst["backups"][0]["id"] == bid


def test_users_and_logs_admin_only(console, admin_client, runner):
    setup_admin(console)
    admin_client.post("/api/auth/login", json={"username": "admin", "password": "Sup3r-Secret"})
    assert admin_client.post("/api/users", json={"username": "papa", "password": "Viewer-Pass1", "role": "viewer"}).status_code == 200
    users = admin_client.get("/api/users").json()["users"]
    assert {u["username"] for u in users} == {"admin", "papa"} and all("pw_hash" not in u for u in users)
    runner.on(["journalctl"], "")
    assert admin_client.get("/api/system/logs", params={"unit": "ssh.service"}).status_code == 200
    viewer = TestClient(admin_client.app, base_url="https://testserver", client=("192.168.1.21", 1))
    viewer.headers["X-Nexora-CSRF"] = "1"
    viewer.post("/api/auth/login", json={"username": "papa", "password": "Viewer-Pass1"})
    assert viewer.get("/api/system/overview").status_code == 200
    assert viewer.get("/api/system/logs").status_code == 403
    assert viewer.post("/api/system/power", json={"action": "reboot", "confirm": True}).status_code == 403


@pytest.mark.parametrize("path", ["/api/games/cover/snes/media/..%2F..%2F..%2Fetc%2Fpasswd", "/static/../../etc/passwd"])
def test_no_path_traversal(console, path):
    assert console.get(path).status_code in (404, 400)


def test_session_audio_and_display(console):
    assert console.get("/api/session/audio").json()["volume"] == 40
    r = console.post("/api/session/audio", json={"volume": 55})
    assert r.status_code == 200 and r.json()["volume"] == 55
    assert console.post("/api/session/audio", json={"volume": 999}).status_code == 400
    assert console.post("/api/session/audio", json={"volume": True}).status_code == 400


def test_wallpapers_upload_and_traversal(console, admin_client):
    assert console.get("/api/wallpapers").json() == {"wallpapers": []}
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = console.post("/api/wallpapers", files={"file": ("../../evil name.png", png, "image/png")})
    assert r.status_code == 200, r.text
    name = r.json()["name"]
    assert "/" not in name
    assert console.get("/api/wallpapers").json()["wallpapers"] == [name]
    assert console.get(f"/api/wallpapers/{name}").content == png
    assert console.post("/api/wallpapers", files={"file": ("x.png", b"<script>", "image/png")}).status_code == 400
    assert console.get("/api/wallpapers/..%2F..%2Fetc%2Fpasswd").status_code == 404
    # remote unauthenticated client cannot upload
    admin_client.cookies.clear()
    assert admin_client.post("/api/wallpapers", files={"file": ("y.png", png, "image/png")}).status_code == 401


def test_install_endpoint_console_only_with_typed_confirmation(console, admin_client):
    st = console.get("/api/system/install").json()
    assert st["live"] is False and st["confirm_word"] == "EFFACER"      # no squashfs in the test root
    body = {"disk": "/dev/nvme0n1", "size": 512 * 1024**3, "confirm": True, "confirm_text": "EFFACER"}
    # never from the network dashboard, even as an authenticated admin
    setup_admin(console)
    token = admin_client.post("/api/auth/login", json={"username": "admin", "password": "Sup3r-Secret"})
    assert token.status_code == 200
    assert admin_client.post("/api/system/install", json=body).status_code == 403
    # console after setup: administration must be unlocked
    console.post("/api/setup/complete")
    assert console.post("/api/system/install", json=body).status_code == 403


def test_install_endpoint_during_first_boot(console):
    body = {"disk": "/dev/nvme0n1", "size": 512 * 1024**3, "confirm": True}
    assert console.post("/api/system/install", json=body).status_code == 428                     # word missing
    assert console.post("/api/system/install", json={**body, "confirm_text": "oui"}).status_code == 428
    assert console.post("/api/system/install", json={**body, "confirm_text": "effacer", "size": "1"}).status_code == 400
    r = console.post("/api/system/install", json={**body, "confirm_text": "effacer"})
    assert r.status_code == 200 and r.json()["kind"] == "install"


def test_bluetooth_endpoints(console):
    r = console.get("/api/network/bluetooth")
    assert r.status_code == 200 and "devices" in r.json()
    assert console.post("/api/network/bluetooth/devices/AA:BB:CC:DD:EE:FF/format").status_code == 404
    assert console.post("/api/network/bluetooth/devices/not-a-mac/pair").status_code >= 400


def test_play_time_stats(console, session):
    assert console.post("/api/cloud/xbox/launch").status_code == 200
    started = session.running["started"]
    stats = console.get("/api/games/stats").json()
    assert stats["games"][0]["item_id"] == "xbox" and stats["games"][0]["running"]
    session.running = None
    session.finished.append({"item_id": "xbox", "kind": "cloud", "title": "Xbox Cloud Gaming",
                             "started": started, "ended": started + 900})
    console.get("/api/session/status")
    stats = console.get("/api/games/stats").json()
    assert stats["total_seconds"] == 900 and stats["sessions"] == 1
    assert console.get("/api/games/recent").json()["recent"][0]["play_seconds"] == 900


def test_tv_settings_are_personal(console):
    setup_admin(console)
    r = console.patch("/api/settings", json={"tv": {"scale": 135, "overscan": 2, "screensaver_min": 20}})
    assert r.status_code == 200 and r.json()["settings"]["tv"]["overscan"] == 2


def test_moonlight_apps_unpaired_host_explained(console, session):
    console.post("/api/moonlight/hosts", json={"address": "192.168.1.31", "name": "PC"})
    real = session.call
    def fake(op, timeout=30, **kw):
        if op == "capture":
            return {"returncode": 255, "stdout": "", "stderr": "Computer PC has not been paired. Please open Moonlight"}
        return real(op, timeout, **kw)
    session.call = fake
    r = console.get("/api/moonlight/hosts/192.168.1.31/apps")
    assert r.status_code == 502 and "appairé" in r.json()["detail"]


def test_nexora_update_status_never_fails(console, monkeypatch):
    from nexora.update import selfupdate
    def offline(url, timeout=30):
        raise OSError("réseau absent")
    monkeypatch.setattr(selfupdate, "_open", offline)
    r = console.get("/api/updates/nexora").json()
    assert r["available"] is False and r["current"] and "injoignable" in r["error"]
    assert console.post("/api/updates/nexora", json={"confirm": True}).status_code in (401, 403)


def test_moonlight_quality_settings_api(console):
    ml = console.get("/api/moonlight").json()
    assert ml["auto_bitrate_kbps"] == 20000 and "AV1" in ml["options"]["codec"]
    r = console.patch("/api/settings", json={"moonlight": {"resolution": "2160", "bitrate_kbps": 0, "fps": 60}})
    assert r.status_code == 200
    assert console.get("/api/moonlight").json()["auto_bitrate_kbps"] == 80000
    assert console.patch("/api/settings", json={"moonlight": {"codec": "VP9"}}).status_code == 400
