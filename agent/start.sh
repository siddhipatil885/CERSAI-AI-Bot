#!/usr/bin/env bash
# Starts the CERSAI bot agent (keep this terminal open).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -f "$HERE/agent.env" ] || { echo "Run ./agent/setup.sh first"; exit 1; }
set -a; . "$HERE/agent.env"; set +a
cd "$(dirname "$HERE")/backend" && exec "$HERE/.venv/bin/python" -u -m worker.run
