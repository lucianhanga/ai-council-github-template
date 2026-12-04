#!/usr/bin/env bash
set -euo pipefail

cd /workspace
export CAO_MEMORY_ENABLED=false
token_path="$HOME/.cao-token"
if [ ! -f "$token_path" ]; then
  python3 -c 'import pathlib, secrets; path = pathlib.Path("'"$token_path"'"); path.write_text(secrets.token_hex(32)); path.chmod(0o600)'
fi
export CAO_AUTH_LOCAL_TOKEN="$(< "$token_path")"
export DASHBOARD_HOST=0.0.0.0
export DASHBOARD_PORT=4322

cao-server --host 127.0.0.1 --port 9889 > "$HOME/cao.log" 2>&1 &
exec python3 -m tools.council_dashboard > "$HOME/council-dashboard.log" 2>&1
