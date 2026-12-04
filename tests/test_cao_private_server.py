import importlib.util
import logging
import os
import pathlib
import stat
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class CAOPrivacyTests(unittest.TestCase):
    def test_followup_filter_redacts_message_and_credentials(self):
        spec = importlib.util.find_spec('tools.cao_private_server')
        self.assertIsNotNone(spec, 'private CAO wrapper is missing')
        from tools.cao_private_server import RedactFollowupFilter

        record = logging.LogRecord('uvicorn.access', logging.INFO, '', 0, '%s', (
            'POST /terminals/abc12345/input?%6Dessage=confidential-draft&token=secret-token&sender_id=dashboard',
        ), None)
        RedactFollowupFilter().filter(record)
        rendered = record.getMessage()
        self.assertNotIn('confidential-draft', rendered)
        self.assertNotIn('secret-token', rendered)
        self.assertEqual(rendered.count('[REDACTED]'), 2)
        self.assertIn('sender_id=dashboard', rendered)

    def test_startup_separates_tokens_and_secures_controlled_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            bin_dir = root / 'bin'
            bin_dir.mkdir()
            fake_python = bin_dir / 'python3'
            fake_python.write_text('''#!/usr/bin/env bash
set -eu
if [[ "$*" == *"cao-token"* && "$*" == *"token_hex"* ]]; then
  printf 'fake-cao-token' > "$HOME/.cao-token"
  chmod 600 "$HOME/.cao-token"
elif [[ "$*" == *"token_hex"* ]]; then
  printf 'fake-action-token'
else
  printf 'startup\\n' > "$HOME/cao.log"
  printf 'startup\\n' > "$HOME/council-dashboard.log"
  mkdir -p "$HOME/.cao/logs"
  printf 'startup\\n' > "$HOME/.cao/logs/cao_test.log"
  printf '%s' "${CAO_AUTH_LOCAL_TOKEN:-}" > "$HOME/cao-token-value"
  printf '%s' "${COUNCIL_ACTION_TOKEN:-}" > "$HOME/action-token-value"
fi
''')
            fake_python.chmod(0o755)
            for relative in ('cao.log', 'council-dashboard.log', '.cao/logs/cao_test.log'):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('existing\n')
                path.chmod(0o644)
            env = os.environ.copy()
            env.update({
                'HOME': str(root),
                'PATH': f'{bin_dir}:{env["PATH"]}',
                'COUNCIL_WORKSPACE': str(root),
                'CAO_PYTHON': str(fake_python),
            })
            result = subprocess.run(
                ['bash', str(ROOT / 'tools/start_council.sh')],
                cwd=root, env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((root / 'cao-token-value').read_text(), 'fake-cao-token')
            self.assertEqual((root / 'action-token-value').read_text(), 'fake-action-token')
            for relative in ('cao.log', 'council-dashboard.log', '.cao/logs/cao_test.log'):
                self.assertEqual(stat.S_IMODE((root / relative).stat().st_mode), 0o600, relative)


if __name__ == '__main__':
    unittest.main()
