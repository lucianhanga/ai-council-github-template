import base64
import logging
import logging.config
import os
import pathlib
import stat
import subprocess
import tempfile
import time
import unittest
import urllib.parse

from tools.cao_private_server import RedactFollowupFilter, install_followup_redaction


ROOT = pathlib.Path(__file__).resolve().parents[1]


def write_fake_python(root):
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
  if [[ "$*" == *"tools.cao_private_server"* ]]; then
    printf '%s' "$$" > "$HOME/cao.pid"
    if [[ "${CAO_TEST_BLOCK_CAO:-0}" == 1 ]]; then read -r _ < "$HOME/block"; fi
  fi
  if [[ "$*" == *"tools.council_dashboard"* ]]; then
    printf '%s' "$$" > "$HOME/dashboard.pid"
    if [[ "${CAO_TEST_BLOCK_DASHBOARD:-0}" == 1 ]]; then read -r _ < "$HOME/block"; fi
  fi
  printf 'startup\\n' > "$HOME/cao.log"
  printf 'startup\\n' > "$HOME/council-dashboard.log"
  mkdir -p "$HOME/.aws/cli-agent-orchestrator/logs"
  printf 'startup\\n' > "$HOME/.aws/cli-agent-orchestrator/logs/cao_test.log"
  printf '%s' "${CAO_AUTH_LOCAL_TOKEN:-}" > "$HOME/cao-token-value"
  printf '%s' "${COUNCIL_ACTION_TOKEN:-}" > "$HOME/action-token-value"
  printf '%s' "${HOST_JOB_TOKEN:-}" > "$HOME/host-token-value"
fi
''')
    fake_python.chmod(0o755)
    return fake_python


class CAOPrivacyTests(unittest.TestCase):
    def test_followup_filter_redacts_message_and_credentials(self):
        record = logging.LogRecord('uvicorn.access', logging.INFO, '', 0, '%s', (
            'POST /terminals/abc12345/input?%6Dessage=confidential-draft&token=secret-token&sender_id=dashboard',
        ), None)
        RedactFollowupFilter().filter(record)
        rendered = record.getMessage()
        self.assertNotIn('confidential-draft', rendered)
        self.assertNotIn('secret-token', rendered)
        self.assertEqual(rendered.count('[REDACTED]'), 2)
        self.assertIn('sender_id=dashboard', rendered)

    def test_installed_filters_redact_uvicorn_records_in_new_log_file(self):
        sensitive = 'Draft with spaces & 中文 token=inside-text'
        encoded = urllib.parse.quote(sensitive, safe='')
        path = '/terminals/abc12345/input?' + urllib.parse.urlencode({
            'message': sensitive,
            'token': 'fake-cao-token',
            'access_token': 'fake-action-token',
            'ticket': 'fake-ticket',
            'sender_id': 'dashboard',
        })
        with tempfile.TemporaryDirectory() as temporary:
            log_path = pathlib.Path(temporary) / 'uvicorn.log'
            install_followup_redaction()
            logging.config.dictConfig({
                'version': 1,
                'disable_existing_loggers': False,
                'handlers': {'test_file': {'class': 'logging.FileHandler', 'filename': str(log_path)}},
                'loggers': {
                    'uvicorn.access': {'handlers': ['test_file'], 'level': 'INFO', 'propagate': False},
                    'uvicorn.error': {'handlers': ['test_file'], 'level': 'INFO', 'propagate': False},
                },
            })
            access = logging.getLogger('uvicorn.access')
            error = logging.getLogger('uvicorn.error')
            access.info('%s - "%s %s %s" %s', '127.0.0.1', 'POST', path, 'HTTP/1.1', 200)
            error.error('WebSocket %s [accepted]', path)
            for handler in access.handlers + error.handlers:
                handler.flush()
                handler.close()
            output = log_path.read_text()
            for logger in (access, error):
                for handler in logger.handlers[:]:
                    logger.removeHandler(handler)
            for secret in (sensitive, encoded, 'fake-cao-token', 'fake-action-token', 'fake-ticket'):
                self.assertNotIn(secret, output)
            self.assertIn('[REDACTED]', output)
            self.assertIn('sender_id=dashboard', output)

    def test_output_range_bytes_preserve_exact_boundaries_and_identity(self):
        reader = getattr(__import__('tools.cao_private_server', fromlist=['read_output_range_payload']), 'read_output_range_payload', None)
        self.assertIsNotNone(reader, 'byte-exact output range support is missing')
        with tempfile.TemporaryDirectory() as temporary:
            log_dir = pathlib.Path(temporary)
            content = ('a' * 16383 + 'é€🚀Z').encode('utf-8')
            (log_dir / 'abc12345.log').write_bytes(content)
            first = reader(log_dir, 'abc12345', 0, 16384)
            self.assertEqual(first['offset'], 0)
            self.assertEqual(first['bytesRead'], 16384)
            self.assertEqual(first['size'], len(content))
            self.assertEqual(base64.b64decode(first['dataBase64']), content[:16384])
            second = reader(log_dir, 'abc12345', first['bytesRead'], 16384)
            self.assertEqual(base64.b64decode(second['dataBase64']), content[16384:])
            with self.assertRaises(OSError):
                reader(log_dir, 'abc12345', len(content) + 100, 10)
            with self.assertRaises(OSError):
                reader(log_dir, 'def67890', 0, 10)
            (log_dir / 'abc12345.log').write_bytes(content[:20])
            with self.assertRaises(OSError):
                reader(log_dir, 'abc12345', len(content), 10)

    def test_output_range_bytes_reject_symlinks_and_invalid_ranges(self):
        reader = getattr(__import__('tools.cao_private_server', fromlist=['read_output_range_payload']), 'read_output_range_payload', None)
        self.assertIsNotNone(reader, 'byte-exact output range support is missing')
        with tempfile.TemporaryDirectory() as temporary:
            log_dir = pathlib.Path(temporary)
            target = log_dir / 'target'
            target.write_text('secret-free fixture')
            (log_dir / 'abc12345.log').symlink_to(target)
            for terminal_id, offset, length in (
                ('abc12345', 0, 1), ('not-a-terminal', 0, 1),
                ('abc12345', -1, 1), ('abc12345', 0, 0), ('abc12345', 0, 16385),
            ):
                with self.subTest(terminal_id=terminal_id, offset=offset, length=length):
                    with self.assertRaises((OSError, ValueError)):
                        reader(log_dir, terminal_id, offset, length)

    def test_startup_separates_tokens_and_secures_controlled_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            fake_python = write_fake_python(root)
            for relative in (
                'cao.log', 'council-dashboard.log',
                '.aws/cli-agent-orchestrator/logs/cao_test.log',
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('existing\n')
                path.chmod(0o644)
            env = os.environ.copy()
            env.update({
                'HOME': str(root),
                'PATH': f'{fake_python.parent}:{env["PATH"]}',
                'COUNCIL_WORKSPACE': str(root),
                'CAO_PYTHON': str(fake_python),
            })
            result = subprocess.run(
                ['bash', str(ROOT / 'tools/start_council.sh')],
                cwd=root, env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((root / 'cao-token-value').read_text(), 'fake-cao-token')
            self.assertEqual((root / 'host-token-value').read_text(), '')
            env.update({
                'CAO_AUTH_LOCAL_TOKEN': 'fake-cao-token',
                'HOST_JOB_TOKEN': 'fake-host-token',
                'HOST_JOB_PORT': '45678',
            })
            result = subprocess.run(
                ['bash', str(ROOT / 'tools/start_dashboard.sh')],
                cwd=root, env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((root / 'action-token-value').read_text(), 'fake-action-token')
            self.assertEqual((root / 'host-token-value').read_text(), 'fake-host-token')
            for relative in (
                'cao.log', 'council-dashboard.log',
                '.aws/cli-agent-orchestrator/logs/cao_test.log',
            ):
                self.assertEqual(stat.S_IMODE((root / relative).stat().st_mode), 0o600, relative)

    def test_dashboard_requires_cao_and_host_credentials(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            fake_python = write_fake_python(root)
            env = os.environ.copy()
            env.update({
                'HOME': str(root),
                'PATH': f'{fake_python.parent}:{env["PATH"]}',
                'COUNCIL_WORKSPACE': str(root),
                'CAO_PYTHON': str(fake_python),
            })
            env.pop('CAO_AUTH_LOCAL_TOKEN', None)
            env.pop('HOST_JOB_TOKEN', None)
            env.pop('HOST_JOB_PORT', None)
            result = subprocess.run(
                ['bash', str(ROOT / 'tools/start_dashboard.sh')],
                cwd=root, env=env, capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / 'dashboard.pid').exists())

    def test_cao_startup_forwards_sigterm_and_reaps_server(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            os.mkfifo(root / 'block')
            fake_python = write_fake_python(root)
            env = os.environ.copy()
            env.update({
                'HOME': str(root),
                'PATH': f'{fake_python.parent}:{env["PATH"]}',
                'COUNCIL_WORKSPACE': str(root),
                'CAO_PYTHON': str(fake_python),
                'CAO_TEST_BLOCK_CAO': '1',
                'CAO_TEST_BLOCK_DASHBOARD': '1',
            })
            launcher = subprocess.Popen(
                ['bash', str(ROOT / 'tools/start_council.sh')],
                cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            pids = []
            try:
                for _ in range(500):
                    if (root / 'cao.pid').exists():
                        break
                    if launcher.poll() is not None:
                        self.fail('Launcher exited before the CAO process started')
                    time.sleep(0.02)
                self.assertTrue((root / 'cao.pid').exists())
                pids = [int((root / 'cao.pid').read_text())]
                launcher.terminate()
                stdout, stderr = launcher.communicate(timeout=5)
                self.assertEqual(launcher.returncode, 143, stdout + stderr)
                for pid in pids:
                    with self.assertRaises(ProcessLookupError, msg=f'Process {pid} survived launcher SIGTERM'):
                        os.kill(pid, 0)
            finally:
                if launcher.poll() is None:
                    launcher.kill()
                    launcher.wait()
                for pid in pids:
                    try:
                        os.kill(pid, 15)
                    except ProcessLookupError:
                        pass

    def test_startup_refuses_symlink_token_and_log_paths(self):
        for relative, script in (('.cao-token', 'start_council.sh'), ('cao.log', 'start_council.sh'), ('council-dashboard.log', 'start_dashboard.sh')):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                root = pathlib.Path(temporary)
                fake_python = write_fake_python(root)
                target = root / 'target'
                target.write_text('unchanged\n')
                (root / relative).symlink_to(target)
                env = os.environ.copy()
                env.update({
                    'HOME': str(root),
                    'PATH': f'{fake_python.parent}:{env["PATH"]}',
                    'COUNCIL_WORKSPACE': str(root),
                    'CAO_PYTHON': str(fake_python),
                    'CAO_AUTH_LOCAL_TOKEN': 'fake-cao-token',
                    'HOST_JOB_TOKEN': 'fake-host-token',
                    'HOST_JOB_PORT': '45678',
                })
                result = subprocess.run(
                    ['bash', str(ROOT / 'tools' / script)],
                    cwd=root, env=env, capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(target.read_text(), 'unchanged\n')


if __name__ == '__main__':
    unittest.main()
