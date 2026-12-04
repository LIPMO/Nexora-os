#!/usr/bin/env bash
# Automated virtual machine tests of a NEXORA ISO (QEMU; KVM when available, otherwise TCG emulation).
#
#   scripts/test-vm.sh out/nexora-os-X.Y.Z-amd64.iso [boot|persistence|all]
#
# The ISO is written to a disk image attached as a *removable USB stick* (like the real key), next to an
# "internal" virtio disk that must end up read-only. Results come from the in-image self-test
# (kernel parameter nexora.selftest=...), printed on the serial console.
# These are VM tests: they do not replace tests on physical hardware (GT 710, real Xbox controllers).
set -euo pipefail
ISO=${1:?usage: $0 ISO [boot|persistence|all]}
SUITE=${2:-all}
OUT=${OUT:-out/vm-test}
TIMEOUT=${TIMEOUT:-2400}
MEM=${MEM:-4096}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

ACCEL="-accel tcg,thread=multi"
[ -w /dev/kvm ] && ACCEL="-accel kvm -cpu host"
echo "Accélération : $ACCEL"

xorriso -osirrox on -indev "$ISO" -extract /live/vmlinuz "$WORK/vmlinuz" -extract /live/initrd.img "$WORK/initrd.img" >/dev/null 2>&1
BASE="boot=live quiet loglevel=3 console=tty0 console=ttyS0,115200"
PERSIST="persistence persistence-label=nexora-data persistence-media=removable-usb"

new_stick() {  # raw copy of the hybrid ISO + 3 GiB of free space for persistence
    cp "$ISO" "$OUT/usb-stick.img"
    truncate -s +3G "$OUT/usb-stick.img"
}
new_internal() {  # a fake internal disk with a partition table, as found in a family PC
    truncate -s 1G "$OUT/internal.img"
    printf 'label: gpt\n,512M,L\n,,L\n' | sfdisk -q "$OUT/internal.img" >/dev/null
}

run_vm() {  # $1 = name, $2 = extra kernel parameters
    local name=$1 params=$2 log="$OUT/$1.serial.log"
    : > "$log"
    echo "== VM « $name » : $params"
    # shellcheck disable=SC2086
    qemu-system-x86_64 -machine q35 $ACCEL -m "$MEM" -smp 4 \
        -kernel "$WORK/vmlinuz" -initrd "$WORK/initrd.img" -append "$BASE $params nexora.selftest.poweroff=20" \
        -device qemu-xhci,id=xhci \
        -drive if=none,id=stick,file="$OUT/usb-stick.img",format=raw \
        -device usb-storage,bus=xhci.0,drive=stick,removable=on \
        -drive file="$OUT/internal.img",if=virtio,format=raw \
        -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:18443-:8443 \
        -device virtio-vga -display none \
        -monitor unix:"$WORK/monitor.sock",server,nowait \
        -serial file:"$log" -no-reboot &
    QEMU_PID=$!
    local start=$SECONDS shot_done=0 result_at=0
    while kill -0 "$QEMU_PID" 2>/dev/null; do
        if grep -q "NEXORA-SELFTEST: RESULT=" "$log" && [ $shot_done = 0 ]; then
            shot_done=1
            screenshot "$name"
            if [ "$name" = boot ]; then dashboard_check; fi
            result_at=$SECONDS
        fi
        # The image powers itself off after the self-test; force it if it does not within 3 minutes.
        if [ $shot_done = 1 ] && [ $((SECONDS - result_at)) -gt 180 ]; then
            echo "   arrêt forcé de la VM"; kill "$QEMU_PID"; break
        fi
        if [ $((SECONDS - start)) -gt "$TIMEOUT" ]; then
            echo "Délai dépassé ($TIMEOUT s)"; screenshot "$name-timeout"; kill "$QEMU_PID"; break
        fi
        sleep 5
    done
    wait "$QEMU_PID" 2>/dev/null || true
    echo "   durée : $((SECONDS - start)) s"
    grep "NEXORA-SELFTEST" "$log" | sed 's/^/   /' || true
    grep -q "NEXORA-SELFTEST: RESULT=PASS" "$log"
}

screenshot() {
    [ -S "$WORK/monitor.sock" ] || return 0
    python3 - "$WORK/monitor.sock" "$OUT/$1.png" <<'PY' || true
import socket, sys, time, os
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); time.sleep(0.5); s.recv(65536)
ppm = sys.argv[2][:-4] + ".ppm"
s.sendall(f"screendump {ppm}\n".encode()); time.sleep(3); s.close()
try:
    from PIL import Image
    Image.open(ppm).save(sys.argv[2]); os.unlink(ppm); print("   capture :", sys.argv[2])
except Exception as e:
    print("   capture PPM :", ppm, e)
PY
}

dashboard_check() {
    local code
    code=$(curl -sk -o /dev/null -w '%{http_code}' https://127.0.0.1:18443/api/health || true)
    echo "   dashboard HTTPS depuis l'hôte (réseau NAT) : HTTP $code"
    echo "dashboard_https=$code" >> "$OUT/boot.serial.log"
    curl -sk https://127.0.0.1:18443/ -o /dev/null -w '   page de connexion : HTTP %{http_code}\n' || true
    echo | openssl s_client -connect 127.0.0.1:18443 2>/dev/null | openssl x509 -noout -subject -enddate 2>/dev/null | sed 's/^/   certificat : /' || true
}

RESULTS=()
if [ "$SUITE" = boot ] || [ "$SUITE" = all ]; then
    new_stick; new_internal
    if run_vm boot "$PERSIST nexora.selftest=1"; then RESULTS+=("boot: PASS"); else RESULTS+=("boot: FAIL"); fi
fi
if [ "$SUITE" = persistence ] || [ "$SUITE" = all ]; then
    new_stick; new_internal
    if run_vm persist-1-setup "nexora.selftest=persist-setup"; then RESULTS+=("persistance (création): PASS"); else RESULTS+=("persistance (création): FAIL"); fi
    sfdisk -l "$OUT/usb-stick.img" | sed 's/^/   /'
    if run_vm persist-2-write "$PERSIST nexora.selftest=persist-write"; then RESULTS+=("persistance (écriture): PASS"); else RESULTS+=("persistance (écriture): FAIL"); fi
    if run_vm persist-3-check "$PERSIST nexora.selftest=persist-check"; then RESULTS+=("persistance (relecture après redémarrage): PASS"); else RESULTS+=("persistance (relecture): FAIL"); fi
fi
rm -f "$OUT/usb-stick.img" "$OUT/internal.img"
printf '%s\n' "${RESULTS[@]}" | tee "$OUT/summary.txt"
! grep -q FAIL "$OUT/summary.txt"
