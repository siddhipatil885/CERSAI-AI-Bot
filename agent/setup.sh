#!/usr/bin/env bash
# Sets up the CERSAI bot agent on macOS / Linux:  ./agent/setup.sh https://<api-host> <agent-token> [name]
set -euo pipefail
SERVER="${1:?usage: setup.sh <server> <token> [name]}"; TOKEN="${2:?token missing}"; NAME="${3:-$(hostname)}"
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$HERE")"
PY="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3 || true)"
[ -n "$PY" ] || { echo "Python 3.11+ is required"; exit 1; }
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ is required"'
echo "1/4 Creating virtualenv"; [ -x "$HERE/.venv/bin/python" ] || "$PY" -m venv "$HERE/.venv"
echo "2/4 Installing packages"; "$HERE/.venv/bin/pip" install -q --upgrade pip
"$HERE/.venv/bin/pip" install -q -r "$ROOT/backend/requirements.txt"
echo "3/4 Fetching agent settings"
CFG="$(curl -fsS -H "X-Agent-Token: $TOKEN" "${SERVER%/}/agent/config")"
"$HERE/.venv/bin/python" - "$CFG" "$HERE" "$NAME" <<'PY'
import json, sys, pathlib
cfg, here, name = json.loads(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
lines = [f"DATABASE_URL={cfg['DATABASE_URL']}", f"ENCRYPTION_KEY={cfg['ENCRYPTION_KEY']}", "STORAGE_BACKEND=db",
         f"STORAGE_DIR={here / 'storage'}", f"PORTAL_BASE_URL={cfg['PORTAL_BASE_URL']}", "HEADLESS=false",
         f"AGENT_NAME={name}"]
(here / "agent.env").write_text("\n".join(lines) + "\n")
PY
echo "4/4 Browser"
if ! ls /Applications/Google\ Chrome.app /Applications/Microsoft\ Edge.app >/dev/null 2>&1 && ! command -v google-chrome >/dev/null; then
  "$HERE/.venv/bin/python" -m playwright install chromium
fi
echo "Done. Start the agent with: ./agent/start.sh"
