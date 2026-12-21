import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tools.council_dashboard import DashboardServer
from tools.council_runs import exact_run_id, write_record
from tools.council_review import assign_reviewer, record_reviewer, start_review
from tools.council_history import capture_snapshot
from tools.council_statistics import capture_observation


ROOT = pathlib.Path(__file__).resolve().parents[1]


class UpstreamHandler(BaseHTTPRequestHandler):
    state = {}
    mode = 'normal'
    posts = 0
    fail_sessions = False
    fail_terminal = False
    fail_output = False

    def log_message(self, *args):
        pass

    def send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/control':
            self.send_json({'posts': type(self).posts, 'state': type(self).state})
            return
        if self.path == '/sessions' and type(self).fail_sessions:
            self.send_error(503)
            return
        if self.path == '/terminals/abc12345' and type(self).fail_terminal:
            self.send_error(503)
            return
        if self.path == '/terminals/abc12345/output?mode=last' and type(self).fail_output:
            self.send_error(503)
            return
        routes = {
            '/health': {'status': 'ok'},
            '/sessions': [{'id': 'session-1', 'name': 'demo'}],
            '/sessions/demo/terminals': [{'id': 'abc12345', 'provider': 'kimi_cli', 'working_directory': '/workspace'}],
            '/terminals/abc12345': type(self).state,
            '/terminals/abc12345/output?mode=last': {
                'output': type(self).state.get('output_text', 'done'),
                'mode': type(self).state.get('output_mode', 'last'),
            },
            '/agents/providers': [{'name': 'kimi_cli', 'installed': True}],
        }
        if self.path in routes:
            self.send_json(routes[self.path])
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == '/control':
            payload = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))))
            if 'state' in payload:
                type(self).state.update(payload['state'])
            if 'mode' in payload:
                type(self).mode = payload['mode']
            if 'fail_sessions' in payload:
                type(self).fail_sessions = payload['fail_sessions']
            if 'fail_terminal' in payload:
                type(self).fail_terminal = payload['fail_terminal']
            if 'fail_output' in payload:
                type(self).fail_output = payload['fail_output']
            self.send_json({'ok': True})
            return
        type(self).posts += 1
        if type(self).mode == '409':
            self.send_json({'error': 'ambiguous upstream refusal'}, 409)
            return
        self.send_json({'success': True, 'dispatch_boundary': type(self).state['output_generation']})


def make_browser_review(project, name, failed=False):
    relative = f'docs/architecture/{name}.md'
    artifact = project / relative
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(f'# {name}\n\nBrowser architecture fixture.\n\n<img src=x onerror=alert(1)> and <a href="https://example.invalid">literal links</a>.\n')
    review = start_review(project, relative)
    for index, provider in enumerate(('claude_code', 'codex')):
        worktree = project / '.worktrees' / f'{name}-{provider}'
        worktree.mkdir(parents=True)
        (worktree / '.git').write_text('gitdir: fixture\n')
        run_id = exact_run_id(f'cao-{name}-{provider}', f'inc-{name}-{provider}')
        write_record(project, {
            'schema': 1, 'runId': run_id, 'repository': str(project.resolve()),
            'issue': 'owner/name#42', 'change': 'add-independent-architecture-review',
            'terminalId': f'abc1234{index}', 'sessionName': f'cao-{name}-{provider}',
            'incarnation': f'inc-{name}-{provider}', 'role': 'reviewer', 'provider': provider,
            'model': f'{provider}-model', 'worktree': str(worktree),
            'firstSeenAt': '2026-12-05T12:00:00Z', 'lastSeenAt': '2026-12-05T12:05:00Z',
        })
        assign_reviewer(project, review['reviewId'], provider, run_id)
        status = 'failed' if failed and provider == 'codex' else 'complete'
        findings = [] if status == 'failed' else [{
            'id': f'{name}-boundary', 'severity': 'high',
            'evidence': '<img src=x onerror=alert(1)> browser evidence',
            'location': f'{relative}:3',
        }]
        input_path = project / f'.ai/council/runtime/review-input/{name}-{provider}.json'
        input_path.parent.mkdir(parents=True, exist_ok=True)
        input_path.write_text(json.dumps({'status': status, 'findings': findings}))
        review = record_reviewer(project, review['reviewId'], provider, str(input_path.relative_to(project)))
    return review, artifact


def make_history_observations(project):
    snapshots = [
        ('2026-01-01T09:00:00Z', [
            {'itemId': 'item-a', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 2},
            {'itemId': 'item-b', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 3},
        ]),
        ('2026-01-02T09:00:00Z', [
            {'itemId': 'item-a', 'status': 'done', 'iterationId': 'iter-1', 'estimate': 2},
            {'itemId': 'item-b', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 3},
            {'itemId': 'item-c', 'status': 'todo', 'iterationId': 'iter-1', 'estimate': 1},
        ]),
    ]
    for observed_at, items in snapshots:
        capture_snapshot(project, {
            'schema': 1, 'project': {'id': 'PVT_test'}, 'repository': 'owner/name',
            'observedAt': observed_at, 'complete': True, 'items': items,
            'iterations': [{'id': 'iter-1', 'title': 'Sprint 1', 'startDate': '2026-01-01', 'duration': 14}],
            'coverage': {}, 'errors': [],
        })


def make_statistics_observations(project):
    for observed_at, status in [('2026-01-01T12:00:00Z', 'processing'), ('2026-01-01T12:00:30Z', 'completed')]:
        capture_observation(project, [{
            'id': 'abc12345', 'session_name': 'cao-demo', 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli', 'status': status,
        }], now=observed_at)


@unittest.skipUnless(shutil.which('node'), 'Node.js is required for browser regressions')
class BrowserRegressionTests(unittest.TestCase):
    def run_dashboard_script(self, script, static_root=ROOT):
        chrome = next((path for path in (
            shutil.which('google-chrome'), shutil.which('chromium'),
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        ) if path and pathlib.Path(path).exists()), None)
        if not chrome:
            self.skipTest('Chrome/Chromium is required for browser regressions')
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            project = root / 'project'
            run_id = exact_run_id('cao-demo', 'inc-1')
            write_record(project, {
                'schema': 1, 'runId': run_id, 'repository': str(project.resolve()),
                'issue': 'owner/name#42', 'change': 'add-safe-agent-workspaces',
                'terminalId': 'abc12345', 'sessionName': 'cao-demo', 'incarnation': 'inc-1',
                'role': 'implementer', 'provider': 'kimi_cli', 'model': 'unknown',
                'worktree': str(project / '.cao/worktrees/abc12345'),
                'firstSeenAt': '2026-12-05T12:00:00Z', 'lastSeenAt': '2026-12-05T12:05:00Z',
            })
            make_browser_review(project, 'current', failed=True)
            _, stale_artifact = make_browser_review(project, 'historical')
            stale_artifact.write_text('# historical\n\nChanged after review.\n')
            make_history_observations(project)
            make_statistics_observations(project)
            from tools import council_bootstrap
            bootstrap = council_bootstrap.new_state('Browser App', 'Hidden product description')
            bootstrap['stage'] = 'awaiting-approval'
            bootstrap['status'] = 'waiting-approval'
            bootstrap['sessions']['synthesis'] = 'cao-browser-synthesis'
            council_bootstrap.write_state(project, bootstrap)
            UpstreamHandler.state = {
                'id': 'abc12345', 'status': 'completed', 'provider': 'kimi_cli',
                'session_name': 'cao-demo', 'session_incarnation_id': 'inc-1',
                'status_generation': 7, 'output_generation': 3,
            }
            UpstreamHandler.mode = 'normal'
            UpstreamHandler.posts = 0
            UpstreamHandler.fail_sessions = False
            UpstreamHandler.fail_terminal = False
            UpstreamHandler.fail_output = False
            upstream = ThreadingHTTPServer(('127.0.0.1', 0), UpstreamHandler)
            dashboard = DashboardServer(
                host='127.0.0.1', port=0,
                upstream_url=f'http://127.0.0.1:{upstream.server_port}',
                dashboard_token='cao-admin', static_dir=static_root / 'tools/dashboard',
                project_root=project, action_token='action-token',
            )
            original_handle_error = dashboard.httpd.handle_error
            def handle_error(request, client_address):
                if isinstance(sys.exc_info()[1], BrokenPipeError):
                    return
                original_handle_error(request, client_address)
            dashboard.httpd.handle_error = handle_error
            threading.Thread(target=upstream.serve_forever, daemon=True).start()
            threading.Thread(target=dashboard.serve_forever, daemon=True).start()
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                debug_port = listener.getsockname()[1]
            profile = root / 'chrome-profile'
            process = subprocess.Popen([
                chrome, '--headless=new', f'--remote-debugging-port={debug_port}',
                f'--user-data-dir={profile}', '--no-first-run', '--disable-extensions', 'about:blank',
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                env = os.environ.copy()
                env.update({
                    'DASHBOARD_URL': f'http://127.0.0.1:{dashboard.server_port}',
                    'UPSTREAM_URL': f'http://127.0.0.1:{upstream.server_port}',
                    'CHROME_DEBUG_PORT': str(debug_port),
                })
                result = subprocess.run(
                    ['node', str(ROOT / 'tests' / script)],
                    cwd=ROOT, env=env, capture_output=True, text=True, timeout=240,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                dashboard.shutdown()
                upstream.shutdown()
                dashboard.httpd.server_close()
                upstream.server_close()
            return result

    def test_dialogue_and_agents_regressions_in_real_chrome(self):
        result = self.run_dashboard_script('browser_regressions.mjs')
        for marker in (
            'PASS reconciliation', 'PASS total CAO outage', 'PASS partial CAO outage',
            'PASS architecture review view', 'PASS review polling isolation',
            'PASS planning workspace', 'PASS planning polling isolation',
            'PASS history workspace', 'PASS history polling isolation',
            'PASS statistics workspace', 'PASS statistics polling isolation',
        ):
            self.assertIn(marker, result.stdout)

    def test_operator_orientation_in_real_chrome(self):
        result = self.run_dashboard_script('browser_orientation.mjs')
        for marker in (
            'PASS shared operator orientation in real Chrome',
            'PASS bootstrap current-work explanation in real Chrome',
            'PASS current and recent lifecycle attempts preserve evidence and focus',
            'PASS stale bootstrap orientation and recovery',
        ):
            self.assertIn(marker, result.stdout)

    def test_initial_bootstrap_failure_orientation_in_real_chrome(self):
        result = self.run_dashboard_script('browser_initial_bootstrap_failure.mjs')
        self.assertIn('PASS initial bootstrap failure orientation', result.stdout)

    def test_adopted_dashboard_loads_complete_module_graph_in_real_chrome(self):
        with tempfile.TemporaryDirectory() as temporary:
            adopted = pathlib.Path(temporary) / 'adopted'
            adopted.mkdir()
            subprocess.run(['git', '-C', str(adopted), 'init', '-q'], check=True)
            result = subprocess.run(
                [sys.executable, str(ROOT / 'tools/adopt.py'), str(adopted), '--apply'],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            imported = subprocess.run(
                [sys.executable, '-c', 'import tools.council_dashboard'],
                cwd=adopted, capture_output=True, text=True,
            )
            self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
            browser = self.run_dashboard_script('browser_orientation.mjs', static_root=adopted)
            self.assertIn('PASS stale bootstrap orientation and recovery', browser.stdout)

    def test_workflow_polling_survives_pending_cao_request(self):
        self.run_dashboard_script('browser_polling_regression.mjs')

    def test_document_manager_in_real_chrome(self):
        chrome = next((path for path in (
            shutil.which('google-chrome'), shutil.which('chromium'),
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        ) if path and pathlib.Path(path).exists()), None)
        if not chrome:
            self.skipTest('Chrome/Chromium is required for browser regressions')
        from examples.document_manager.app import create_server
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            upload = root / 'résumé <private>.txt'
            upload.write_bytes(b'browser exact bytes\x00')
            empty = root / 'empty.txt'
            empty.write_bytes(b'')
            server = create_server('127.0.0.1', 0, root / 'data')
            threading.Thread(target=server.serve_forever, daemon=True).start()
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                debug_port = listener.getsockname()[1]
            process = subprocess.Popen([
                chrome, '--headless=new', f'--remote-debugging-port={debug_port}',
                f'--user-data-dir={root / "chrome-profile"}', '--no-first-run', '--disable-extensions', 'about:blank',
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                env = os.environ.copy()
                env.update({
                    'DOCUMENT_MANAGER_URL': f'http://127.0.0.1:{server.server_port}',
                    'CHROME_DEBUG_PORT': str(debug_port), 'UPLOAD_FILE': str(upload),
                    'EMPTY_FILE': str(empty), 'DOWNLOAD_DIR': str(root / 'downloads'),
                })
                result = subprocess.run(
                    ['node', str(ROOT / 'tests/document_manager_browser.mjs')],
                    cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('PASS document manager browser', result.stdout)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                server.shutdown()
                server.server_close()
