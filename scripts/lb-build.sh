#!/usr/bin/env bash
# Runs INSIDE the nexora-builder container (privileged): assembles the live-build tree and builds the ISO.
# Inputs: /src (repository, read-only use), /work (build directory, cache kept between builds).
set -euo pipefail
SRC=/src
WORK=/work/live
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/src/nexora/__init__.py")
DEB="$SRC/out/nexora-core_${VERSION}_all.deb"
[ -f "$DEB" ] || { echo "paquet absent : $DEB (lancez scripts/build-deb.sh)" >&2; exit 1; }

mkdir -p "$WORK"
cd "$WORK"
# Keep the package cache between builds, rebuild everything else.
if [ -d config ] || [ -d chroot ]; then lb clean --binary --chroot --stage >/dev/null 2>&1 || true; fi
rm -rf config auto local
cp -a "$SRC/build/live/auto" "$SRC/build/live/config" .
./auto/config >/dev/null

# live-config is never installed (it would create a default account with passwordless sudo).
sed -i '/^live-config/d' config/package-lists/live.list.chroot 2>/dev/null || true

# Boot menus: live-build templates + NEXORA entries.
mkdir -p config/bootloaders
for d in grub-pc syslinux_common isolinux; do
    cp -a "/usr/share/live/build/bootloaders/$d" config/bootloaders/
    cp -a "$SRC/build/live/bootloaders/$d/." "config/bootloaders/$d/"
done
sed -i '/^insmod play/d; /^play /d' config/bootloaders/grub-pc/config.cfg
sed -i 's/^menu title Boot menu/menu title NEXORA OS - YOUR GAME. YOUR CONTROL./' config/bootloaders/syslinux_common/menu.cfg

mkdir -p config/packages.chroot config/includes.chroot
cp "$DEB" config/packages.chroot/
cp -a "$SRC/system/rootfs/." config/includes.chroot/

echo "== lb build (NEXORA $VERSION) =="
lb build 2>&1 | tee "$WORK/build.log"
ISO=$(find . -maxdepth 1 -name "*.iso" -print -quit)
[ -n "$ISO" ] || { echo "ÉCHEC : aucune ISO produite (voir build.log)" >&2; exit 1; }
mkdir -p "$SRC/out"
FINAL="$SRC/out/nexora-os-${VERSION}-amd64.iso"
mv "$ISO" "$FINAL"
cp chroot.packages.live "$SRC/out/nexora-os-${VERSION}-amd64.packages" 2>/dev/null || true
(cd "$SRC/out" && sha256sum "$(basename "$FINAL")" > "$(basename "$FINAL").sha256")
ls -lh "$FINAL"
