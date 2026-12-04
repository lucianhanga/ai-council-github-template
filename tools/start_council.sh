#!/usr/bin/env bash
set -euo pipefail
umask 077

cd "${COUNCIL_WORKSPACE:-/workspace}"
export CAO_MEMORY_ENABLED=false
token_path="$HOME/.cao-token"
if [ ! -f "$token_path" ]; then
  python3 -c 'import pathlib, secrets; path = pathlib.Path("'"$token_path"'"); path.write_text(secrets.token_hex(32)); path.chmod(0o600)'
fi
chmod 600 "$token_path"
export CAO_AUTH_LOCAL_TOKEN="$(< "$token_path")"
export COUNCIL_ACTION_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export DASHBOARD_HOST=0.0.0.0
export DASHBOARD_PORT=4322

for log_path in "$HOME/cao.log" "$HOME/council-dashboard.log"; do
  if [ -f "$log_path" ] && [ ! -L "$log_path" ]; then chmod 600 "$log_path"; fi
done
if [ -d "$HOME/.cao/logs" ]; then
  find "$HOME/.cao/logs" -type f -name '*.log' ! -type l -exec chmod 600 {} +
fi

"${CAO_PYTHON:-/opt/cao/bin/python}" -m tools.cao_private_server --host 127.0.0.1 --port 9889 > "$HOME/cao.log" 2>&1 &
exec python3 -m tools.council_dashboard > "$HOME/council-dashboard.log" 2>&1
