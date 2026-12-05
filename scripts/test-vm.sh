#!/usr/bin/env bash
# Automated virtual machine tests of a NEXORA ISO (QEMU; KVM when available, otherwise TCG emulation).
#
#   scripts/test-vm.sh out/nexora-os-X.Y.Z-amd64.iso [boot|persistence|install|live-uefi|all]
#
# The ISO is written to a disk image attached as a *removable USB stick* (like the real key), next to an
# "internal" virtio disk that must end up read-only. Results come from the in-image self-test
# (kernel parameter nexora.selftest=...), printed on the serial console.
# The "install" suite installs NEXORA on the internal disk from the Live session, then boots that disk alone,
# in BIOS mode and in UEFI mode with Secure Boot enforced (OVMF with the Microsoft keys enrolled).
# The "live-uefi" suite boots the USB stick itself through the firmware (UEFI, Secure Boot enforced):
# shim -> GRUB -> kernel from the ISO, with the self-test added to a copy of its boot menu.
# These are VM tests: they do not replace tests on physical hardware (GT 710, real Xbox controllers).
set -euo pipefail
ISO=${1:?usage: $0 ISO [boot|persistence|install|live-uefi|all]}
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

new_windows_disk() {  # a 20 GiB internal disk laid out like a Windows PC (ESP + NTFS-type partition), sparse
    rm -f "$OUT/internal.img"
    truncate -s 20G "$OUT/internal.img"
    printf 'label: gpt\n,100M,U\n,,EBD0A0A2-B9E5-4433-87C0-68B6B72699C7\n' | sfdisk -q "$OUT/internal.img" >/dev/null
}

OVMF_CODE=${OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.secboot.fd}
OVMF_VARS=${OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.ms.fd}

new_selftest_stick() {  # the ISO with the self-test added to its default boot entry (signed files untouched)
    xorriso -osirrox on -indev "$ISO" -extract /boot/grub/grub.cfg "$WORK/grub.cfg" >/dev/null 2>&1
    chmod u+w "$WORK/grub.cfg"
    sed -i '0,/^[[:space:]]*linux[[:space:]]/s|^\([[:space:]]*linux[[:space:]].*\)$|\1 console=tty0 console=ttyS0,115200 nexora.selftest=1 nexora.selftest.poweroff=60|' "$WORK/grub.cfg"
    sed -i 's/^set timeout=.*/set timeout=1/' "$WORK/grub.cfg"
    grep -q "nexora.selftest=1" "$WORK/grub.cfg"
    rm -f "$WORK/selftest.iso"
    xorriso -indev "$ISO" -outdev "$WORK/selftest.iso" -boot_image any replay \
        -update "$WORK/grub.cfg" /boot/grub/grub.cfg >/dev/null 2>&1
    cp "$WORK/selftest.iso" "$OUT/usb-stick.img"
    truncate -s +3G "$OUT/usb-stick.img"
}

uefi_sb_args() {  # sets FWARGS for OVMF with Secure Boot enforced (Microsoft keys enrolled)
    cp "$OVMF_VARS" "$WORK/vars.fd"
    # shellcheck disable=SC2054 # commas belong to the QEMU option values
    FWARGS=(-global driver=cfi.pflash01,property=secure,value=on
            -drive if=pflash,format=raw,unit=0,file="$OVMF_CODE",readonly=on
            -drive if=pflash,format=raw,unit=1,file="$WORK/vars.fd")
}

run_stick_uefi() {  # boot the USB stick through UEFI + Secure Boot; $1 = name
    local name=$1 log="$OUT/$1.serial.log"
    : > "$log"
    uefi_sb_args
    echo "== VM « $name » : clé USB, UEFI + Secure Boot"
    # shellcheck disable=SC2086
    qemu-system-x86_64 -machine q35,smm=on $ACCEL -m "$MEM" -smp 4 "${FWARGS[@]}" \
        -device qemu-xhci,id=xhci \
        -drive if=none,id=stick,file="$OUT/usb-stick.img",format=raw \
        -device usb-storage,bus=xhci.0,drive=stick,removable=on,bootindex=1 \
        -drive file="$OUT/internal.img",if=virtio,format=raw \
        -nic user,model=virtio-net-pci \
        -device virtio-vga -display none \
        -monitor unix:"$WORK/monitor.sock",server,nowait \
        -serial file:"$log" -no-reboot &
    QEMU_PID=$!
    wait_vm "$name" "$log"
}

run_disk() {  # boot the installed internal disk alone; $1 = name, $2 = bios|uefi-sb
    local name=$1 fw=$2 log="$OUT/$1.serial.log" machine="q35" fwargs=()
    : > "$log"
    if [ "$fw" = uefi-sb ]; then
        uefi_sb_args
        machine="q35,smm=on"
        fwargs=("${FWARGS[@]}")
    fi
    echo "== VM « $name » : disque installé, firmware $fw"
    # shellcheck disable=SC2086
    qemu-system-x86_64 -machine "$machine" $ACCEL -m "$MEM" -smp 4 "${fwargs[@]}" \
        -drive file="$OUT/internal.img",if=virtio,format=raw \
        -nic user,model=virtio-net-pci \
        -device virtio-vga -display none \
        -monitor unix:"$WORK/monitor.sock",server,nowait \
        -serial file:"$log" -no-reboot &
    QEMU_PID=$!
    wait_vm "$name" "$log"
}

run_vm() {  # $1 = name, $2 = extra kernel parameters
    local name=$1 params=$2 log="$OUT/$1.serial.log"
    : > "$log"
    echo "== VM « $name » : $params"
    # shellcheck disable=SC2086
    qemu-system-x86_64 -machine q35 $ACCEL -m "$MEM" -smp 4 \
        -kernel "$WORK/vmlinuz" -initrd "$WORK/initrd.img" -append "$BASE $params nexora.selftest.poweroff=60" \
        -device qemu-xhci,id=xhci \
        -drive if=none,id=stick,file="$OUT/usb-stick.img",format=raw \
        -device usb-storage,bus=xhci.0,drive=stick,removable=on \
        -drive file="$OUT/internal.img",if=virtio,format=raw \
        -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:18443-:8443 \
        -device virtio-vga -display none \
        -monitor unix:"$WORK/monitor.sock",server,nowait \
        -serial file:"$log" -no-reboot &
    QEMU_PID=$!
    wait_vm "$name" "$log"
}

wait_vm() {  # $1 = name, $2 = serial log; waits for the self-test result, takes a screenshot
    local name=$1 log=$2
    local start=$SECONDS shot_done=0 result_at=0 late_done=0
    while kill -0 "$QEMU_PID" 2>/dev/null; do
        # Second screenshot 35 s after the result: the kiosk page may still be loading at result time.
        if [ $shot_done = 1 ] && [ $late_done = 0 ] && [ $((SECONDS - result_at)) -ge 35 ]; then
            late_done=1; screenshot "$name-ui"
        fi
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
if [ "$SUITE" = install ] || [ "$SUITE" = all ]; then
    new_stick; new_windows_disk
    if run_vm install-1-live "nexora.selftest=install"; then RESULTS+=("installation sur disque: PASS"); else RESULTS+=("installation sur disque: FAIL"); fi
    sfdisk -l "$OUT/internal.img" | sed 's/^/   /'
    if run_disk install-2-bios bios; then RESULTS+=("disque installé, démarrage BIOS: PASS"); else RESULTS+=("disque installé, démarrage BIOS: FAIL"); fi
    if [ -f "$OVMF_CODE" ] && [ -f "$OVMF_VARS" ]; then
        if run_disk install-3-uefi-sb uefi-sb && grep -q "NEXORA-SELFTEST: secure_boot=enabled" "$OUT/install-3-uefi-sb.serial.log"; then
            RESULTS+=("disque installé, démarrage UEFI + Secure Boot: PASS")
        else RESULTS+=("disque installé, démarrage UEFI + Secure Boot: FAIL"); fi
    else
        RESULTS+=("disque installé, UEFI + Secure Boot: NON TESTÉ (OVMF absent)")
    fi
fi
if [ "$SUITE" = live-uefi ] || [ "$SUITE" = all ]; then
    if [ -f "$OVMF_CODE" ] && [ -f "$OVMF_VARS" ]; then
        new_selftest_stick; new_internal
        if run_stick_uefi live-uefi-sb && grep -q "NEXORA-SELFTEST: secure_boot=enabled" "$OUT/live-uefi-sb.serial.log"; then
            RESULTS+=("clé USB, démarrage UEFI + Secure Boot: PASS")
        else RESULTS+=("clé USB, démarrage UEFI + Secure Boot: FAIL"); fi
    else
        RESULTS+=("clé USB, UEFI + Secure Boot: NON TESTÉ (OVMF absent)")
    fi
fi
[ -n "${KEEP_IMAGES:-}" ] || rm -f "$OUT/usb-stick.img" "$OUT/internal.img"
printf '%s\n' "${RESULTS[@]}" | tee "$OUT/summary.txt"
! grep -q FAIL "$OUT/summary.txt"
