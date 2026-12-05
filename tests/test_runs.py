import datetime
import json
import os
import threading
import urllib.request
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tools.council_github import atomic_write as github_atomic_write
from tools.council_runs import RunRecordError, http_terminal_transport, link_run, load_records, public_terminal, read_current_terminal, write_record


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
        def fail_record(path, body):
            if pathlib.Path(path).name == f"{record['runId']}.json":
                raise OSError('disk full')
            return github_atomic_write(path, body)

        with patch('tools.council_runs.atomic_write', side_effect=fail_record):
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.link(now=LATER)
        self.assertEqual(path.read_bytes(), before)

    def test_public_terminal_identity_excludes_secrets_and_untrusted_output(self):
        public = public_terminal(dict(self.current, token='must-not-appear', output='private transcript'))
        self.assertEqual(public['incarnation'], 'inc-1')
        self.assertNotIn('token', public)
        self.assertNotIn('output', public)
        self.assertNotIn('must-not-appear', json.dumps(public))

    def test_repeat_link_rejects_association_and_metadata_changes(self):
        record = self.link()
        path = self.root / '.ai/council/runtime/runs' / f"{record['runId']}.json"
        before = path.read_bytes()
        with self.assertRaisesRegex(RunRecordError, 'differs from the existing run'):
            self.link(issue='other/repo#99', change='other-change', role='reviewer')
        self.assertEqual(path.read_bytes(), before)

    def test_oversized_link_is_rejected_before_any_write(self):
        self.current['worktree'] = str(self.root / ('x' * 66_000))
        with self.assertRaisesRegex(RunRecordError, '64 KiB'):
            self.link()
        self.assertEqual(load_records(self.root)['runs'], [])

    def test_schema_and_timestamp_contract_is_strict(self):
        record = self.link()
        for overrides in (
            {'schema': True},
            {'firstSeenAt': '2026-12-05'},
            {'firstSeenAt': '2026-12-05T13:00:00', 'lastSeenAt': '2026-12-05T12:00:00Z'},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(RunRecordError):
                    write_record(self.root, dict(record, **overrides))

    def test_load_records_enforces_filename_and_duplicate_identity(self):
        record = self.link()
        path = self.root / '.ai/council/runtime/runs' / f"{record['runId']}.json"
        duplicate = path.with_name('duplicate.json')
        duplicate.write_bytes(path.read_bytes())
        result = load_records(self.root)
        self.assertEqual(len(result['runs']), 1)
        self.assertTrue(any('filename' in error or 'duplicate' in error for error in result['errors']))

    def test_load_records_stops_at_count_and_aggregate_bounds(self):
        base = self.link()
        for index in range(200):
            record = dict(base)
            record['sessionName'] = f'session-{index}'
            record['incarnation'] = f'inc-{index}'
            record['runId'] = __import__('tools.council_runs', fromlist=['exact_run_id']).exact_run_id(record['sessionName'], record['incarnation'])
            write_record(self.root, record)
        result = load_records(self.root)
        self.assertLessEqual(len(result['runs']), 200)
        self.assertTrue(any('200-record' in error for error in result['errors']))

    def test_load_records_enforces_aggregate_byte_bound(self):
        base = self.link()
        for index in range(18):
            record = dict(base)
            record['sessionName'] = f'large-{index}'
            record['incarnation'] = f'inc-large-{index}'
            record['worktree'] = str(self.root / (str(index) + 'x' * 60_000))
            record['runId'] = __import__('tools.council_runs', fromlist=['exact_run_id']).exact_run_id(record['sessionName'], record['incarnation'])
            write_record(self.root, record)
        result = load_records(self.root)
        self.assertTrue(any('aggregate-read' in error for error in result['errors']))
        self.assertLessEqual(len(result['runs']), 18)

    def test_show_rejects_terminal_path_injection_before_transport(self):
        with self.assertRaises(RunRecordError):
            read_current_terminal('../health?review=1', self.transport)
        self.assertEqual(self.calls, [])

    def test_redirect_is_refused_without_forwarding_authorization(self):
        hits = []

        class Redirect(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(302)
                self.send_header('Location', f'http://127.0.0.1:{second.server_port}/stolen')
                self.end_headers()

        class Destination(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                hits.append(self.headers.get('Authorization'))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{}')

        second = ThreadingHTTPServer(('127.0.0.1', 0), Destination)
        threading.Thread(target=second.serve_forever, daemon=True).start()
        first = ThreadingHTTPServer(('127.0.0.1', 0), Redirect)
        threading.Thread(target=first.serve_forever, daemon=True).start()
        try:
            request = urllib.request.Request(f'http://127.0.0.1:{first.server_port}/terminals/abc12345', headers={'Authorization': 'Bearer fake-cao-token'})
            with self.assertRaisesRegex(RunRecordError, 'redirect'):
                http_terminal_transport(request, 5, 1024)
            self.assertEqual(hits, [])
        finally:
            first.shutdown()
            second.shutdown()
            first.server_close()
            second.server_close()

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
