import importlib
import importlib.util
import json
import pathlib
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tools.council_runs import exact_run_id, write_record


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_statistics'), 'statistics model is missing')
        self.statistics = importlib.import_module('tools.council_statistics')

    def write_run(self, name, provider='claude_code', role='reviewer'):
        run_id = exact_run_id(f'cao-{name}', f'inc-{name}')
        write_record(self.root, {
            'schema': 1, 'runId': run_id, 'repository': str(self.root.resolve()),
            'issue': 'owner/name#42', 'change': 'add-agent-statistics',
            'terminalId': f'{abs(hash(name)) % 0xffffffff:08x}', 'sessionName': f'cao-{name}',
            'incarnation': f'inc-{name}', 'role': role, 'provider': provider, 'model': 'model',
            'worktree': str(self.root / '.worktrees' / name),
            'firstSeenAt': '2026-01-01T12:00:00Z', 'lastSeenAt': '2026-01-01T12:05:00Z',
        })
        return run_id

    def terminal(self, name, run_id, status):
        return {
            'id': f'{abs(hash(name)) % 0xffffffff:08x}', 'provider': 'claude_code',
            'sessionName': f'cao-{name}', 'session_incarnation_id': f'inc-{name}', 'status': status,
        }

    def test_exact_current_past_health_and_reused_identity(self):
        current_id = self.write_run('current', provider='claude_code', role='reviewer')
        past_id = self.write_run('past', provider='codex', role='implementer')
        reused_id = self.write_run('reused', provider='kimi_cli', role='reviewer')
        model = self.statistics.derive_statistics(self.root, [
            self.terminal('current', current_id, 'processing'),
            dict(self.terminal('past', past_id, 'completed'), session_incarnation_id='different-incarnation'),
            dict(self.terminal('reused', reused_id, 'idle')),
        ], now='2026-01-01T12:10:00Z')
        self.assertEqual(model['current'], 2)
        self.assertEqual(model['past'], 1)
        self.assertEqual(model['providers'], {'claude_code': 1, 'kimi_cli': 1})
        self.assertEqual(model['roles'], {'reviewer': 2})
        self.assertEqual(model['health']['processing'], 1)
        self.assertEqual(model['health']['idle'], 1)

    def test_cao_outage_is_unknown_not_healthy_or_zero(self):
        self.write_run('one')
        model = self.statistics.derive_statistics(self.root, None, now='2026-01-01T12:10:00Z')
        self.assertIsNone(model['current'])
        self.assertIsNone(model['health'])
        self.assertEqual(model['past'], 1)
        self.assertTrue(model['errors'])

    def test_duration_average_censoring_and_cutoff_are_explicit(self):
        current_id = self.write_run('current')
        self.write_run('completed', provider='codex', role='implementer')
        model = self.statistics.derive_statistics(self.root, [
            self.terminal('current', current_id, 'processing'),
            self.terminal('completed', exact_run_id('cao-completed', 'inc-completed'), 'completed'),
        ], now='2026-01-01T12:10:00Z')
        durations = model['durations']
        self.assertEqual(durations['covered'], 2)
        self.assertEqual(durations['censored'], 1)
        self.assertEqual(durations['averageObservedSeconds'], 450.0)
        self.assertEqual(durations['averageCompletedSeconds'], 300.0)
        self.assertEqual(durations['cutoff'], '2026-01-01T12:10:00Z')
        self.assertTrue(durations['provisional'])

    def test_only_verified_completion_contributes_to_completed_average(self):
        for status in ('missing', 'error', 'outage'):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as isolated:
                self.root = pathlib.Path(isolated)
                run_id = self.write_run(status)
                terminals = None if status == 'outage' else [] if status == 'missing' else [self.terminal(status, run_id, 'error')]
                model = self.statistics.derive_statistics(self.root, terminals, now='2026-01-01T12:10:00Z')
                self.assertIsNone(model['durations']['averageCompletedSeconds'])
                self.assertEqual(model['durations']['covered'], 1)

    def capture(self, observed_at, entries, terminal_status='processing'):
        runs = []
        terminals = []
        for name in entries:
            run_id = self.write_run(name)
            runs.append(run_id)
            terminals.append(self.terminal(name, run_id, terminal_status))
        return self.statistics.capture_observation(self.root, terminals, now=observed_at)

    def test_capture_is_private_atomic_and_idempotent(self):
        record = self.capture('2026-01-01T12:00:00Z', ['one'])
        self.assertEqual(record['runs'][0]['status'], 'processing')
        self.assertNotIn('provider', record['runs'][0])
        self.assertNotIn('output', json.dumps(record))
        directory = self.root / '.ai/council/runtime/run-observations'
        path = directory / f"{record['observationId']}.json"
        before = path.read_bytes()
        repeated = self.capture('2026-01-01T12:00:00Z', ['one'])
        self.assertEqual(repeated['observationId'], record['observationId'])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(ValueError):
            self.statistics.capture_observation(self.root, None, now='2026-01-01T12:01:00Z')
        self.assertEqual(path.read_bytes(), before)

    def test_time_weighted_parallelism_has_coverage_and_gaps(self):
        self.capture('2026-01-01T12:00:00Z', ['one'])
        self.capture('2026-01-01T12:00:30Z', ['one', 'two'])
        self.capture('2026-01-01T12:01:00Z', ['one', 'two'])
        self.capture('2026-01-01T12:10:00Z', [], terminal_status='completed')
        model = self.statistics.load_parallelism(self.root)
        self.assertEqual(model['coveredSeconds'], 60.0)
        self.assertEqual(model['averageProcessing'], 1.5)
        self.assertEqual(len(model['gaps']), 1)
        self.assertEqual(model['series'][1]['processing'], 2)
        self.assertEqual(model['cutoff'], '2026-01-01T12:10:00Z')

    def test_fixed_internal_cao_service_is_accepted(self):
        response = mock.Mock(status=200)
        response.read.return_value = b'[]'
        connection = mock.Mock()
        connection.getresponse.return_value = response
        with mock.patch.object(self.statistics.http.client, 'HTTPConnection', return_value=connection) as factory:
            terminals = self.statistics.read_current_terminals('council', 9889, 'secret')
        self.assertEqual(terminals, [])
        factory.assert_called_once_with('council', 9889, timeout=10)
        self.assertEqual(connection.request.call_args.kwargs['headers']['Host'], '127.0.0.1:9889')

    def test_zero_samples_are_known_only_when_observed(self):
        empty = self.statistics.load_parallelism(self.root)
        self.assertIsNone(empty['averageProcessing'])
        self.assertIsNone(empty['coveredSeconds'])
        self.capture('2026-01-01T12:00:00Z', [], terminal_status='completed')
        model = self.statistics.load_parallelism(self.root)
        self.assertIsNone(model['averageProcessing'])
        self.assertEqual(model['coveredSeconds'], 0)
        with tempfile.TemporaryDirectory() as isolated:
            self.root = pathlib.Path(isolated)
            self.capture('2026-01-01T12:01:00Z', ['active'], terminal_status='processing')
            active = self.statistics.load_parallelism(self.root)
            self.assertIsNone(active['averageProcessing'])
            self.assertEqual(active['series'][-1]['processing'], 1)

    def test_over_100_sessions_fail_instead_of_silently_truncating(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                body = json.dumps([{'name': f'session-{index}'} for index in range(101)]).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(ValueError):
                self.statistics.read_current_terminals('127.0.0.1', server.server_port, 'fake-token')
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def test_malformed_observation_does_not_hide_valid_samples(self):
        self.capture('2026-01-01T12:00:00Z', ['one'])
        directory = self.root / '.ai/council/runtime/run-observations'
        (directory / 'bad.json').write_text('{invalid')
        model = self.statistics.load_parallelism(self.root)
        self.assertEqual(len(model['series']), 1)
        self.assertTrue(model['errors'])


if __name__ == '__main__':
    unittest.main()
