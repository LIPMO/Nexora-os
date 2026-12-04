#!/usr/bin/env bash
# Write SHA256SUMS for every ISO and package in out/ and verify them.
set -euo pipefail
cd "${1:-out}"
shopt -s nullglob
files=(*.iso *.deb)
[ ${#files[@]} -gt 0 ] || { echo "aucun fichier à signer dans $(pwd)" >&2; exit 1; }
sha256sum "${files[@]}" > SHA256SUMS
sha256sum -c SHA256SUMS
