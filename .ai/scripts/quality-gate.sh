#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
python3 - "$ROOT" <<'PY'
import json, subprocess, sys, pathlib
root = pathlib.Path(sys.argv[1])
config = root / '.ai/council/project.json'
try:
    obj = json.loads(config.read_text())
except (OSError, ValueError) as e:
    sys.exit(f'Quality gate FAILED: invalid configuration: {e}')
command = obj.get('test_command')
if not isinstance(command, str) or not command.strip():
    sys.exit('Quality gate FAILED: configure test_command in .ai/council/project.json first')
print(f'Running project quality gate: {command}', flush=True)
res = subprocess.run(['bash', '-lc', command], cwd=root)
sys.exit(res.returncode)
PY
