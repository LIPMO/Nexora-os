#!/usr/bin/env bash
# Build the nexora-core Debian package (architecture: all) into out/.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(python3 -c "import re;print(re.search(r'__version__\s*=\s*\"([^\"]+)\"', open('src/nexora/__init__.py').read()).group(1))")
OUT=${OUT:-out}
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/nexora-core"
mkdir -p "$PKG" "$OUT"

cp -a system/deb/. "$PKG/"
rm -f "$PKG/DEBIAN/control.in"
sed "s/@VERSION@/$VERSION/" system/deb/DEBIAN/control.in > "$PKG/DEBIAN/control"

# Python package (no bytecode, no tests).
mkdir -p "$PKG/usr/lib/python3/dist-packages"
rsync -a --exclude '__pycache__' --exclude '*.pyc' src/nexora "$PKG/usr/lib/python3/dist-packages/"

# Shared data: console UI, web dashboard, store catalog, gaming definitions.
SHARE="$PKG/usr/share/nexora"
mkdir -p "$SHARE"
for d in ui admin store gaming; do rsync -a --exclude 'README*' "$d" "$SHARE/"; done

# Flathub repository definition (contains Flathub's public signing key).
FLATHUB=${FLATHUB_REPO_FILE:-build/cache/flathub.flatpakrepo}
if [ ! -s "$FLATHUB" ]; then
    mkdir -p "$(dirname "$FLATHUB")"
    curl -fsSL --proto '=https' https://dl.flathub.org/repo/flathub.flatpakrepo -o "$FLATHUB.tmp"
    mv "$FLATHUB.tmp" "$FLATHUB"
fi
if ! grep -q '^Url=https://dl.flathub.org/repo/' "$FLATHUB" || ! grep -q '^GPGKey=' "$FLATHUB"; then echo "fichier Flathub invalide" >&2; exit 1; fi
install -m 0644 "$FLATHUB" "$SHARE/flathub.flatpakrepo"

# Permissions and checksums.
find "$PKG" -type d -exec chmod 0755 {} +
find "$PKG/usr" -type f -exec chmod 0644 {} +
chmod 0755 "$PKG/usr/bin/nexora" "$PKG"/usr/lib/nexora/* "$PKG/usr/share/nexora/player-skel/.xinitrc" "$PKG"/DEBIAN/{postinst,prerm}
(cd "$PKG" && find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)
INSTALLED=$(du -sk "$PKG/usr" | cut -f1)
echo "Installed-Size: $INSTALLED" >> "$PKG/DEBIAN/control"

DEB="$OUT/nexora-core_${VERSION}_all.deb"
dpkg-deb --root-owner-group --build -Zxz "$PKG" "$DEB" >/dev/null
echo "$DEB"
