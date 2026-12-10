#!/usr/bin/env bash
set -euo pipefail
umask 077

cd "${COUNCIL_WORKSPACE:-/workspace}"
: "${CAO_AUTH_LOCAL_TOKEN:?CAO authentication is required}"
: "${HOST_JOB_TOKEN:?Host job broker authentication is required}"
: "${HOST_JOB_PORT:?Host job broker port is required}"
export CAO_API_URL="${CAO_API_URL:-http://council:9889}"
export COUNCIL_ACTION_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export DASHBOARD_HOST=0.0.0.0
export DASHBOARD_PORT=4322
log_path="$HOME/council-dashboard.log"
pid_path="$HOME/dashboard-launcher.pid"
for runtime_path in "$log_path" "$pid_path"; do
  if [ -L "$runtime_path" ] || { [ -e "$runtime_path" ] && [ ! -f "$runtime_path" ]; }; then
    printf 'Refusing non-regular runtime path: %s\n' "$runtime_path" >&2
    exit 1
  fi
done
if [ -f "$log_path" ]; then chmod 600 "$log_path"; fi
printf '%s' "$$" > "$pid_path"
chmod 600 "$pid_path"
exec python3 -m tools.council_dashboard > "$log_path" 2>&1
