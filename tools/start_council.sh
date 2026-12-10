#!/usr/bin/env bash
set -euo pipefail
umask 077

cd "${COUNCIL_WORKSPACE:-/workspace}"
export CAO_MEMORY_ENABLED=false
token_path="$HOME/.cao-token"
for runtime_path in "$token_path" "$HOME/cao.log" "$HOME/cao-launcher.pid"; do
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
printf '%s' "$$" > "$HOME/cao-launcher.pid"
chmod 600 "$HOME/cao-launcher.pid"

if [ -f "$HOME/cao.log" ] && [ ! -L "$HOME/cao.log" ]; then chmod 600 "$HOME/cao.log"; fi
cao_home="${CAO_HOME_DIR:-$HOME/.aws/cli-agent-orchestrator}"
if [ -d "$cao_home/logs" ]; then
  find "$cao_home/logs" -type f -name '*.log' ! -type l -exec chmod 600 {} +
fi

cao_pid=''
cleanup() {
  if [ -n "$cao_pid" ]; then kill "$cao_pid" 2>/dev/null || true; fi
  if [ -n "$cao_pid" ]; then wait "$cao_pid" 2>/dev/null || true; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

"${CAO_PYTHON:-/opt/cao/bin/python}" -m tools.cao_private_server --host 0.0.0.0 --port 9889 > "$HOME/cao.log" 2>&1 &
cao_pid=$!
if wait "$cao_pid"; then
  exit 0
else
  exit "$?"
fi
