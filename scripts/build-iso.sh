#!/usr/bin/env bash
# Build the NEXORA OS ISO in a Debian 13 container (needs Docker with --privileged for live-build).
# The ISO is written to out/ and is never committed to git.
set -euo pipefail
cd "$(dirname "$0")/.."
docker image inspect nexora-builder:trixie >/dev/null 2>&1 || docker build -t nexora-builder:trixie -f build/Dockerfile.builder build
scripts/build-deb.sh
mkdir -p build/work
docker run --rm --privileged -v "$PWD:/src" -v "$PWD/build/work:/work" nexora-builder:trixie bash /src/scripts/lb-build.sh
