#!/usr/bin/env bash
set -euo pipefail
umask 077

cd "${COUNCIL_WORKSPACE:-/workspace}"
export CAO_MEMORY_ENABLED=false
token_path="$HOME/.cao-token"
for runtime_path in "$token_path" "$HOME/cao.log" "$HOME/council-dashboard.log"; do
  if [ -L "$runtime_path" ] || { [ -e "$runtime_path" ] && [ ! -f "$runtime_path" ]; }; then
    printf 'Refusing non-regular runtime path: %s\n' "$runtime_path" >&2
    exit 1
  fi
done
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
cao_home="${CAO_HOME_DIR:-$HOME/.aws/cli-agent-orchestrator}"
if [ -d "$cao_home/logs" ]; then
  find "$cao_home/logs" -type f -name '*.log' ! -type l -exec chmod 600 {} +
fi

cao_pid=''
dashboard_pid=''
cleanup() {
  for pid in "$dashboard_pid" "$cao_pid"; do
    if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || true; fi
  done
  for pid in "$dashboard_pid" "$cao_pid"; do
    if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || true; fi
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

"${CAO_PYTHON:-/opt/cao/bin/python}" -m tools.cao_private_server --host 127.0.0.1 --port 9889 > "$HOME/cao.log" 2>&1 &
cao_pid=$!
python3 -m tools.council_dashboard > "$HOME/council-dashboard.log" 2>&1 &
dashboard_pid=$!
if wait "$dashboard_pid"; then
  exit 0
else
  exit "$?"
fi
