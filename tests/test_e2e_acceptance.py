import json
import os
import pathlib
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from tools import council_bootstrap, council_history, council_planning, council_publish
from tools.council_dashboard import DashboardServer
from tools.council_delivery import normalize_project
from tools.council_github import write_runtime_json
from tools.council_runs import exact_run_id, write_record
from tools.council_workflow import default_manifest, write_manifest
from tests.test_browser_regressions import (
    UpstreamHandler, make_browser_review, make_history_observations, make_statistics_observations,
)
from tests.test_delivery import base_config, fixture


ROOT = pathlib.Path(__file__).resolve().parents[1]


def file_tree(root):
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in root.rglob('*') if path.is_file() and not path.is_symlink()
    }


@unittest.skipUnless(shutil.which('rsync'), 'rsync is required for spawned-repository acceptance')
class ControlRoomAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = pathlib.Path(self.temporary.name)
        self.repo = self.root / 'disposable'
        self.upstream = None
        self.dashboard = None
        self.dashboard_thread = None
        self.upstream_thread = None
        self.base = None
        self.addCleanup(self.stop_servers)
        self.spawn_and_seed()

    def spawn_and_seed(self):
        result = subprocess.run(
            ['bash', str(ROOT / 'tools/spawn.sh'), 'new', str(self.repo)],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.repo), 'remote'], text=True), '')
        (self.repo / 'dirty-project-note.txt').write_text('Preserve this uncommitted project note.\n')
        write_manifest(self.repo, default_manifest(self.repo))
        (self.repo / 'docs/product').mkdir(parents=True, exist_ok=True)
        (self.repo / 'docs/product/vision.md').write_text('# Disposable acceptance product\n')
        run_id = exact_run_id('cao-demo', 'inc-1')
        write_record(self.repo, {
            'schema': 1, 'runId': run_id, 'repository': str(self.repo.resolve()),
            'issue': 'owner/name#42', 'change': 'add-safe-agent-workspaces',
            'terminalId': 'abc12345', 'sessionName': 'cao-demo', 'incarnation': 'inc-1',
            'role': 'implementer', 'provider': 'kimi_cli', 'model': 'unknown',
            'worktree': str(self.repo / '.cao/worktrees/abc12345'),
            'firstSeenAt': '2026-12-05T12:00:00Z', 'lastSeenAt': '2026-12-05T12:05:00Z',
        })
        review, _ = make_browser_review(self.repo, 'current', failed=True)
        _, stale_artifact = make_browser_review(self.repo, 'historical')
        stale_artifact.write_text('# historical\n\nChanged after review.\n')
        make_history_observations(self.repo)
        make_statistics_observations(self.repo)
        bootstrap = council_bootstrap.new_state('E2E <img src=x onerror=window.__xss=1>', 'Hidden product description')
        bootstrap['stage'] = 'synthesis'
        bootstrap['status'] = 'uncertain'
        bootstrap['reviewId'] = review['reviewId']
        bootstrap['sessions']['synthesis'] = 'cao-e2e-synthesis'
        bootstrap['error'] = 'Provider unavailable in the local acceptance fixture'
        council_bootstrap.write_state(self.repo, bootstrap)
        delivery = base_config()
        project_config_path = self.repo / '.ai/council/project.json'
        project_config = json.loads(project_config_path.read_text()) if project_config_path.exists() else {}
        project_config['delivery'] = delivery
        project_config_path.write_text(json.dumps(project_config, indent=2) + '\n')
        snapshot = normalize_project(fixture('valid'), delivery, '2026-12-05T12:00:00Z')
        write_runtime_json(self.repo, 'github/snapshot.json', snapshot)
        plan = council_planning.load_plan(self.repo)
        plan = council_planning.create_milestone(self.repo, {
            'key': 'RELEASE-001', 'title': 'Walking skeleton', 'description': 'First usable slice',
            'dueOn': '2026-12-31', 'state': 'open',
        }, plan['revision'])
        for item in (
            {'key': 'EPIC-001', 'title': 'Product <img src=x onerror=window.__xss=1>', 'description': 'Product epic', 'kind': 'epic', 'priority': 'high', 'parent': '', 'dependsOn': [], 'milestone': 'RELEASE-001'},
            {'key': 'FEATURE-001', 'title': 'Usable flow', 'description': 'Feature slice', 'kind': 'feature', 'priority': 'high', 'parent': 'EPIC-001', 'dependsOn': ['EPIC-001'], 'milestone': 'RELEASE-001'},
            {'key': 'TASK-001', 'title': 'Verify flow', 'description': 'Task slice', 'kind': 'task', 'priority': 'medium', 'parent': 'FEATURE-001', 'dependsOn': ['FEATURE-001'], 'milestone': 'RELEASE-001'},
        ):
            plan = council_planning.create_item(self.repo, item, plan['revision'])
        self.assertEqual(plan['approvalStatus'], 'not-approved')
        UpstreamHandler.state = {
            'id': 'abc12345', 'status': 'completed', 'provider': 'kimi_cli',
            'session_name': 'cao-demo', 'session_incarnation_id': 'inc-1',
            'status_generation': 7, 'output_generation': 3,
            'output_text': 'done', 'output_mode': 'last',
        }
        UpstreamHandler.mode = 'normal'
        UpstreamHandler.posts = 0
        UpstreamHandler.fail_sessions = False
        UpstreamHandler.fail_terminal = False
        UpstreamHandler.fail_output = False
        self.start_servers()

    def start_servers(self):
        self.upstream = ThreadingHTTPServer(('127.0.0.1', 0), UpstreamHandler)
        self.upstream_thread = threading.Thread(target=self.upstream.serve_forever, daemon=True)
        self.upstream_thread.start()
        self.start_dashboard()

    def start_dashboard(self):
        self.dashboard = DashboardServer(
            host='127.0.0.1', port=0,
            upstream_url=f'http://127.0.0.1:{self.upstream.server_port}',
            dashboard_token='cao-admin', static_dir=self.repo / 'tools/dashboard',
            project_root=self.repo, action_token='action-token',
        )
        self.dashboard_thread = threading.Thread(target=self.dashboard.serve_forever, daemon=True)
        self.dashboard_thread.start()
        self.base = f'http://127.0.0.1:{self.dashboard.server_port}'

    def stop_dashboard(self):
        if self.dashboard is not None:
            self.dashboard.shutdown()
            self.dashboard_thread.join(timeout=5)
            self.dashboard = None
            self.dashboard_thread = None

    def stop_servers(self):
        self.stop_dashboard()
        if self.upstream is not None:
            self.upstream.shutdown()
            self.upstream.server_close()
            self.upstream_thread.join(timeout=5)
            self.upstream = None
            self.upstream_thread = None

    def restart_dashboard(self):
        self.stop_dashboard()
        self.start_dashboard()

    def request(self, method, path, body=None, headers=None):
        request = urllib.request.Request(self.base + path, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            try:
                return error.code, error.read()
            finally:
                error.close()

    def assert_read_apis(self):
        for path in (
            '/api/workflow', '/api/reviews', '/api/plan', '/api/delivery', '/api/history',
            '/api/statistics', '/api/bootstrap', '/api/sessions/demo/terminals', '/api/terminals/abc12345',
        ):
            with self.subTest(path=path):
                status, body = self.request('GET', path)
                self.assertEqual(status, 200, body)
                self.assertLess(len(body), 2 * 1024 * 1024)
                self.assertNotIn(b'action-token', body)
                self.assertNotIn(b'cao-admin', body)

    def apply_update_and_restart(self):
        preserved = {
            'runtime': file_tree(self.repo / '.ai/council/runtime'),
            'vision': (self.repo / 'docs/product/vision.md').read_bytes(),
            'architecture': (self.repo / 'docs/architecture/current.md').read_bytes(),
            'workflow': (self.repo / '.ai/council/workflow.json').read_bytes(),
            'dirty': (self.repo / 'dirty-project-note.txt').read_bytes(),
            'revision': council_planning.load_plan(self.repo)['revision'],
        }
        result = subprocess.run(
            ['python3', str(ROOT / 'tools/adopt.py'), str(self.repo), '--apply'],
            cwd=ROOT, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.restart_dashboard()
        self.assert_read_apis()
        self.assertEqual(file_tree(self.repo / '.ai/council/runtime'), preserved['runtime'])
        self.assertEqual((self.repo / 'docs/product/vision.md').read_bytes(), preserved['vision'])
        self.assertEqual((self.repo / 'docs/architecture/current.md').read_bytes(), preserved['architecture'])
        self.assertEqual((self.repo / '.ai/council/workflow.json').read_bytes(), preserved['workflow'])
        self.assertEqual((self.repo / 'dirty-project-note.txt').read_bytes(), preserved['dirty'])
        self.assertEqual(council_planning.load_plan(self.repo)['revision'], preserved['revision'])
        self.assertEqual(council_planning.load_plan(self.repo)['approvalStatus'], 'not-approved')

    def test_disposable_update_restart_retention_native_preview_and_human_gates(self):
        self.assert_read_apis()
        valid_headers = {
            'Origin': self.base, 'X-Council-Token': 'action-token', 'X-Council-Intent': 'ask',
            'X-Council-Session-Incarnation': 'inc-1', 'X-Council-Status-Generation': '7',
        }
        for headers in ({}, dict(valid_headers, **{'X-Council-Token': 'wrong'}), dict(valid_headers, Origin='https://example.com')):
            with self.subTest(headers=headers):
                status, _ = self.request('POST', '/api/terminals/abc12345/messages', b'do-not-send', headers)
                self.assertIn(status, (401, 403))
        self.assertEqual(UpstreamHandler.posts, 0)
        self.apply_update_and_restart()
        with mock.patch.object(council_publish, 'read_write_token', side_effect=AssertionError('credential used')):
            preview = council_publish.publish_plan(self.repo, False, None, transport=lambda *args: self.fail('network used'))
        actions = [operation['action'] for operation in preview['operations']]
        self.assertEqual(preview['publication'], 'not-attempted')
        self.assertEqual(preview['approvalStatus'], 'not-approved')
        self.assertEqual(actions[0], 'create-milestone')
        self.assertIn('set-parent', actions)
        self.assertIn('set-blocked-by', actions)
        self.assertFalse((self.repo / '.ai/council/runtime/publication.json').exists())
        old = council_history.capture_snapshot(self.repo, {
            'schema': 1, 'project': {'id': 'PVT_test'}, 'repository': 'owner/name',
            'observedAt': '2025-12-01T09:00:00Z', 'complete': True,
            'items': [{'itemId': 'old', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': None}],
            'iterations': [], 'coverage': {}, 'errors': [],
        })
        council_history.capture_snapshot(self.repo, {
            'schema': 1, 'project': {'id': 'PVT_test'}, 'repository': 'owner/name',
            'observedAt': '2026-03-01T09:00:00Z', 'complete': True,
            'items': [{'itemId': 'current', 'status': 'done', 'iterationId': 'iter-1', 'estimate': None}],
            'iterations': [], 'coverage': {}, 'errors': [],
        })
        directory = self.repo / '.ai/council/runtime/history'
        old_path = directory / f'{old["observationId"]}.json'
        linked = directory / 'linked.json'
        linked.symlink_to(old_path)
        self.assertEqual(council_history.purge_history(self.repo, '2026-01-01T00:00:00Z'), 1)
        self.assertFalse(old_path.exists())
        self.assertTrue(linked.is_symlink())
        observations = list((self.repo / '.ai/council/runtime/run-observations').glob('*.json'))
        self.assertEqual(len(observations), 2)
        for path in observations:
            body = path.read_text()
            self.assertNotIn('output', body)
            self.assertNotIn('prompt', body)
            self.assertNotIn('token', body)
        self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in observations))

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for real-Chrome acceptance')
    def test_real_chrome_all_views_before_and_after_update_restart(self):
        chrome = next((path for path in (
            shutil.which('google-chrome'), shutil.which('chromium'),
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        ) if path and pathlib.Path(path).exists()), None)
        if not chrome:
            self.skipTest('Chrome/Chromium is required for real browser acceptance')
        self.run_browser(chrome, 'initial')
        self.apply_update_and_restart()
        self.run_browser(chrome, 'restarted')

    def run_browser(self, chrome, phase):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            debug_port = listener.getsockname()[1]
        process = subprocess.Popen([
            chrome, '--headless=new', f'--remote-debugging-port={debug_port}',
            f'--user-data-dir={self.root / f"chrome-{phase}"}', '--no-first-run', '--disable-extensions', 'about:blank',
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            environment = os.environ.copy()
            environment.update({
                'DASHBOARD_URL': self.base,
                'UPSTREAM_URL': f'http://127.0.0.1:{self.upstream.server_port}',
                'CHROME_DEBUG_PORT': str(debug_port), 'ACCEPTANCE_PHASE': phase,
            })
            result = subprocess.run(
                ['node', str(ROOT / 'tests/control_room_acceptance.mjs')],
                cwd=ROOT, env=environment, capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f'PASS {phase} cross-view acceptance', result.stdout)
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
