#!/usr/bin/env bash
# Describe the nexora-core package for remote updates: out/nexora-update.json (+ .sig when a key is given).
#
#   scripts/make-update-manifest.sh [out]
#
# The installed systems download this file from the latest GitHub release, then the package it names,
# and check its size and SHA-256 (see src/nexora/update/selfupdate.py). When the NEXORA_UPDATE_KEY
# environment variable holds an OpenSSH private key (GitHub secret), the manifest is also signed;
# systems whose package ships /usr/share/nexora/update-signers then require that signature.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:-out}
VERSION=$(python3 -c "import re;print(re.search(r'__version__\s*=\s*\"([^\"]+)\"', open('src/nexora/__init__.py').read()).group(1))")
DEB="nexora-core_${VERSION}_all.deb"
[ -f "$OUT/$DEB" ] || { echo "paquet absent : $OUT/$DEB" >&2; exit 1; }
python3 - "$OUT" "$VERSION" "$DEB" <<'PY'
import hashlib, json, os, re, sys
out, version, deb = sys.argv[1:]
data = open(os.path.join(out, deb), "rb").read()
# Release notes: the CHANGELOG section of this version (or "Non publié"), bullet lines only.
text = open("CHANGELOG.md", encoding="utf-8").read()
m = re.search(r"^## \[(?:%s|Non publié)\].*?$(.*?)(?=^## \[)" % re.escape(version), text, re.S | re.M)
notes = []
for line in (m.group(1) if m else "").splitlines():
    if line.startswith("- "):
        notes.append(re.sub(r"[*`]", "", line[2:]).strip())
manifest = {"version": version, "deb": deb, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "notes": notes[:30]}
open(os.path.join(out, "nexora-update.json"), "w").write(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
print(json.dumps({k: v for k, v in manifest.items() if k != "notes"}))
PY
if [ -n "${NEXORA_UPDATE_KEY:-}" ]; then
    key=$(mktemp); trap 'rm -f "$key"' EXIT
    printf '%s\n' "$NEXORA_UPDATE_KEY" > "$key"; chmod 600 "$key"
    ssh-keygen -q -Y sign -f "$key" -n nexora-update "$OUT/nexora-update.json"
    echo "manifeste signé : $OUT/nexora-update.json.sig"
else
    echo "NEXORA_UPDATE_KEY absent : manifeste non signé (vérification par HTTPS + SHA-256)"
fi
