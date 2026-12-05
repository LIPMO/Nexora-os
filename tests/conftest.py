"""Shared fixtures: a sandboxed NEXORA root, a scripted command runner and API clients."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from nexora.context import Context
from nexora.paths import Paths
from nexora.runner import FakeRunner

REPO = Path(__file__).resolve().parents[1]

LSBLK = {
    "blockdevices": [
        {"name": "sda", "kname": "sda", "path": "/dev/sda", "type": "disk", "size": 32 * 1024**3, "rm": True, "ro": False,
         "tran": "usb", "model": "USB Flash", "label": None, "fstype": None, "mountpoints": [None], "pkname": None,
         "hotplug": True, "uuid": None,
         "children": [
             {"name": "sda1", "kname": "sda1", "path": "/dev/sda1", "type": "part", "size": 2 * 1024**3, "rm": True,
              "ro": False, "tran": None, "model": None, "label": "NEXORA", "fstype": "iso9660",
              "mountpoints": ["/run/live/medium"], "pkname": "sda", "hotplug": True, "uuid": None},
             {"name": "sda2", "kname": "sda2", "path": "/dev/sda2", "type": "part", "size": 4 * 1024**2, "rm": True,
              "ro": False, "tran": None, "model": None, "label": None, "fstype": "vfat", "mountpoints": [None],
              "pkname": "sda", "hotplug": True, "uuid": None}]},
        {"name": "nvme0n1", "kname": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "size": 512 * 1024**3, "rm": False,
         "ro": False, "tran": "nvme", "model": "Internal SSD", "label": None, "fstype": None, "mountpoints": [None],
         "pkname": None, "hotplug": False, "uuid": None,
         "children": [
             {"name": "nvme0n1p1", "kname": "nvme0n1p1", "path": "/dev/nvme0n1p1", "type": "part", "size": 500 * 1024**3,
              "rm": False, "ro": False, "tran": None, "model": None, "label": "Windows", "fstype": "ntfs",
              "mountpoints": [None], "pkname": "nvme0n1", "hotplug": False, "uuid": None}]},
        {"name": "sdb", "kname": "sdb", "path": "/dev/sdb", "type": "disk", "size": 64 * 1024**3, "rm": True, "ro": False,
         "tran": "usb", "model": "Backup Key", "label": None, "fstype": None, "mountpoints": [None], "pkname": None,
         "hotplug": True, "uuid": None,
         "children": [
             {"name": "sdb1", "kname": "sdb1", "path": "/dev/sdb1", "type": "part", "size": 64 * 1024**3, "rm": True,
              "ro": False, "tran": None, "model": None, "label": "BACKUP", "fstype": "exfat", "mountpoints": [None],
              "pkname": "sdb", "hotplug": True, "uuid": None}]},
    ]
}

SFDISK = {"partitiontable": {"label": "dos", "id": "0x1", "device": "/dev/sda", "unit": "sectors", "sectorsize": 512,
                             "partitions": [{"node": "/dev/sda1", "start": 0, "size": 4194304, "type": "0", "bootable": True},
                                            {"node": "/dev/sda2", "start": 4194304, "size": 8192, "type": "ef"}]}}


def make_runner() -> FakeRunner:
    r = FakeRunner()
    r.on(["lsblk"], json.dumps(LSBLK))
    r.on(["findmnt", "-n", "-o", "SOURCE"], "/dev/sda1\n")
    r.on(["sfdisk", "-J"], json.dumps(SFDISK))
    r.on(["blockdev", "--getsz"], str(32 * 1024**3 // 512))
    r.on(["dpkg-query"], "retroarch\tinstalled\t1.20.0\nretroarch-assets\tinstalled\t1.20.0\nlibretro-core-info\tinstalled\t1.20\n"
                         "libretro-nestopia\tinstalled\t1.53\n")
    r.on(["flatpak", "list"], "")
    r.on(["flatpak", "remotes"], "flathub\n")
    r.on(["systemctl", "show"], "ActiveState=active\nSubState=running\nUnitFileState=enabled\nLoadState=loaded\n")
    r.on(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"],
         "enp3s0:ethernet:connected:Wired connection 1\nwlp2s0:wifi:disconnected:\nlo:loopback:unmanaged:\n")
    r.on(["nmcli", "-t", "device", "show"], "GENERAL.HWADDR:AA\\:BB\\:CC\\:DD\\:EE\\:FF\nIP4.ADDRESS[1]:192.168.1.50/24\n"
                                            "IP4.GATEWAY:192.168.1.1\nIP4.DNS[1]:192.168.1.1\n")
    r.on(["nmcli", "-t", "-f", "STATE,CONNECTIVITY,WIFI", "general"], "connected:full:enabled\n")
    r.on(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN,BSSID"],
         " :Maison\\:5G:82:WPA2:36:AA\\:BB\n :Voisin:40:WPA2:6:CC\\:DD\n*:Maison\\:5G:60:WPA2:36:EE\\:FF\n :Libre:30::1:11\\:22\n")
    r.on(["nmcli", "-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT,ACTIVE"],
         "Wired connection 1:11111111-2222-3333-4444-555555555555:802-3-ethernet:yes:yes\n")
    r.on(["ping"], "4 packets transmitted, 4 received, 0% packet loss\nrtt min/avg/max/mdev = 1.0/2.5/4.0/0.5 ms\n")
    r.on(["dumpe2fs", "-h"], "Filesystem state:         clean\nBlock count:              1000\nFree blocks:              400\nBlock size:               4096\n")
    return r


@pytest.fixture
def root(tmp_path) -> Path:
    r = tmp_path / "root"
    (r / "run/live/medium").mkdir(parents=True)
    (r / "home/player").mkdir(parents=True)
    return r


@pytest.fixture
def paths(root) -> Paths:
    return Paths(root=root, share=REPO)


@pytest.fixture
def runner() -> FakeRunner:
    return make_runner()


@pytest.fixture
def ctx(paths, runner) -> Context:
    return Context(paths=paths, runner=runner)


class FakeSession:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.running = None
        self.finished: list[dict] = []

    def call(self, op, timeout=30, **kw):
        self.calls.append((op, kw))
        if op == "launch":
            spec = kw["spec"]
            self.running = {"title": spec["title"], "pid": 1234, "item_id": spec.get("item_id"),
                            "kind": spec.get("kind"), "started": time.time()}
            return self.running
        if op == "status":
            return {"running": self.running, "last_exit": None, "guide_events": 0, "finished": list(self.finished)}
        if op == "stop":
            was = self.running is not None
            self.running = None
            return {"stopped": was}
        if op == "capture":
            argv = kw["spec"]["argv"]
            if argv[3] == "list":
                return {"returncode": 0, "stdout": "Name, ID\nDesktop, 1\nSteam Big Picture, 2\n", "stderr": ""}
            return {"returncode": 0, "stdout": "Successfully paired\n", "stderr": ""}
        if op == "audio":
            return {"volume": 40, "muted": False, "sink": "HDMI"}
        if op == "set_audio":
            return {"volume": kw.get("volume") or 40, "muted": bool(kw.get("muted")), "sink": "HDMI"}
        return {"ok": True}


@pytest.fixture
def session() -> FakeSession:
    return FakeSession()


def _client(ctx, session, mode):
    from fastapi.testclient import TestClient

    from nexora.helper.client import InProcessHelper
    from nexora.server.app import create_app
    from nexora.server.state import AppState

    st = AppState.create(mode, ctx, helper=InProcessHelper(ctx), session=session)
    client = TestClient(create_app(st), base_url="http://testserver" if mode == "console" else "https://testserver",
                        client=("127.0.0.1", 50000) if mode == "console" else ("192.168.1.20", 50000))
    client.nx = st
    return client


@pytest.fixture
def console(ctx, session):
    return _client(ctx, session, "console")


@pytest.fixture
def admin_client(ctx, session):
    c = _client(ctx, session, "admin")
    c.headers["X-Nexora-CSRF"] = "1"
    return c
