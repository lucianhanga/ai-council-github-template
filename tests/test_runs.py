import datetime
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.council_runs import RunRecordError, link_run, load_records, public_terminal, write_record


NOW = datetime.datetime(2026, 12, 5, 12, 0, tzinfo=datetime.timezone.utc)
LATER = datetime.datetime(2026, 12, 5, 12, 5, tzinfo=datetime.timezone.utc)


class RunRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.env = patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'fake-cao-token'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.current = {
            'id': 'abc12345',
            'session_name': 'cao-demo',
            'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli',
            'model': 'kimi-code/k3.1-pro',
            'worktree': str(self.root / '.cao/worktrees/abc12345'),
        }
        self.calls = []

    def transport(self, request, timeout, max_bytes):
        self.calls.append((request.full_url, dict(request.header_items())))
        return self.current

    def link(self, **overrides):
        values = {
            'root': self.root, 'terminal_id': 'abc12345', 'issue': 'owner/name#42',
            'change': 'add-safe-agent-workspaces', 'role': 'implementer',
            'expected_incarnation': 'inc-1', 'transport': self.transport, 'now': NOW,
        }
        values.update(overrides)
        return link_run(**values)

    def test_valid_link_creates_exact_record_and_updates_last_seen(self):
        record = self.link()
        self.assertEqual(record['repository'], str(self.root.resolve()))
        self.assertEqual(record['issue'], 'owner/name#42')
        self.assertEqual(record['role'], 'implementer')
        self.assertEqual(record['incarnation'], 'inc-1')
        self.assertNotIn('message', record)
        self.assertNotIn('output', record)
        self.assertEqual(len(record['runId']), 64)
        path = self.root / '.ai/council/runtime/runs' / f"{record['runId']}.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.calls[0][0], 'http://127.0.0.1:9889/terminals/abc12345')
        self.assertNotIn('fake-cao-token', json.dumps(record))
        second = self.link(now=LATER)
        self.assertEqual(second['runId'], record['runId'])
        self.assertEqual(second['firstSeenAt'], record['firstSeenAt'])
        self.assertGreater(second['lastSeenAt'], record['lastSeenAt'])
        self.assertEqual(len(load_records(self.root)['runs']), 1)

    def test_stale_incarnation_fails_without_overwriting_previous_run(self):
        record = self.link()
        path = self.root / '.ai/council/runtime/runs' / f"{record['runId']}.json"
        before = path.read_bytes()
        self.current['session_incarnation_id'] = 'inc-2'
        with self.assertRaisesRegex(RunRecordError, 'incarnation'):
            self.link()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(load_records(self.root)['runs'][0]['incarnation'], 'inc-1')

    def test_cross_repository_and_symlink_worktrees_are_rejected(self):
        outside = self.root.parent / 'outside-worktree'
        for value in (str(outside), None):
            with self.subTest(value=value):
                if value is None:
                    link = self.root / '.cao/worktrees/abc12345'
                    link.parent.mkdir(parents=True, exist_ok=True)
                    outside.mkdir(exist_ok=True)
                    link.symlink_to(outside, target_is_directory=True)
                    self.current['worktree'] = str(link)
                else:
                    self.current['worktree'] = value
                with self.assertRaisesRegex(RunRecordError, 'worktree'):
                    self.link()
                self.assertEqual(load_records(self.root)['runs'], [])

    def test_invalid_fields_fail_before_cao_read(self):
        cases = (
            {'issue': 'invalid'}, {'change': 'not valid'}, {'role': 'unknown'},
            {'terminal_id': 'not-hex'}, {'expected_incarnation': ''},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(RunRecordError):
                    self.link(**overrides)
        self.assertEqual(self.calls, [])

    def test_write_rejects_unknown_fields_and_run_id_mismatch(self):
        record = self.link()
        unknown = dict(record, output='raw transcript')
        with self.assertRaisesRegex(RunRecordError, 'unknown'):
            write_record(self.root, unknown)
        mismatched = dict(record, runId='0' * 64)
        with self.assertRaisesRegex(RunRecordError, 'runId'):
            write_record(self.root, mismatched)

    def test_atomic_write_failure_preserves_existing_bytes(self):
        record = self.link()
        path = self.root / '.ai/council/runtime/runs' / f"{record['runId']}.json"
        before = path.read_bytes()
        with patch('tools.council_runs.atomic_write', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.link(now=LATER)
        self.assertEqual(path.read_bytes(), before)

    def test_public_terminal_identity_excludes_secrets_and_untrusted_output(self):
        public = public_terminal(dict(self.current, token='must-not-appear', output='private transcript'))
        self.assertEqual(public['incarnation'], 'inc-1')
        self.assertNotIn('token', public)
        self.assertNotIn('output', public)
        self.assertNotIn('must-not-appear', json.dumps(public))

    def test_direct_cli_help_does_not_need_cao_or_credentials(self):
        env = os.environ.copy()
        env.pop('PYTHONPATH', None)
        result = subprocess.run(
            [sys.executable, 'tools/council_runs.py', 'link', '--help'],
            cwd=pathlib.Path(__file__).resolve().parents[1], env=env,
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('--incarnation', result.stdout)
        self.assertNotIn('fake-cao-token', result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
