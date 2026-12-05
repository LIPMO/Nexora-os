"""Boot self-test, used by the VM test harness.

Enabled with the kernel parameter ``nexora.selftest=1``. Results are printed
to the serial console (``/dev/ttyS0``) as ``NEXORA-SELFTEST`` lines so that an
automated QEMU run can assert on them. ``nexora.selftest=persist-write`` /
``persist-check`` exercise persistence across a reboot. ``nexora.selftest=install``
installs NEXORA on the first eligible internal disk; the installed system then boots
with ``nexora.selftest=1``.
"""
from __future__ import annotations

import json
import socket
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path

MARKER = Path("/var/lib/nexora/selftest-marker")


def emit(line: str) -> None:
    msg = f"NEXORA-SELFTEST: {line}"
    print(msg, flush=True)
    for dev in ("/dev/ttyS0", "/dev/console"):
        try:
            with open(dev, "w") as f:
                f.write(msg + "\n")
            break
        except OSError:
            continue


def unit_active(unit: str) -> bool:
    return subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0


def http_ok(url: str, insecure: bool = False) -> bool:
    try:
        ctxt = ssl._create_unverified_context() if insecure else None  # noqa: S323 - local self-signed cert
        with urllib.request.urlopen(url, timeout=5, context=ctxt) as r:  # noqa: S310 - fixed local URLs
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def wait_for(fn, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(2)
    return False


def internal_disks_readonly() -> bool:
    """Every internal disk (and its partitions) must be read-only after the disk guard ran."""
    try:
        from .context import Context
        from .system import disks
        report = disks.classify(Context())
    except Exception:  # noqa: BLE001
        return False
    internal = [d for d in report if d["role"] == "internal"]
    for d in internal:
        emit(f"internal_disk={d['path']} protected={d.get('protected')}")
    return all(d.get("protected") for d in internal)


def secure_boot_state() -> str:
    """bios, disabled or enabled (from the UEFI SecureBoot variable)."""
    if not Path("/sys/firmware/efi").exists():
        return "bios"
    var = Path("/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c")
    try:
        return "enabled" if var.read_bytes()[-1] == 1 else "disabled"
    except (OSError, IndexError):
        return "unknown"


def main() -> int:
    cmdline = Path("/proc/cmdline").read_text()
    mode = next((a.split("=", 1)[1] for a in cmdline.split() if a.startswith("nexora.selftest=")), "1")
    results: dict[str, bool] = {}
    emit(f"secure_boot={secure_boot_state()}")
    installed = Path("/etc/nexora/installed").exists()
    if installed:
        root = next((l.split() for l in Path("/proc/mounts").read_text().splitlines() if l.split()[1:2] == ["/"]), [])
        emit(f"installed_root={' '.join(root[:3])}")
        results["installed_root"] = len(root) > 2 and root[0].startswith("/dev/") and root[2] == "ext4"
        try:
            if json.loads(Path("/etc/nexora/installed").read_text()).get("data_copied"):
                results["installed_data_copied"] = MARKER.exists()   # written by the Live session before install
        except (OSError, ValueError):
            results["installed_data_copied"] = False
    else:
        results["live_medium"] = Path("/run/live/medium").is_dir()
    results["helper_socket"] = wait_for(lambda: Path("/run/nexora/helper.sock").exists(), 60)
    results["api_console"] = wait_for(lambda: http_ok("http://127.0.0.1:8080/api/health"), 120)
    results["api_admin_tls"] = wait_for(lambda: http_ok("https://127.0.0.1:8443/api/health", insecure=True), 120)
    results["ui_served"] = http_ok("http://127.0.0.1:8080/")
    results["firewall"] = unit_active("nftables.service")
    results["network_manager"] = unit_active("NetworkManager.service")
    results["diskguard"] = unit_active("nexora-diskguard.service") or \
        subprocess.run(["systemctl", "show", "-p", "Result", "--value", "nexora-diskguard.service"],
                       capture_output=True, text=True).stdout.strip() == "success"
    results["ssh_disabled_by_default"] = not unit_active("ssh.service")
    results["display"] = wait_for(lambda: Path("/tmp/.X11-unix/X0").exists(), 180)
    results["ui_kiosk"] = wait_for(lambda: subprocess.run(["pgrep", "-f", "nexora-ui"], capture_output=True).returncode == 0, 240)
    results["session_agent"] = wait_for(lambda: Path("/run/nexora-session/session.sock").exists(), 120)
    results["internal_disks_readonly"] = internal_disks_readonly()
    persistence_mounted = any("/run/live/persistence" in l for l in Path("/proc/mounts").read_text().splitlines())
    results["persistence_mounted"] = persistence_mounted
    if mode == "persist-setup":
        # Exercise the real code path: the privileged helper creates the partition on the boot USB key.
        try:
            from .helper.client import SocketHelperClient
            res = SocketHelperClient("/run/nexora/helper.sock").call("persistence.setup", {}, timeout=900)
            emit(f"persistence_partition={res.get('device')}")
            results["persistence_created"] = bool(res.get("device"))
        except Exception as e:  # noqa: BLE001
            emit(f"persistence_error={e}")
            results["persistence_created"] = False
    elif mode == "install":
        try:
            from .context import Context
            from .helper.client import SocketHelperClient
            from .system import installer
            target = next(d for d in installer.candidates(Context()) if d["eligible"] and d["role"] == "internal")
            emit(f"install_disk={target['path']} size={target['size']}")
            MARKER.parent.mkdir(parents=True, exist_ok=True)
            MARKER.write_text(json.dumps({"written": time.time(), "by": "live-before-install"}))
            res = SocketHelperClient("/run/nexora/helper.sock").call(
                "system.install", {"disk": target["path"], "size": target["size"], "keep_data": True}, timeout=7200)
            results["installed"] = bool(res.get("root"))
        except Exception as e:  # noqa: BLE001
            emit(f"install_error={e}")
            results["installed"] = False
    elif mode == "persist-write":
        MARKER.parent.mkdir(parents=True, exist_ok=True)
        MARKER.write_text(json.dumps({"written": time.time(), "host": socket.gethostname()}))
        subprocess.run(["sync"])
        results["persist_marker_written"] = MARKER.exists()
    elif mode == "persist-check":
        results["persist_marker_found"] = MARKER.exists()
    for k, v in results.items():
        emit(f"{k}={'OK' if v else 'FAIL'}")
    # persistence_mounted is informational unless a persistence test is running.
    needs_persistence = mode in ("persist-write", "persist-check")
    required = {k: v for k, v in results.items() if k != "persistence_mounted" or needs_persistence}
    ok = all(required.values())
    emit("RESULT=" + ("PASS" if ok else "FAIL"))
    if "nexora.selftest.poweroff" in cmdline:
        delay = next((a.split("=", 1)[1] for a in cmdline.split() if a.startswith("nexora.selftest.poweroff=")), "0")
        # A transient timer outlives this oneshot unit (a child process would be killed with its cgroup).
        secs = max(1, int(delay) if delay.isdigit() else 1)
        subprocess.run(["sync"])
        subprocess.run(["systemd-run", "--no-block", f"--on-active={secs}", "--unit=nexora-selftest-poweroff",
                        "/bin/systemctl", "poweroff"])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
