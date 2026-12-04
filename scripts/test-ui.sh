#!/usr/bin/env bash
# Run the Playwright UI end-to-end test against throwaway development servers.
# Development servers use a read-only command runner: nothing on this machine is modified.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-.venv/bin/python}
WORK=$(mktemp -d)
OUT=${1:-$WORK/screenshots}
mkdir -p "$OUT" "$WORK/root/run/live/medium/live"
touch "$WORK/root/run/live/medium/live/filesystem.squashfs"  # pretend to be a Live session (installer view)
cleanup() { kill "${PIDS[@]}" 2>/dev/null || true; rm -rf "$WORK/root"; }
trap cleanup EXIT
PIDS=()
NEXORA_ROOT="$WORK/root" "$PY" -m nexora.cli serve --mode console --dev --port 18080 & PIDS+=($!)
NEXORA_ROOT="$WORK/root" "$PY" -m nexora.cli serve --mode admin --dev --host 127.0.0.1 --port 18443 & PIDS+=($!)
for _ in $(seq 50); do curl -fs http://127.0.0.1:18080/api/health >/dev/null && curl -fs http://127.0.0.1:18443/api/health >/dev/null && break; sleep 0.2; done
python3 -c "open('$WORK/test-homebrew.nes','wb').write(b'NES\x1a'+bytes(16400))"
NODE_PATH=${NODE_PATH:-$(npm root -g)} node tests/e2e/ui.e2e.js http://127.0.0.1:18080/ http://localhost:18443/ "$OUT" "$WORK/test-homebrew.nes"
echo "Captures : $OUT"
