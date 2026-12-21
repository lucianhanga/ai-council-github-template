import http.client
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
import unittest
import unittest.mock
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html.parser import HTMLParser

from tools.council_dashboard import DashboardServer, normalize_terminal, normalize_terminals
from tools.council_github import write_runtime_json
from tools.council_runs import exact_run_id, write_record
from tools.council_review import assign_reviewer, record_reviewer, start_review
from tools.council_planning import create_item, load_plan
from tools.council_history import capture_snapshot
from tools.council_statistics import capture_observation
from tests.test_delivery import base_config


class UpstreamHandler(BaseHTTPRequestHandler):
    token = 'secret'
    terminal_state = {}
    post_paths = []
    get_paths = []
    fail_state = False
    fail_sessions = False

    def do_POST(self):
        if self.headers.get('Authorization') != f'Bearer {self.token}':
            self.send_response(401)
            self.end_headers()
            return
        type(self).post_paths.append(self.path)
        boundary = 0 if len(type(self).post_paths) == 1 else 4
        body = json.dumps({'success': True, 'dispatch_boundary': boundary}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        type(self).get_paths.append(self.path)
        if self.headers.get('Authorization') != f'Bearer {self.token}':
            self.send_response(401)
            self.end_headers()
            return
        if self.path == '/sessions' and type(self).fail_sessions:
            self.send_error(503)
            return
        if self.path == '/health':
            body = b'{"status":"ok"}'
        elif self.path == '/sessions':
            body = b'[{"id":"session-1","name":"demo"}]'
        elif self.path == '/sessions/demo/terminals':
            body = b'[{"id":"abc12345","provider":"kimi_cli"}]'
        elif self.path == '/terminals/abc12345':
            if type(self).fail_state:
                self.send_response(503)
                self.end_headers()
                return
            body = json.dumps(type(self).terminal_state).encode()
        elif self.path == '/terminals/abc12345/output?mode=last':
            body = b'{"output":"done","mode":"last"}'
        elif self.path == '/terminals/abc12345/output?mode=full':
            body = b'{"output":"buffer","mode":"full"}'
        elif self.path == '/terminals/abc12345/output/range-bytes?offset=0&length=5':
            body = b'{"terminal_id":"abc12345","offset":0,"bytesRead":5,"dataBase64":"aGVsbG8="}'
        elif self.path == '/terminals/abc12345/working-directory':
            body = b'{"working_directory":"/workspace"}'
        elif self.path == '/agents/providers':
            body = b'[{"name":"kimi_cli","installed":true}]'
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = ThreadingHTTPServer(('127.0.0.1', 0), UpstreamHandler)
        cls.upstream_thread = threading.Thread(target=cls.upstream.serve_forever, daemon=True)
        cls.upstream_thread.start()
        cls.workflow_tmp = tempfile.TemporaryDirectory()
        cls.workflow_root = pathlib.Path(cls.workflow_tmp.name)
        workflow_path = cls.workflow_root / '.ai/council/workflow.json'
        workflow_path.parent.mkdir(parents=True)
        workflow_path.write_text(json.dumps({
            'schema': 1,
            'project': {'name': 'demo', 'issue': None, 'change': 'demo'},
            'stages': [], 'handoffs': [], 'gates': [], 'checks': [],
        }))
        cls.dashboard = DashboardServer(
            host='127.0.0.1',
            port=0,
            upstream_url=f'http://127.0.0.1:{cls.upstream.server_port}',
            dashboard_token='secret',
            static_dir=pathlib.Path(__file__).resolve().parents[1] / 'tools' / 'dashboard',
            project_root=cls.workflow_root,
            action_token='action-secret',
        )
        cls.dashboard_thread = threading.Thread(target=cls.dashboard.serve_forever, daemon=True)
        cls.dashboard_thread.start()
        cls.base = f'http://127.0.0.1:{cls.dashboard.server_port}'

    def setUp(self):
        UpstreamHandler.terminal_state = {
            'id': 'abc12345',
            'status': 'completed',
            'provider': 'kimi_cli',
            'session_name': 'cao-demo',
            'session_incarnation_id': 'inc-1',
            'status_generation': 7,
            'output_generation': 3,
        }
        UpstreamHandler.post_paths = []
        UpstreamHandler.fail_state = False
        UpstreamHandler.fail_sessions = False
        reviews = self.workflow_root / '.ai/council/runtime/reviews'
        if reviews.exists():
            shutil.rmtree(reviews)
        plan = self.workflow_root / '.ai/council/runtime/planning.json'
        if plan.exists():
            plan.unlink()
        bootstrap = self.workflow_root / '.ai/council/runtime/bootstrap.json'
        if bootstrap.exists():
            bootstrap.unlink()
        history = self.workflow_root / '.ai/council/runtime/history'
        if history.exists():
            shutil.rmtree(history)
        observations = self.workflow_root / '.ai/council/runtime/run-observations'
        if observations.exists():
            shutil.rmtree(observations)

    @classmethod
    def tearDownClass(cls):
        cls.dashboard.shutdown()
        cls.upstream.shutdown()
        cls.dashboard_thread.join()
        cls.upstream_thread.join()
        cls.workflow_tmp.cleanup()

    def request(self, path, headers=None):
        request = urllib.request.Request(self.base + path, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            try:
                return error.code, error.read()
            finally:
                error.close()

    def test_normalize_terminal_preserves_activity_fields(self):
        terminal = normalize_terminal({
            'id': 'abc12345',
            'provider': 'kimi_cli',
            'model': 'kimi-code/k3.1-pro',
            'status': 'processing',
            'session_name': 'cao-demo',
            'last_active': 'now',
        })
        self.assertEqual(terminal['provider'], 'kimi_cli')
        self.assertEqual(terminal['model'], 'kimi-code/k3.1-pro')
        self.assertEqual(terminal['status'], 'processing')
        self.assertEqual(terminal['worktree'], '')

    def test_normalize_terminals_accepts_list_or_mapping(self):
        payload = [{'id': 'one'}, {'id': 'two'}]
        self.assertEqual(len(normalize_terminals(payload)), 2)
        self.assertEqual(len(normalize_terminals({'terminals': payload})), 2)

    def test_session_terminals_route_proxies(self):
        status, body = self.request('/api/sessions/demo/terminals')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)[0]['id'], 'abc12345')

    def test_workflow_endpoint_returns_bounded_manifest(self):
        status, body = self.request('/api/workflow')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['project']['name'], 'demo')

    def test_workflow_endpoint_rejects_malformed_manifest(self):
        path = self.workflow_root / '.ai/council/workflow.json'
        original = path.read_bytes()
        path.write_text('{invalid')
        try:
            self.assertEqual(self.request('/api/workflow')[0], 422)
        finally:
            path.write_bytes(original)

    def test_workflow_endpoint_returns_404_when_missing(self):
        path = self.workflow_root / '.ai/council/workflow.json'
        saved = path.with_suffix('.saved')
        path.rename(saved)
        try:
            self.assertEqual(self.request('/api/workflow')[0], 404)
        finally:
            saved.rename(path)

    def test_workflow_endpoint_rejects_nested_schema_errors(self):
        path = self.workflow_root / '.ai/council/workflow.json'
        original = path.read_bytes()
        path.write_text(json.dumps({
            'schema': 1,
            'project': {'name': 'demo', 'issue': None, 'change': 'demo'},
            'stages': [], 'handoffs': [{}], 'gates': [], 'checks': [],
        }))
        try:
            status, body = self.request('/api/workflow')
            self.assertEqual(status, 422)
            self.assertIn('missing field', json.loads(body)['details'][0])
        finally:
            path.write_bytes(original)

    def test_workflow_endpoint_rejects_oversize_manifest(self):
        path = self.workflow_root / '.ai/council/workflow.json'
        original = path.read_bytes()
        path.write_bytes(b' ' * (1024 * 1024 + 1))
        try:
            self.assertEqual(self.request('/api/workflow')[0], 413)
        finally:
            path.write_bytes(original)

    def test_health_and_terminal_routes_proxy_with_upstream_auth(self):
        self.assertEqual(self.request('/api/health')[0], 200)
        self.assertEqual(self.request('/api/terminals/abc12345')[0], 200)
        self.assertEqual(self.request('/api/terminals/abc12345/output?mode=last')[0], 200)
        self.assertEqual(self.request('/api/agents/providers')[0], 200)

    def test_unknown_routes_and_delete_are_rejected(self):
        self.assertEqual(self.request('/api/unknown')[0], 404)
        request = urllib.request.Request(self.base + '/api/terminals/abc12345', method='DELETE')
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 405)
        caught.exception.close()

    def post_followup(self, extra_headers=None):
        headers = {
            'Origin': self.base,
            'X-Council-Token': 'action-secret',
            'X-Council-Intent': 'ask',
            'X-Council-Session-Incarnation': 'inc-1',
            'X-Council-Status-Generation': '7',
        }
        if extra_headers:
            headers.update(extra_headers)
        request = urllib.request.Request(
            self.base + '/api/terminals/abc12345/messages',
            data=b'Why this design?', headers=headers, method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            try:
                return error.code, error.read()
            finally:
                error.close()

    def test_followup_processing_is_not_forwarded(self):
        UpstreamHandler.terminal_state['status'] = 'processing'
        status, body = self.post_followup()
        self.assertEqual(status, 409)
        self.assertIn('processing', body.decode())
        self.assertEqual(UpstreamHandler.post_paths, [])

    def test_followup_requires_exact_run_identity(self):
        for headers in (
            {'X-Council-Session-Incarnation': ''},
            {'X-Council-Session-Incarnation': 'stale-incarnation'},
            {'X-Council-Status-Generation': 'not-a-number'},
            {'X-Council-Status-Generation': '6'},
        ):
            with self.subTest(headers=headers):
                UpstreamHandler.post_paths = []
                status, body = self.post_followup(headers)
                self.assertEqual(status, 409)
                self.assertIn('stale', body.decode().lower())
                self.assertEqual(UpstreamHandler.post_paths, [])

    def test_answer_requires_verified_waiting_state_and_provider(self):
        cases = (
            ('kimi_cli', 'waiting_user_answer', 'answer', 409),
            ('claude_code', 'waiting_user_answer', 'answer', 200),
            ('codex', 'waiting_user_answer', 'answer', 200),
            ('claude_code', 'idle', 'answer', 409),
            ('claude_code', 'waiting_user_answer', 'ask', 409),
        )
        for provider, terminal_status, intent, expected in cases:
            with self.subTest(provider=provider, status=terminal_status, intent=intent):
                UpstreamHandler.terminal_state.update(provider=provider, status=terminal_status)
                UpstreamHandler.post_paths = []
                status, _ = self.post_followup({'X-Council-Intent': intent})
                self.assertEqual(status, expected)
                self.assertEqual(len(UpstreamHandler.post_paths), int(expected == 200))

    def test_followup_rejects_unknown_state_and_invalid_intent(self):
        UpstreamHandler.terminal_state['status'] = 'unknown'
        status, _ = self.post_followup()
        self.assertEqual(status, 409)
        self.assertEqual(UpstreamHandler.post_paths, [])
        UpstreamHandler.terminal_state['status'] = 'completed'
        status, _ = self.post_followup({'X-Council-Intent': 'execute'})
        self.assertEqual(status, 400)
        self.assertEqual(UpstreamHandler.post_paths, [])

    def test_waiting_kimi_guidance_does_not_recommend_unsupported_answer(self):
        UpstreamHandler.terminal_state.update(provider='kimi_cli', status='waiting_user_answer')
        status, body = self.post_followup({'X-Council-Intent': 'ask'})
        self.assertEqual(status, 409)
        self.assertNotIn('Use answer intent', body.decode())
        self.assertIn('unsupported', body.decode().lower())
        self.assertEqual(UpstreamHandler.post_paths, [])

    def test_followup_precheck_outage_is_not_forwarded(self):
        UpstreamHandler.fail_state = True
        status, _ = self.post_followup()
        self.assertEqual(status, 502)
        self.assertEqual(UpstreamHandler.post_paths, [])

    def test_followup_forwards_once_and_preserves_acceptance_evidence(self):
        status, body = self.post_followup()
        self.assertEqual(status, 200)
        self.assertEqual(len(UpstreamHandler.post_paths), 1)
        payload = json.loads(body)
        self.assertTrue(payload['success'])
        self.assertEqual(payload['dispatch_boundary'], 0)

    def test_browser_action_token_is_not_cao_admin_token(self):
        status, body = self.request('/api/dashboard/config')
        self.assertEqual(status, 200)
        config = json.loads(body)
        action_token = config['actionToken']
        self.assertNotEqual(action_token, 'secret')
        self.assertNotIn('secret', json.dumps(config).replace(action_token, ''))

    def test_cao_admin_token_cannot_authorize_dashboard_actions(self):
        status, _ = self.post_followup({'X-Council-Token': 'secret'})
        self.assertEqual(status, 403)
        self.assertEqual(UpstreamHandler.post_paths, [])

    def test_non_ascii_action_token_is_rejected(self):
        try:
            status, _ = self.post_followup({'X-Council-Token': 'é'})
        except (http.client.RemoteDisconnected, ConnectionResetError):
            self.fail('Non-ASCII action token dropped the connection instead of returning 403')
        self.assertEqual(status, 403)
        self.assertEqual(UpstreamHandler.post_paths, [])

    def test_followup_rejects_missing_and_foreign_origin(self):
        status, _ = self.post_followup({'Origin': 'https://example.com'})
        self.assertEqual(status, 403)
        headers = {
            'X-Council-Token': 'action-secret',
            'X-Council-Intent': 'ask',
            'X-Council-Session-Incarnation': 'inc-1',
            'X-Council-Status-Generation': '7',
        }
        request = urllib.request.Request(
            self.base + '/api/terminals/abc12345/messages',
            data=b'hello', headers=headers, method='POST',
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()
        self.assertEqual(UpstreamHandler.post_paths, [])

    def test_main_requires_independent_action_token(self):
        env = os.environ.copy()
        env['CAO_AUTH_LOCAL_TOKEN'] = 'secret'
        env.pop('COUNCIL_ACTION_TOKEN', None)
        result = subprocess.run(
            [sys.executable, '-m', 'tools.council_dashboard'],
            cwd=pathlib.Path(__file__).resolve().parents[1], env=env,
            capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('COUNCIL_ACTION_TOKEN is required', result.stderr)

    def test_lifecycle_job_routes_start_background_work_and_list_jobs(self):
        from tools import council_jobs
        path = council_jobs.jobs_path(self.workflow_root)
        if path.exists():
            path.unlink()
        calls = []
        def submit(root, action, payload, key):
            calls.append((root, action, payload, key))
            return council_jobs.submit_job(root, f'bootstrap-{action}', payload, key)
        with unittest.mock.patch('tools.council_dashboard.submit_bootstrap', side_effect=submit):
            status, created = self.plan_request('POST', '/api/lifecycle/jobs', {
                'action': 'run', 'idempotencyKey': 'run-0001',
                'payload': {'name': 'Post-it Wall', 'description': 'Local notes'},
            })
            self.assertEqual(status, 202)
            self.assertEqual(created['status'], 'accepted')
            status, model = self.plan_request('GET', '/api/lifecycle/jobs')
        self.assertEqual(status, 200)
        self.assertEqual(len(model['jobs']), 1)
        self.assertEqual(calls[0][1], 'run')
        self.assertEqual(calls[0][2], {'name': 'Post-it Wall', 'description': 'Local notes'})
        self.assertEqual(calls[0][3], 'run-0001')
        self.assertNotIn('token', json.dumps(model).lower())

    def test_lifecycle_job_read_route_keeps_valid_jobs_visible_with_record_errors(self):
        from tools import council_jobs
        path = council_jobs.jobs_path(self.workflow_root)
        if path.exists():
            path.unlink()
        record = council_jobs.submit_job(self.workflow_root, 'bootstrap-run', {'name': 'Valid'}, 'valid-read-0001')
        payload = json.loads(path.read_text())
        malformed = dict(payload[0])
        malformed['jobId'] = 'f' * 32
        malformed['idempotencyKey'] = 'invalid-read-0002'
        malformed['events'] = [{'at': record['createdAt'], 'status': 'accepted', 'stage': 'initiated', 'kind': 'submission', 'prompt': 'forbidden'}]
        payload.append(malformed)
        path.write_text(json.dumps(payload))
        status, model = self.plan_request('GET', '/api/lifecycle/jobs')
        self.assertEqual(status, 200)
        self.assertEqual([job['jobId'] for job in model['jobs']], [record['jobId']])
        self.assertEqual(model['errors'], [{'index': 1, 'error': 'Invalid lifecycle job record'}])

    def test_lifecycle_job_routes_reject_invalid_input_and_credentials(self):
        status, _ = self.plan_request('POST', '/api/lifecycle/jobs', {
            'action': 'run', 'idempotencyKey': 'run-0001', 'payload': {'name': 'App'},
        }, {'X-Council-Token': 'wrong'})
        self.assertEqual(status, 403)
        for payload in (
            {'action': 'unknown', 'idempotencyKey': 'run-0001', 'payload': {}},
            {'action': 'run', 'idempotencyKey': 'short', 'payload': {'name': 'App', 'description': 'notes'}},
            {'action': 'run', 'idempotencyKey': 'run-0001', 'payload': {'name': 'App'}},
            {'action': 'run', 'idempotencyKey': 'run-0001', 'payload': {'name': 'App', 'description': 'notes', 'token': 'secret'}},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.plan_request('POST', '/api/lifecycle/jobs', payload)[0], 400)
        status, _ = self.plan_request('POST', '/api/lifecycle/jobs', {
            'action': 'run', 'idempotencyKey': 'run-0001',
            'payload': {'name': 'x' * 5000, 'description': 'notes'},
        })
        self.assertEqual(status, 413)

    def test_lifecycle_automation_routes_expose_next_and_launch_roles(self):
        from tools import council_jobs
        path = council_jobs.jobs_path(self.workflow_root)
        if path.exists():
            path.unlink()
        selected = {'issue': 'owner/repo#42', 'key': 'DOC-001', 'change': 'add-feature', 'revision': 'abc', 'title': 'Feature'}
        calls = []
        def submit(root, command, payload, key):
            calls.append((command, payload, key))
            record = council_jobs.submit_job(root, command, payload, key)
            council_jobs.transition_job(root, record['jobId'], 'running', 'launching', lease=record.worker_lease)
            return council_jobs.transition_job(root, record['jobId'], 'completed', 'launched', lease=record.worker_lease)
        with unittest.mock.patch('tools.council_dashboard.select_next', return_value=selected), \
                unittest.mock.patch('tools.council_dashboard.submit_automation', side_effect=submit):
            status, next_item = self.plan_request('GET', '/api/lifecycle/next')
            self.assertEqual(status, 200)
            self.assertEqual(next_item['issue'], 'owner/repo#42')
            status, implemented = self.plan_request('POST', '/api/lifecycle/automation', {
                'action': 'implement', 'issue': 'owner/repo#42', 'change': 'add-feature', 'idempotencyKey': 'implement-0001',
            })
            self.assertEqual(status, 202)
            status, reviewed = self.plan_request('POST', '/api/lifecycle/automation', {
                'action': 'review', 'issue': 'owner/repo#42', 'change': 'add-feature', 'idempotencyKey': 'review-0001',
            })
            self.assertEqual(status, 202)
        self.assertEqual([call[0] for call in calls], ['implement', 'review'])
        self.assertEqual(calls[0][1]['change'], 'add-feature')
        self.assertEqual(calls[1][1]['change'], 'add-feature')

    def test_lifecycle_next_requires_exact_implementer_run_for_review(self):
        selected = {'issue': 'owner/repo#42', 'key': 'DOC-001', 'change': 'add-feature', 'revision': 'abc', 'title': 'Feature'}
        with unittest.mock.patch('tools.council_dashboard.select_next', return_value=selected):
            status, unavailable = self.plan_request('GET', '/api/lifecycle/next')
            self.assertEqual(status, 200)
            self.assertFalse(unavailable['reviewEligible'])
            self.assertIsNone(unavailable['implementationRunId'])
            run_id = exact_run_id('council-implementer', 'incarnation-1')
            worktree = self.workflow_root / '.cao/worktrees/42-add-feature-implementer'
            worktree.mkdir(parents=True)
            write_record(self.workflow_root, {
                'schema': 1, 'runId': run_id, 'repository': str(self.workflow_root.resolve()),
                'issue': 'owner/repo#42', 'change': 'add-feature', 'terminalId': 'abc12345',
                'sessionName': 'council-implementer', 'incarnation': 'incarnation-1', 'role': 'implementer',
                'provider': 'kimi_cli', 'model': 'kimi-code/k3.1-pro', 'worktree': str(worktree),
                'firstSeenAt': '2026-12-09T12:00:00Z', 'lastSeenAt': '2026-12-09T12:05:00Z',
            })
            status, eligible = self.plan_request('GET', '/api/lifecycle/next')
        self.assertEqual(status, 200)
        self.assertTrue(eligible['reviewEligible'])
        self.assertEqual(eligible['implementationRunId'], run_id)

    def test_lifecycle_automation_routes_reject_bad_authority_and_input(self):
        status, _ = self.plan_request('POST', '/api/lifecycle/automation', {
            'action': 'implement', 'issue': 'owner/repo#42', 'idempotencyKey': 'implement-0001',
        }, {'X-Council-Token': 'wrong'})
        self.assertEqual(status, 403)
        status, _ = self.plan_request('POST', '/api/lifecycle/automation', {
            'action': 'delete', 'issue': 'owner/repo#42', 'idempotencyKey': 'delete-0001',
        })
        self.assertEqual(status, 400)
        status, _ = self.plan_request('POST', '/api/lifecycle/automation', {
            'action': 'implement', 'issue': 'owner/repo#42', 'idempotencyKey': 'implement-0001', 'token': 'secret',
        })
        self.assertEqual(status, 400)
        from tools.council_automation import AutomationError
        with unittest.mock.patch('tools.council_dashboard.select_next', side_effect=AutomationError('Exactly one active change is required')):
            status, _ = self.plan_request('GET', '/api/lifecycle/next')
            self.assertEqual(status, 409)

    def test_host_job_proxy_uses_host_worker_without_exposing_credentials(self):
        from tools.council_host_jobs import HostJobServer, metadata_path, write_private
        worker = HostJobServer(self.workflow_root)
        self.addCleanup(worker.close)
        write_private(metadata_path(self.workflow_root), json.dumps({'pid': 12345, 'port': worker.server_port}, separators=(',', ':')))
        published = threading.Event()
        def publish(*args, **kwargs):
            published.set()
            return {'status': 'complete'}
        with unittest.mock.patch.dict(os.environ, {
            'HOST_JOB_HOST': '127.0.0.1', 'HOST_JOB_PORT': str(worker.server_port), 'HOST_JOB_TOKEN': worker.token,
            'AI_COUNCIL_HOST_CONFIG_HOME': str(self.workflow_root.parent / 'host-config'),
        }), \
                unittest.mock.patch('tools.council_host_jobs.publish_plan', side_effect=publish):
            status, result = self.plan_request('POST', '/api/lifecycle/host', {
                'action': 'publish', 'revision': 'a' * 64, 'idempotencyKey': 'publish-0001',
            })
            self.assertTrue(published.wait(2), 'publication did not execute')
            from tools import council_jobs
            for _ in range(100):
                if council_jobs.get_job(self.workflow_root, result['jobId'])['status'] == 'completed':
                    break
                threading.Event().wait(0.01)
            self.assertEqual(council_jobs.get_job(self.workflow_root, result['jobId'])['status'], 'completed')
        self.assertEqual(status, 202)
        self.assertEqual(result['status'], 'accepted')
        self.assertNotIn(worker.token, json.dumps(result))
        self.assertNotIn('host-jobs-token', json.dumps(result))
        status, _ = self.plan_request('POST', '/api/lifecycle/host', {
            'action': 'publish', 'revision': 'a' * 64,
        }, {'X-Council-Token': 'wrong'})
        self.assertEqual(status, 403)
        status, _ = self.plan_request('POST', '/api/lifecycle/host', {'action': 'unknown'})
        self.assertEqual(status, 400)

    def test_host_publication_uses_active_bootstrap_worktree(self):
        from tools import council_bootstrap
        from tools.council_host_jobs import HostJobServer, metadata_path, write_private
        task = self.workflow_root / '.cao/task'
        task.mkdir(parents=True, exist_ok=True)
        (task / '.ai/council').mkdir(parents=True, exist_ok=True)
        (task / '.ai/council/project.json').write_text(json.dumps({'delivery': {'repository': 'owner/repo'}}))
        state = council_bootstrap.new_state('Task App', 'Hidden')
        state['worktree'] = '.cao/task'
        council_bootstrap.write_state(self.workflow_root, state)
        worker = HostJobServer(self.workflow_root)
        self.addCleanup(worker.close)
        write_private(metadata_path(self.workflow_root), json.dumps({'pid': 12345, 'port': worker.server_port}, separators=(',', ':')))
        published = threading.Event()
        roots = []
        def publish(root, **kwargs):
            roots.append(root)
            published.set()
            return {'status': 'complete'}
        with unittest.mock.patch.dict(os.environ, {
            'HOST_JOB_HOST': '127.0.0.1', 'HOST_JOB_PORT': str(worker.server_port), 'HOST_JOB_TOKEN': worker.token,
            'AI_COUNCIL_HOST_CONFIG_HOME': str(self.workflow_root.parent / 'host-config'),
        }), \
                unittest.mock.patch('tools.council_host_jobs.publish_plan', side_effect=publish):
            status, result = self.plan_request('POST', '/api/lifecycle/host', {
                'action': 'publish', 'revision': 'a' * 64, 'idempotencyKey': 'publish-worktree-0001',
            })
            self.assertEqual(status, 202, result)
            status, jobs = self.plan_request('GET', '/api/lifecycle/jobs')
            self.assertEqual(status, 200)
            self.assertIn(result['jobId'], [job['jobId'] for job in jobs['jobs']])
            self.assertTrue(published.wait(2), 'publication did not execute')
        self.assertEqual(roots, [task.resolve()])

    def test_followup_requires_origin_and_action_token(self):
        path = '/api/terminals/abc12345/messages'
        self.assertEqual(self.request(path)[0], 405)
        headers = {'Origin': self.base, 'X-Council-Token': 'wrong'}
        request = urllib.request.Request(self.base + path, data=b'hello', headers=headers, method='POST')
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()

    def test_delivery_endpoint_reads_local_snapshot_without_network(self):
        config = base_config()
        config_path = self.workflow_root / '.ai/council/project.json'
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps({'delivery': config}))
        snapshot = {
            'schema': 1,
            'project': {'id': 'PVT_test', 'number': 21, 'title': 'Delivery', 'url': 'https://github.com/users/login/projects/21'},
            'repository': 'owner/name',
            'observedAt': datetime.now(timezone.utc).isoformat(),
            'complete': True,
            'items': [], 'iterations': [], 'coverage': {}, 'errors': [],
        }
        write_runtime_json(self.workflow_root, 'github/snapshot.json', snapshot)
        with unittest.mock.patch('tools.council_github.https_transport', side_effect=AssertionError('network used')) as transport:
            status, body = self.request('/api/delivery')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['counts']['total'], 0)
        self.assertLess(len(body), 1024 * 1024)
        self.assertEqual(transport.call_count, 0)
        self.assertEqual(self.request('/api/delivery', {'Host': 'example.com'})[0], 403)
        request = urllib.request.Request(
            self.base + '/api/delivery', data=b'', method='POST',
            headers={'Origin': self.base, 'X-Council-Token': 'action-secret'},
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

    def test_delivery_config_errors_are_distinct_and_side_effect_free(self):
        config_path = self.workflow_root / '.ai/council/project.json'
        original = config_path.read_bytes() if config_path.exists() else None
        def restore():
            if original is None:
                if config_path.exists():
                    config_path.unlink()
            else:
                config_path.write_bytes(original)
        self.addCleanup(restore)
        for content in ('{malformed', '[]', json.dumps({'delivery': []})):
            with self.subTest(content=content):
                config_path.write_text(content)
                before = config_path.read_bytes()
                with unittest.mock.patch('tools.council_github.https_transport', side_effect=AssertionError('network used')) as transport:
                    status, body = self.request('/api/delivery')
                self.assertEqual(status, 200)
                model = json.loads(body)
                self.assertEqual(model['freshness'], 'config-invalid')
                self.assertFalse(model['complete'])
                self.assertEqual(model['errors'], ['Delivery configuration is invalid'])
                self.assertLess(len(body), 1000)
                self.assertEqual(config_path.read_bytes(), before)
                self.assertEqual(transport.call_count, 0)
        config_path.write_text(json.dumps({'delivery': base_config()}))
        snapshot = self.workflow_root / '.ai/council/runtime/github/snapshot.json'
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text('{malformed')
        before = snapshot.read_bytes()
        status, body = self.request('/api/delivery')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['freshness'], 'error')
        self.assertEqual(snapshot.read_bytes(), before)
        self.addCleanup(lambda: snapshot.unlink(missing_ok=True))

    def write_run_record(self):
        return write_record(self.workflow_root, {
            'schema': 1,
            'runId': exact_run_id('cao-demo', 'inc-1'),
            'repository': str(self.workflow_root.resolve()),
            'issue': 'owner/name#42',
            'change': 'add-safe-agent-workspaces',
            'terminalId': 'abc12345',
            'sessionName': 'cao-demo',
            'incarnation': 'inc-1',
            'role': 'implementer',
            'provider': 'kimi_cli',
            'model': 'kimi-code/k3.1-pro',
            'worktree': str(self.workflow_root / '.cao/worktrees/abc12345'),
            'firstSeenAt': '2026-12-05T12:00:00Z',
            'lastSeenAt': '2026-12-05T12:05:00Z',
        })

    def test_runs_endpoint_reads_bounded_records_without_side_effects(self):
        record = self.write_run_record()
        path = self.workflow_root / '.ai/council/runtime/runs' / f"{record['runId']}.json"
        before = path.read_bytes()
        with unittest.mock.patch('tools.council_github.https_transport', side_effect=AssertionError('network used')) as transport:
            status, body = self.request('/api/runs')
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload['runs'][0]['issue'], 'owner/name#42')
        self.assertEqual(payload['errors'], [])
        self.assertEqual(transport.call_count, 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.request('/api/runs', {'Host': 'example.com'})[0], 403)

    def test_runs_endpoint_reports_malformed_oversized_and_symlink_records(self):
        directory = self.workflow_root / '.ai/council/runtime/runs'
        directory.mkdir(parents=True, exist_ok=True)
        for path in directory.iterdir():
            path.unlink()
        for content in (b'{invalid', b' ' * (64 * 1024 + 1)):
            with self.subTest(size=len(content)):
                (directory / 'bad.json').write_bytes(content)
                status, body = self.request('/api/runs')
                self.assertEqual(status, 200)
                payload = json.loads(body)
                self.assertEqual(payload['runs'], [])
                self.assertTrue(payload['errors'])
        (directory / 'bad.json').unlink()
        target = self.workflow_root / 'target.json'
        target.write_text('{}')
        (directory / 'linked.json').symlink_to(target)
        status, body = self.request('/api/runs')
        self.assertEqual(status, 200)
        self.assertIn('non-symlink', json.loads(body)['errors'][0])

    def plan_request(self, method, path, payload=None, headers=None):
        request_headers = {
            'Origin': self.base, 'X-Council-Token': 'action-secret',
            'Content-Type': 'application/json',
        }
        if headers:
            request_headers.update(headers)
        body = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(self.base + path, data=body, headers=request_headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read())
            finally:
                error.close()

    @staticmethod
    def plan_item(key='DOC-001', **changes):
        item = {
            'key': key, 'title': 'Document manager skeleton',
            'description': 'Upload and retrieve one document', 'kind': 'feature',
            'priority': 'high', 'parent': '', 'dependsOn': [],
        }
        item.update(changes)
        return item

    @staticmethod
    def plan_milestone(key='RELEASE-001', **changes):
        milestone = {
            'key': key, 'title': 'Walking skeleton',
            'description': 'First usable slice', 'dueOn': '2026-12-31', 'state': 'open',
        }
        milestone.update(changes)
        return milestone

    def test_plan_milestone_routes_support_guarded_crud_assignment_and_preview(self):
        empty = self.plan_request('GET', '/api/plan')[1]
        status, created = self.plan_request('POST', '/api/plan/milestones', {
            'baseRevision': empty['revision'], 'milestone': self.plan_milestone(),
        })
        self.assertEqual(status, 200, created)
        self.assertEqual(created['milestones'], [self.plan_milestone()])
        status, updated = self.plan_request('PATCH', '/api/plan/milestones/RELEASE-001', {
            'baseRevision': created['revision'], 'milestone': self.plan_milestone(title='MVP'),
        })
        self.assertEqual(status, 200, updated)
        status, assigned = self.plan_request('POST', '/api/plan/items', {
            'baseRevision': updated['revision'], 'item': self.plan_item(milestone='RELEASE-001'),
        })
        self.assertEqual(status, 200, assigned)
        self.assertEqual(assigned['items'][0]['milestone'], 'RELEASE-001')
        status, refused = self.plan_request('DELETE', '/api/plan/milestones/RELEASE-001', {
            'baseRevision': assigned['revision'],
        })
        self.assertEqual(status, 422)
        status, preview = self.plan_request('GET', '/api/plan/preview')
        self.assertEqual(status, 200)
        self.assertEqual([operation['action'] for operation in preview['operations'][:2]], ['create-milestone', 'create-issue'])
        self.assertEqual(preview['operations'][1]['milestone'], 'RELEASE-001')
        removed_item = self.plan_request('DELETE', '/api/plan/items/DOC-001', {
            'baseRevision': assigned['revision'],
        })[1]
        status, removed = self.plan_request('DELETE', '/api/plan/milestones/RELEASE-001', {
            'baseRevision': removed_item['revision'],
        })
        self.assertEqual(status, 200, removed)
        self.assertEqual(removed['milestones'], [])

    def test_plan_milestone_routes_enforce_authority_revision_and_exact_content(self):
        empty = self.plan_request('GET', '/api/plan')[1]
        created = self.plan_request('POST', '/api/plan/milestones', {
            'baseRevision': empty['revision'], 'milestone': self.plan_milestone(),
        })[1]
        path = self.workflow_root / '.ai/council/runtime/planning.json'
        before = path.read_bytes()
        payload = {'baseRevision': created['revision'], 'milestone': self.plan_milestone(title='Changed')}
        for headers in ({'Origin': 'https://example.com'}, {'X-Council-Token': 'wrong'}, {'Host': 'example.com'}):
            status, _ = self.plan_request('PATCH', '/api/plan/milestones/RELEASE-001', payload, headers)
            self.assertEqual(status, 403)
            self.assertEqual(path.read_bytes(), before)
        stale = dict(payload, baseRevision='0' * 64)
        self.assertEqual(self.plan_request('PATCH', '/api/plan/milestones/RELEASE-001', stale)[0], 409)
        invalid_cases = (
            {'baseRevision': created['revision']},
            dict(payload, extra='no'),
            {'baseRevision': created['revision'], 'milestone': self.plan_milestone(dueOn='not-a-date')},
            {'baseRevision': created['revision'], 'milestone': self.plan_milestone(state='closed')},
        )
        for invalid in invalid_cases:
            self.assertEqual(self.plan_request('PATCH', '/api/plan/milestones/RELEASE-001', invalid)[0], 422)
            self.assertEqual(path.read_bytes(), before)
        for method, route in (
            ('POST', '/api/plan/milestones/RELEASE-001'),
            ('PATCH', '/api/plan/milestones/not-a-key'),
            ('DELETE', '/api/plan/milestones/not-a-key'),
            ('GET', '/api/plan/milestones'),
        ):
            self.assertIn(self.plan_request(method, route, {})[0], (404, 405))
        self.assertEqual(path.read_bytes(), before)

    def test_plan_routes_support_guarded_crud_approval_and_no_write_preview(self):
        status, empty = self.plan_request('GET', '/api/plan')
        self.assertEqual(status, 200)
        self.assertEqual(empty['items'], [])
        status, created = self.plan_request('POST', '/api/plan/items', {
            'baseRevision': empty['revision'], 'item': self.plan_item(),
        })
        self.assertEqual(status, 200, created)
        self.assertEqual(created['items'][0]['key'], 'DOC-001')
        status, updated = self.plan_request('PATCH', '/api/plan/items/DOC-001', {
            'baseRevision': created['revision'], 'item': self.plan_item(title='Edited skeleton'),
        })
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated['items'][0]['title'], 'Edited skeleton')
        status, approved = self.plan_request('POST', '/api/plan/approve', {
            'baseRevision': updated['revision'], 'approver': 'human-owner',
        })
        self.assertEqual(status, 200, approved)
        self.assertEqual(approved['approvalStatus'], 'approved')
        UpstreamHandler.get_paths = []
        with unittest.mock.patch('tools.council_github.https_transport', side_effect=AssertionError('network used')) as transport:
            status, preview = self.plan_request('GET', '/api/plan/preview')
        self.assertEqual(status, 200)
        self.assertEqual(preview['revision'], updated['revision'])
        self.assertEqual(preview['operations'][0]['action'], 'create-issue')
        self.assertEqual(preview['publication'], 'not-attempted')
        self.assertEqual(UpstreamHandler.get_paths, [])
        self.assertEqual(transport.call_count, 0)
        status, deleted = self.plan_request('DELETE', '/api/plan/items/DOC-001', {
            'baseRevision': updated['revision'],
        })
        self.assertEqual(status, 200, deleted)
        self.assertEqual(deleted['items'], [])
        self.assertEqual(deleted['approvalStatus'], 'stale')

    def test_plan_mutations_require_origin_token_and_current_revision_without_write(self):
        empty = self.plan_request('GET', '/api/plan')[1]
        created = self.plan_request('POST', '/api/plan/items', {
            'baseRevision': empty['revision'], 'item': self.plan_item(),
        })[1]
        path = self.workflow_root / '.ai/council/runtime/planning.json'
        before = path.read_bytes()
        payload = {'baseRevision': created['revision'], 'item': self.plan_item(title='Unauthorized')}
        for headers in (
            {'Origin': 'https://example.com'},
            {'X-Council-Token': 'wrong'},
            {'X-Council-Token': ''},
        ):
            with self.subTest(headers=headers):
                status, _ = self.plan_request('PATCH', '/api/plan/items/DOC-001', payload, headers)
                self.assertEqual(status, 403)
                self.assertEqual(path.read_bytes(), before)
        status, _ = self.plan_request('PATCH', '/api/plan/items/DOC-001', {
            'baseRevision': '0' * 64, 'item': self.plan_item(title='Stale'),
        })
        self.assertEqual(status, 409)
        self.assertEqual(path.read_bytes(), before)
        status, _ = self.plan_request('PATCH', '/api/plan/items/DOC-001', payload, {'Host': 'example.com'})
        self.assertEqual(status, 403)
        self.assertEqual(path.read_bytes(), before)

    def test_plan_api_rejects_unknown_fields_routes_and_invalid_content(self):
        empty = self.plan_request('GET', '/api/plan')[1]
        cases = (
            ('POST', '/api/plan/items', {'baseRevision': empty['revision'], 'item': self.plan_item(), 'prompt': 'no'}),
            ('POST', '/api/plan/items', {'baseRevision': empty['revision'], 'item': self.plan_item(dependsOn=['MISSING-001'])}),
            ('POST', '/api/plan/items', {'baseRevision': empty['revision'], 'item': self.plan_item(parent=0)}),
            ('PATCH', '/api/plan/items/DOC-001', {'baseRevision': empty['revision'], 'item': []}),
            ('POST', '/api/plan/approve', {'baseRevision': empty['revision'], 'approver': 'kimi_cli'}),
        )
        for method, path, payload in cases:
            with self.subTest(path=path, payload=payload):
                status, body = self.plan_request(method, path, payload)
                self.assertIn(status, (400, 422))
                self.assertTrue(body.get('error') or body.get('details'))
        self.assertFalse((self.workflow_root / '.ai/council/runtime/planning.json').exists())
        oversized = self.plan_item(description='x' * (64 * 1024))
        status, body = self.plan_request('POST', '/api/plan/items', {
            'baseRevision': empty['revision'], 'item': oversized,
        })
        self.assertEqual(status, 413)
        self.assertFalse((self.workflow_root / '.ai/council/runtime/planning.json').exists())
        for method, path in (
            ('POST', '/api/plan/publish'), ('PATCH', '/api/plan/items/not-a-key'),
            ('GET', '/api/plan/items/DOC-001'), ('POST', '/api/plan/items/DOC-001/extra'),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.plan_request(method, path, {})[0], 404)

    def test_plan_reads_report_malformed_state_without_side_effects(self):
        create_item(self.workflow_root, self.plan_item(), load_plan(self.workflow_root)['revision'])
        path = self.workflow_root / '.ai/council/runtime/planning.json'
        original = path.read_bytes()
        path.write_text('{invalid')
        try:
            status, body = self.plan_request('GET', '/api/plan')
            self.assertEqual(status, 200)
            self.assertEqual(body['items'], [])
            self.assertTrue(body['errors'])
            self.assertEqual(self.plan_request('GET', '/api/plan/preview')[0], 422)
        finally:
            path.write_bytes(original)
        status, body = self.plan_request('GET', '/api/plan')
        self.assertEqual(status, 200)
        self.assertEqual(body['items'][0]['key'], 'DOC-001')
        self.assertEqual(path.read_bytes(), original)

    def test_plan_malformed_content_length_and_write_failure_are_bounded(self):
        empty = self.plan_request('GET', '/api/plan')[1]
        connection = http.client.HTTPConnection('127.0.0.1', self.dashboard.server_port, timeout=5)
        connection.putrequest('POST', '/api/plan/items')
        connection.putheader('Host', 'localhost')
        connection.putheader('Origin', self.base)
        connection.putheader('X-Council-Token', 'action-secret')
        connection.putheader('Content-Length', 'not-a-number')
        connection.endheaders()
        response = connection.getresponse()
        self.assertEqual(response.status, 400)
        response.read()
        connection.close()
        self.assertFalse((self.workflow_root / '.ai/council/runtime/planning.json').exists())
        created = create_item(self.workflow_root, self.plan_item(), empty['revision'])
        path = self.workflow_root / '.ai/council/runtime/planning.json'
        before = path.read_bytes()
        from tools import council_planning
        real_write = council_planning.atomic_write

        def fail_plan(target, body):
            if pathlib.Path(target).name == 'planning.json':
                raise OSError('injected write failure')
            real_write(target, body)

        with unittest.mock.patch('tools.council_planning.atomic_write', side_effect=fail_plan):
            status, body = self.plan_request('PATCH', '/api/plan/items/DOC-001', {
                'baseRevision': created['revision'], 'item': self.plan_item(title='Uncertain'),
            })
        self.assertEqual(status, 503)
        self.assertIn('re-read', json.dumps(body).lower())
        self.assertEqual(path.read_bytes(), before)

    def test_bootstrap_active_worktree_supplies_workflow_to_primary_dashboard(self):
        from tools import council_bootstrap, council_workflow
        task = self.workflow_root / '.cao/task'
        task.mkdir(parents=True)
        council_workflow.write_manifest(task, council_workflow.default_manifest(task))
        state = council_bootstrap.new_state('Task App', 'Hidden')
        state['worktree'] = '.cao/task'
        council_bootstrap.write_state(self.workflow_root, state)
        status, body = self.request('/api/workflow')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['project']['name'], 'task')
        self.assertEqual(json.loads(self.request('/api/bootstrap')[1])['name'], 'Task App')

    def test_bootstrap_status_is_read_only_bounded_and_hides_description(self):
        status, empty = self.request('/api/bootstrap')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(empty)['status'], 'not-started')
        from tools import council_bootstrap
        state = council_bootstrap.new_state('Dashboard App', 'Sensitive product description')
        state['stage'] = 'awaiting-approval'
        state['status'] = 'waiting-approval'
        council_bootstrap.write_state(self.workflow_root, state)
        before = council_bootstrap.bootstrap_path(self.workflow_root).read_bytes()
        status, body = self.request('/api/bootstrap')
        payload = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(payload['status'], 'waiting-approval')
        self.assertNotIn('description', payload)
        self.assertNotIn('Sensitive', json.dumps(payload))
        self.assertEqual(council_bootstrap.bootstrap_path(self.workflow_root).read_bytes(), before)
        self.assertEqual(self.plan_request('POST', '/api/bootstrap', {'action': 'run'})[0], 404)
        self.assertEqual(council_bootstrap.bootstrap_path(self.workflow_root).read_bytes(), before)

    def make_statistics(self):
        runs = self.workflow_root / '.ai/council/runtime/runs'
        if runs.exists():
            shutil.rmtree(runs)
        self.write_run_record()
        capture_observation(self.workflow_root, [{
            'id': 'abc12345', 'session_name': 'cao-demo', 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli', 'status': 'completed',
        }], now='2026-12-05T12:06:00Z')

    def test_statistics_route_uses_only_cao_and_preserves_runtime_bytes(self):
        self.make_statistics()
        directory = self.workflow_root / '.ai/council/runtime/run-observations'
        before = {path.name: path.read_bytes() for path in directory.iterdir()}
        UpstreamHandler.get_paths = []
        with unittest.mock.patch('tools.council_github.https_transport', side_effect=AssertionError('GitHub used')) as transport:
            status, body = self.request('/api/statistics')
        self.assertEqual(status, 200, body)
        model = json.loads(body)
        self.assertEqual(model['current'], 1, body)
        self.assertEqual(model['providers'], {'kimi_cli': 1})
        self.assertEqual(model['health'], {'completed': 1})
        self.assertEqual(model['parallelism']['series'][0]['processing'], 0)
        self.assertEqual(model['delivery']['throughput'], None)
        self.assertEqual(model['prCi']['status'], 'unavailable')
        self.assertEqual(model['usage']['status'], 'unavailable')
        self.assertEqual(transport.call_count, 0)
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, before)
        self.assertIn('/sessions', UpstreamHandler.get_paths)
        self.assertIn('/sessions/demo/terminals', UpstreamHandler.get_paths)
        self.assertLess(len(body), 1024 * 1024)
        self.assertEqual(self.request('/api/statistics', {'Host': 'example.com'})[0], 403)

    def test_statistics_outage_and_bad_observation_are_bounded_not_zero(self):
        self.make_statistics()
        directory = self.workflow_root / '.ai/council/runtime/run-observations'
        (directory / 'bad.json').write_text('{invalid')
        status, body = self.request('/api/statistics')
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)['parallelism']['errors'])
        self.assertTrue(any('bad.json' in error for error in json.loads(body)['errors']))
        UpstreamHandler.fail_sessions = True
        try:
            status, body = self.request('/api/statistics')
            model = json.loads(body)
            self.assertEqual(status, 200)
            self.assertIsNone(model['current'], body)
            self.assertIsNone(model['health'])
            self.assertEqual(model['past'], 1)
            self.assertTrue(model['errors'])
        finally:
            UpstreamHandler.fail_sessions = False

    def make_history(self):
        for observed_at, status in (('2026-01-01T09:00:00Z', 'todo'), ('2026-01-02T09:00:00Z', 'done')):
            capture_snapshot(self.workflow_root, {
                'schema': 1, 'project': {'id': 'PVT_test'}, 'repository': 'owner/name',
                'observedAt': observed_at, 'complete': True,
                'items': [{'itemId': 'item-a', 'status': status, 'iterationId': 'iter-1', 'estimate': 2}],
                'iterations': [{'id': 'iter-1', 'title': 'Sprint 1', 'startDate': '2026-01-01', 'duration': 14}],
                'coverage': {}, 'errors': [],
            })

    def test_history_route_is_bounded_side_effect_free_and_query_scoped(self):
        self.make_history()
        directory = self.workflow_root / '.ai/council/runtime/history'
        before = {path.name: path.read_bytes() for path in directory.iterdir()}
        UpstreamHandler.get_paths = []
        with unittest.mock.patch('tools.council_github.https_transport', side_effect=AssertionError('network used')) as transport:
            status, body = self.request('/api/history')
        self.assertEqual(status, 200, body)
        model = json.loads(body)
        self.assertEqual(model['metrics']['throughput'], 1)
        self.assertEqual(model['series'][-1]['done'], 1)
        self.assertEqual(model['iteration'], 'all')
        self.assertEqual(UpstreamHandler.get_paths, [])
        self.assertEqual(transport.call_count, 0)
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, before)
        status, selected = self.request('/api/history?iteration=iter-1')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(selected)['iteration'], 'iter-1')
        for query in ('?iteration=iter-1&iteration=all', '?unknown=value', '?iteration='):
            with self.subTest(query=query):
                self.assertEqual(self.request('/api/history' + query)[0], 400)
        self.assertEqual(self.request('/api/history', {'Host': 'example.com'})[0], 403)
        self.assertIn('series', json.loads(self.request('/api/history')[1]))

    def test_history_route_preserves_valid_records_and_reports_invalid(self):
        self.make_history()
        directory = self.workflow_root / '.ai/council/runtime/history'
        (directory / 'bad.json').write_text('{invalid')
        status, body = self.request('/api/history')
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(len(payload['series']), 2)
        self.assertTrue(payload['errors'])
        self.assertNotIn('item-a', json.dumps(payload.get('observations')))
        self.assertLess(len(body), 1024 * 1024)

    def make_review(self, name='blueprint'):
        relative = f'docs/architecture/{name}.md'
        artifact = self.workflow_root / relative
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(f'# {name}\n\nExact architecture content.\n')
        review = start_review(self.workflow_root, relative)
        for index, provider in enumerate(('claude_code', 'codex')):
            worktree = self.workflow_root / '.worktrees' / f'{name}-{provider}'
            worktree.mkdir(parents=True)
            (worktree / '.git').write_text('gitdir: fixture\n')
            run_id = exact_run_id(f'cao-{name}-{provider}', f'inc-{name}-{provider}')
            write_record(self.workflow_root, {
                'schema': 1, 'runId': run_id, 'repository': str(self.workflow_root.resolve()),
                'issue': 'owner/name#42', 'change': 'add-independent-architecture-review',
                'terminalId': f'abc1234{index}', 'sessionName': f'cao-{name}-{provider}',
                'incarnation': f'inc-{name}-{provider}', 'role': 'reviewer', 'provider': provider,
                'model': f'{provider}-model', 'worktree': str(worktree),
                'firstSeenAt': '2026-12-05T12:00:00Z', 'lastSeenAt': '2026-12-05T12:05:00Z',
            })
            assign_reviewer(self.workflow_root, review['reviewId'], provider, run_id)
            findings = self.workflow_root / f'.ai/council/runtime/review-input/{name}-{provider}.json'
            findings.parent.mkdir(parents=True, exist_ok=True)
            findings.write_text(json.dumps({'status': 'complete', 'findings': [{
                'id': f'{name}-finding', 'severity': 'high',
                'evidence': '<img src=x onerror=alert(1)> exact evidence',
                'location': f'{relative}:3',
            }]}))
            review = record_reviewer(
                self.workflow_root, review['reviewId'], provider,
                str(findings.relative_to(self.workflow_root)),
            )
        return review, artifact

    def test_reviews_endpoint_reads_current_and_historical_records_without_side_effects(self):
        old, artifact = self.make_review('old')
        artifact.write_text('# old\n\nChanged architecture.\n')
        current, _ = self.make_review('current')
        directory = self.workflow_root / '.ai/council/runtime/reviews'
        before = {path.name: path.read_bytes() for path in directory.iterdir()}
        UpstreamHandler.get_paths = []
        with unittest.mock.patch('tools.council_github.https_transport', side_effect=AssertionError('network used')) as transport:
            status, body = self.request('/api/reviews')
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(len(payload['reviews']), 2)
        self.assertEqual(payload['errors'], [])
        stale = next(item for item in payload['reviews'] if item['reviewId'] == old['reviewId'])
        fresh = next(item for item in payload['reviews'] if item['reviewId'] == current['reviewId'])
        self.assertFalse(stale['current'])
        self.assertTrue(fresh['current'])
        self.assertEqual(stale['reviewers'][0]['status'], 'stale')
        self.assertEqual(stale['reviewers'][0]['findings'][0]['id'], 'old-finding')
        self.assertNotIn('Changed architecture', body.decode())
        self.assertEqual(UpstreamHandler.get_paths, [])
        self.assertEqual(transport.call_count, 0)
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, before)
        self.assertEqual(self.request('/api/reviews', {'Host': 'example.com'})[0], 403)

    def test_reviews_endpoint_reports_bad_records_without_hiding_valid_reviews(self):
        review, _ = self.make_review('valid')
        directory = self.workflow_root / '.ai/council/runtime/reviews'
        for content in (b'{invalid', b' ' * (256 * 1024 + 1)):
            with self.subTest(size=len(content)):
                (directory / 'bad.json').write_bytes(content)
                status, body = self.request('/api/reviews')
                self.assertEqual(status, 200)
                payload = json.loads(body)
                self.assertEqual([item['reviewId'] for item in payload['reviews']], [review['reviewId']])
                self.assertTrue(payload['errors'])
        (directory / 'bad.json').unlink()
        (directory / 'linked.json').symlink_to(directory / f"{review['reviewId']}.json")
        status, body = self.request('/api/reviews')
        self.assertEqual(status, 200)
        self.assertIn('non-symlink', json.loads(body)['errors'][0])
        self.assertEqual(len(json.loads(body)['reviews']), 1)

    def test_reviews_endpoint_enforces_count_aggregate_and_response_bounds(self):
        self.make_review('one')
        self.make_review('two')
        with unittest.mock.patch('tools.council_review.MAX_RECORDS', 1):
            payload = json.loads(self.request('/api/reviews')[1])
            self.assertEqual(len(payload['reviews']), 1)
            self.assertIn('record limit', payload['errors'][0])
        with unittest.mock.patch('tools.council_review.MAX_TOTAL_RECORD_BYTES', 1):
            payload = json.loads(self.request('/api/reviews')[1])
            self.assertEqual(payload['reviews'], [])
            self.assertIn('aggregate', payload['errors'][0])
        self.assertLess(len(self.request('/api/reviews')[1]), 1024 * 1024)

    def test_reviews_aggregate_bound_charges_malformed_record_reads(self):
        directory = self.workflow_root / '.ai/council/runtime/reviews'
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'bad-one.json').write_bytes(b'{invalid')
        (directory / 'bad-two.json').write_bytes(b'{invalid')
        with unittest.mock.patch('tools.council_review.MAX_TOTAL_RECORD_BYTES', 10):
            payload = json.loads(self.request('/api/reviews')[1])
        self.assertEqual(payload['reviews'], [])
        self.assertTrue(any('aggregate' in error for error in payload['errors']))

    def test_review_artifact_endpoint_returns_only_exact_bounded_content(self):
        review, artifact = self.make_review('inspect')
        directory = self.workflow_root / '.ai/council/runtime/reviews'
        before = {path.name: path.read_bytes() for path in directory.iterdir()}
        UpstreamHandler.get_paths = []
        status, body = self.request(f"/api/review-artifact?review={review['reviewId']}")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload['artifact'], 'docs/architecture/inspect.md')
        self.assertEqual(payload['artifactHash'], review['artifactHash'])
        self.assertEqual(payload['content'], '# inspect\n\nExact architecture content.\n')
        self.assertEqual(UpstreamHandler.get_paths, [])
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, before)
        self.assertEqual(self.request(f"/api/review-artifact?review={review['reviewId']}", {'Host': 'example.com'})[0], 403)

    def test_review_artifact_endpoint_fails_closed_without_content(self):
        review, artifact = self.make_review('guarded')
        for path in (
            '/api/review-artifact',
            '/api/review-artifact?review=',
            '/api/review-artifact?review=bad',
            f"/api/review-artifact?review={review['reviewId']}&review={review['reviewId']}",
            f"/api/review-artifact?review={review['reviewId']}&extra=1",
            f"/api/review-artifact?extra={review['reviewId']}",
        ):
            with self.subTest(path=path):
                status, body = self.request(path)
                self.assertEqual(status, 400)
                self.assertNotIn('content', json.loads(body))
        status, body = self.request(f"/api/review-artifact?review={'0' * 64}")
        self.assertEqual(status, 404)
        self.assertNotIn('content', json.loads(body))
        for label, status_expected, mutation in (
            ('stale', 409, lambda: artifact.write_text('# changed\n')),
            ('missing', 404, lambda: artifact.unlink()),
            ('utf8', 422, lambda: artifact.write_bytes(b'\xff')),
            ('oversize', 413, lambda: artifact.write_bytes(b'a' * (1024 * 1024 + 1))),
        ):
            with self.subTest(case=label):
                artifact.write_text('# guarded\n\nExact architecture content.\n')
                mutation()
                status, body = self.request(f"/api/review-artifact?review={review['reviewId']}")
                self.assertEqual(status, status_expected)
                self.assertNotIn('content', json.loads(body))
        artifact.write_text('# guarded\n\nExact architecture content.\n')
        artifact.unlink()
        artifact.symlink_to(pathlib.Path(__file__).resolve().parents[1] / 'README.md')
        status, body = self.request(f"/api/review-artifact?review={review['reviewId']}")
        self.assertEqual(status, 404)
        self.assertNotIn('content', json.loads(body))

    def test_review_artifact_uses_the_active_bootstrap_root(self):
        from tools import council_bootstrap
        task = self.workflow_root / '.cao/task'
        artifact = task / 'docs/architecture/task.md'
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text('# task revision\n')
        task_review = start_review(task, 'docs/architecture/task.md')
        primary_artifact = self.workflow_root / 'docs/architecture/primary.md'
        primary_artifact.parent.mkdir(parents=True, exist_ok=True)
        primary_artifact.write_text('# primary revision\n')
        primary_review = start_review(self.workflow_root, 'docs/architecture/primary.md')
        state = council_bootstrap.new_state('Task App', 'Hidden')
        state['worktree'] = '.cao/task'
        council_bootstrap.write_state(self.workflow_root, state)
        reviews = json.loads(self.request('/api/reviews')[1])['reviews']
        self.assertIn(task_review['reviewId'], [item['reviewId'] for item in reviews])
        self.assertNotIn(primary_review['reviewId'], [item['reviewId'] for item in reviews])
        status, body = self.request(f"/api/review-artifact?review={task_review['reviewId']}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['content'], '# task revision\n')
        status, body = self.request(f"/api/review-artifact?review={primary_review['reviewId']}")
        self.assertEqual(status, 404)
        self.assertNotIn('content', json.loads(body))

    def test_review_artifact_accepts_exact_boundaries_and_json_unicode(self):
        maximum = 1024 * 1024
        cases = {
            'ascii': b'a' * maximum,
            'escaped': (b'"\\\n' * (maximum // 3)) + b'a' * (maximum % 3),
            'unicode': 'é'.encode() * (maximum // 2),
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                relative = f'docs/architecture/{name}.md'
                artifact = self.workflow_root / relative
                artifact.parent.mkdir(parents=True, exist_ok=True)
                artifact.write_bytes(content)
                review = start_review(self.workflow_root, relative)
                status, body = self.request(f"/api/review-artifact?review={review['reviewId']}")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)['content'], content.decode())
        relative = 'docs/architecture/over-limit.md'
        review, artifact = self.make_review('over-limit')
        artifact.write_bytes(b'a' * (maximum + 1))
        status, body = self.request(f"/api/review-artifact?review={review['reviewId']}")
        self.assertEqual(status, 413)
        self.assertNotIn('content', json.loads(body))

    def test_review_artifact_refuses_a_check_to_open_symlink_swap(self):
        review, artifact = self.make_review('descriptor')
        original_open = os.open
        def swap_before_open(path, flags, **kwargs):
            artifact.unlink()
            artifact.symlink_to(pathlib.Path(__file__).resolve().parents[1] / 'README.md')
            return original_open(path, flags, **kwargs)
        try:
            with unittest.mock.patch('tools.council_dashboard.os.open', side_effect=swap_before_open):
                status, body = self.request(f"/api/review-artifact?review={review['reviewId']}")
        finally:
            artifact.unlink()
            artifact.write_text('# descriptor\n\nExact architecture content.\n')
        self.assertEqual(status, 404)
        self.assertNotIn('content', json.loads(body))

    def test_review_artifact_parent_directory_swap_fails_closed(self):
        review, artifact = self.make_review('parent-race')
        outside = self.workflow_root / 'outside'
        outside.mkdir()
        (outside / artifact.name).write_bytes(b'outside replacement')
        original_open = os.open
        def swap_parent_before_open(path, flags, mode=0o777, dir_fd=None):
            if pathlib.Path(path).name in (artifact.parent.name, artifact.name) and not artifact.parent.name.endswith('-original'):
                original_parent = artifact.parent
                moved = original_parent.with_name(original_parent.name + '-original')
                original_parent.rename(moved)
                original_parent.symlink_to(outside, target_is_directory=True)
            return original_open(path, flags, mode=mode, dir_fd=dir_fd)
        moved = artifact.parent.with_name(artifact.parent.name + '-original')
        try:
            with unittest.mock.patch('tools.council_dashboard.os.open', side_effect=swap_parent_before_open):
                status, body = self.request(f"/api/review-artifact?review={review['reviewId']}")
        finally:
            artifact.parent.unlink()
            moved.rename(artifact.parent)
        self.assertEqual(status, 404)
        self.assertNotIn('content', json.loads(body))

    def test_reviews_endpoint_is_independent_of_invalid_workflow(self):
        self.make_review('isolated')
        workflow = self.workflow_root / '.ai/council/workflow.json'
        original = workflow.read_bytes()
        workflow.write_text('{invalid')
        try:
            status, body = self.request('/api/reviews')
            self.assertEqual(status, 200)
            self.assertEqual(len(json.loads(body)['reviews']), 1)
        finally:
            workflow.write_bytes(original)

    def test_output_query_allowlist_accepts_only_last_and_full(self):
        for mode, expected in (('last', 'done'), ('full', 'buffer')):
            with self.subTest(mode=mode):
                status, body = self.request(f'/api/terminals/abc12345/output?mode={mode}')
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)['output'], expected)

    def test_output_query_allowlist_rejects_unknown_duplicate_and_arbitrary_params(self):
        paths = (
            '/api/terminals/abc12345/output',
            '/api/terminals/abc12345/output?mode=',
            '/api/terminals/abc12345/output?mode=other',
            '/api/terminals/abc12345/output?mode=last&mode=full',
            '/api/terminals/abc12345/output?mode=last&token=secret',
            '/api/terminals/abc12345/output?mode=/messages',
            '/api/terminals/abc12345?mode=last',
        )
        for path in paths:
            with self.subTest(path=path):
                UpstreamHandler.get_paths = []
                status, _ = self.request(path)
                self.assertEqual(status, 400)
                self.assertEqual(UpstreamHandler.get_paths, [])

    def test_working_directory_proxy_is_exact_and_rejects_queries(self):
        UpstreamHandler.get_paths = []
        status, body = self.request('/api/terminals/abc12345/working-directory')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {'working_directory': '/workspace'})
        self.assertEqual(UpstreamHandler.get_paths, ['/terminals/abc12345/working-directory'])
        UpstreamHandler.get_paths = []
        self.assertEqual(self.request('/api/terminals/abc12345/working-directory?token=secret')[0], 400)
        self.assertEqual(UpstreamHandler.get_paths, [])

    def test_output_range_proxy_is_exact_bounded_and_rejects_invalid_queries(self):
        UpstreamHandler.get_paths = []
        status, body = self.request('/api/terminals/abc12345/output/range?offset=0&length=5')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['dataBase64'], 'aGVsbG8=')
        self.assertEqual(json.loads(body)['bytesRead'], 5)
        self.assertEqual(UpstreamHandler.get_paths, ['/terminals/abc12345/output/range-bytes?offset=0&length=5'])
        for path in (
            '/api/terminals/abc12345/output/range?offset=-1&length=5',
            '/api/terminals/abc12345/output/range?offset=0&length=0',
            '/api/terminals/abc12345/output/range?offset=0&length=16385',
            '/api/terminals/abc12345/output/range?offset=0&length=5&offset=1',
            '/api/terminals/abc12345/output/range?offset=0&length=5&token=secret',
            '/api/terminals/not-a-terminal/output/range?offset=0&length=5',
        ):
            with self.subTest(path=path):
                UpstreamHandler.get_paths = []
                self.assertEqual(self.request(path)[0], 404 if 'not-a-terminal' in path else 400)
                self.assertEqual(UpstreamHandler.get_paths, [])

    def test_duplicate_dashboard_start_does_not_recover_live_jobs(self):
        from tools import council_jobs
        record = council_jobs.submit_job(self.workflow_root, 'bootstrap-run', {'name': 'Live'}, 'live-dashboard-0001')
        with self.assertRaises(OSError):
            DashboardServer(
                host='127.0.0.1', port=0, upstream_url=self.base,
                dashboard_token='secret', static_dir=pathlib.Path(__file__).resolve().parents[1] / 'tools' / 'dashboard',
                project_root=self.workflow_root, action_token='action-secret',
            )
        self.assertEqual(council_jobs.get_job(self.workflow_root, record['jobId'])['status'], 'accepted')
        council_jobs.transition_job(self.workflow_root, record['jobId'], 'running', 'cleanup', lease=record.worker_lease)
        council_jobs.transition_job(self.workflow_root, record['jobId'], 'completed', 'cleanup', lease=record.worker_lease)

    def test_host_header_is_required(self):
        status, _ = self.request('/api/health', {'Host': 'example.com'})
        self.assertEqual(status, 403)

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for JavaScript syntax validation')
    def test_javascript_is_syntactically_valid(self):
        for name in ('app.js', 'delivery.js', 'agents.js', 'review.js', 'planning.js', 'history.js', 'statistics.js', 'lifecycle.js', 'activity.js', 'orientation.js'):
            with self.subTest(script=name):
                script = pathlib.Path(__file__).resolve().parents[1] / 'tools' / 'dashboard' / name
                result = subprocess.run(['node', '--check', str(script)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for terminal output validation')
    def test_activity_terminal_output_is_cleaned_plain_text(self):
        script = r"""
import assert from 'node:assert/strict';
import { sanitizeTerminalText } from './tools/dashboard/activity.js';
const raw = '\x1b[?2004hnode$ \x1b[38;5;111mTrust this project?\x1b[0m\x1b]11;?\x07';
const cleaned = sanitizeTerminalText(raw);
assert.doesNotMatch(cleaned, /\x1b|\[\?2004|\[38;5/);
assert.match(cleaned, /Trust this project\?/);
assert.equal(sanitizeTerminalText('progress 10%\rprogress 100%'), 'progress 100%');
assert.equal(sanitizeTerminalText('abc\b\bxy'), 'axy');
assert.equal(sanitizeTerminalText('Unicode 🚀 stays'), 'Unicode 🚀 stays');
assert.equal(sanitizeTerminalText('abc\r\nXY'), 'abc\nXY');
assert.equal(sanitizeTerminalText('before\x1b[38;5;'), 'before');
assert.equal(sanitizeTerminalText('before\x1b[38;5;' + '111mAfter'), 'beforeAfter');
assert.equal(sanitizeTerminalText('\u009b31mred\u009c'), 'red');
assert.equal(sanitizeTerminalText('\u009d0;title\u0007text'), 'text');
assert.equal(sanitizeTerminalText('\u0090private\u009cvisible'), 'visible');
assert.equal(sanitizeTerminalText('before\x1bPtmux;partial'), 'before');
assert.equal(sanitizeTerminalText('before\x1bPprivate\x07still-private\x1b\\after'), 'beforeafter');
assert.equal(sanitizeTerminalText('x'.repeat(10000) + '\b'.repeat(10000) + 'ok'), 'ok');
"""
        result = subprocess.run(
            ['node', '--input-type=module', '--eval', script],
            cwd=pathlib.Path(__file__).resolve().parents[1], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for bootstrap presentation validation')
    def test_bootstrap_presentation_maps_known_and_unknown_diagnostics(self):
        script = r"""
import assert from 'node:assert/strict';
import { deriveBootstrapPresentation } from './tools/dashboard/lifecycle.js';
const known = deriveBootstrapPresentation({
  name: 'Post-It Wall', stage: 'discovery', status: 'uncertain', error: 'Provider polling timed out',
}, []);
assert.equal(known.stageLabel, 'Discovery');
assert.equal(known.statusLabel, 'Outcome uncertain');
assert.match(known.cause, /did not observe a final provider result/i);
assert.equal(known.diagnostic, 'Provider polling timed out');
assert.match(known.nextAction, /Resume bootstrap/);
assert.match(known.nextAction, /Reconcile missing session/);
assert.deepEqual(known.stages.map((stage) => stage.state), ['failed', 'pending', 'pending', 'pending', 'pending']);
assert.equal(known.alert, true);
const unknown = deriveBootstrapPresentation({
  name: 'Post-It Wall', stage: 'architecture', status: 'failed', error: 'Unexpected disk condition X',
}, []);
assert.match(unknown.cause, /does not identify a safe specific cause/i);
assert.equal(unknown.diagnostic, 'Unexpected disk condition X');
assert.match(unknown.nextAction, /Review the exact diagnostic/);
assert.doesNotMatch(unknown.nextAction, /Reconcile missing session/);
assert.doesNotMatch(unknown.cause, /provider result/i);
assert.deepEqual(unknown.stages.map((stage) => stage.state), ['completed', 'failed', 'pending', 'pending', 'pending']);
const approval = deriveBootstrapPresentation({
  name: 'Post-It Wall', stage: 'awaiting-approval', status: 'waiting-approval', error: null,
}, []);
assert.equal(approval.statusLabel, 'Waiting for human approval');
assert.match(approval.nextAction, /Approve architecture and generate plan/);
assert.deepEqual(approval.stages.map((stage) => stage.state), ['completed', 'completed', 'completed', 'current', 'pending']);
const fromJob = deriveBootstrapPresentation({
  name: 'Post-It Wall', stage: 'discovery', status: 'failed', error: null,
}, [{jobId: 'older', type: 'bootstrap-run', status: 'failed', stage: 'discovery', error: 'older error', updatedAt: '2026-12-20T10:00:00Z'},
    {jobId: 'latest', type: 'bootstrap-run', status: 'failed', stage: 'discovery', error: 'latest exact error', updatedAt: '2026-12-20T11:00:00Z'}]);
assert.equal(fromJob.diagnostic, 'latest exact error');
"""
        result = subprocess.run(
            ['node', '--input-type=module', '--eval', script],
            cwd=pathlib.Path(__file__).resolve().parents[1], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for orientation rendering validation')
    def test_orientation_renderer_updates_only_meaningful_changes(self):
        script = r"""
import assert from 'node:assert/strict';
import { renderOrientation } from './tools/dashboard/orientation.js';
function element(tag) {
  return {
    tagName: tag, children: [], attributes: {}, dataset: {}, textContent: '', mutations: 0,
    append(...nodes) { this.children.push(...nodes); this.mutations += nodes.length; },
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name]; },
    querySelector(selector) {
      const key = selector.match(/"(.+?)"/)[1];
      return this.children.find((node) => node.dataset.orientation === key) || null;
    },
  };
}
const container = element('section');
container.ownerDocument = {createElement: (tag) => element(tag)};
renderOrientation(container, {
  purpose: 'Post-it Wall', state: 'Discovery failed', attention: 'Vision is missing',
  nextAction: 'Reconcile the missing discovery session', alert: true,
});
assert.equal(container.children.length, 4);
assert.equal(container.getAttribute('role'), 'alert');
assert.match(container.children.map((node) => node.textContent).join('\n'), /Post-it Wall/);
assert.match(container.children.map((node) => node.textContent).join('\n'), /Discovery failed/);
assert.match(container.children.map((node) => node.textContent).join('\n'), /Vision is missing/);
assert.match(container.children.map((node) => node.textContent).join('\n'), /Reconcile/);
const mutations = container.mutations;
renderOrientation(container, {
  purpose: 'Post-it Wall', state: 'Discovery failed', attention: 'Vision is missing',
  nextAction: 'Reconcile the missing discovery session', alert: true,
});
assert.equal(container.mutations, mutations);
renderOrientation(container, {purpose: 'Post-it Wall', state: 'Discovery running', attention: '', nextAction: 'Wait'});
assert.equal(container.getAttribute('role'), 'status');
"""
        result = subprocess.run(
            ['node', '--input-type=module', '--eval', script],
            cwd=pathlib.Path(__file__).resolve().parents[1], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_index_uses_native_collapsible_nodes(self):
        status, body = self.request('/')
        self.assertEqual(status, 200)
        html = body.decode()
        self.assertIn('<details', html)
        self.assertIn('<summary', html)

    def test_orientation_script_is_served(self):
        status, body = self.request('/orientation.js')
        self.assertEqual(status, 200)
        self.assertIn(b'export function renderOrientation', body)

    def test_delivery_script_is_served(self):
        status, body = self.request('/delivery.js')
        self.assertEqual(status, 200)
        self.assertIn(b'export function renderDelivery', body)

    def test_agents_script_is_served(self):
        status, body = self.request('/agents.js')
        self.assertEqual(status, 200)
        self.assertIn(b'export function renderAgents', body)

    def test_statistics_script_is_served(self):
        status, body = self.request('/statistics.js')
        self.assertEqual(status, 200)
        self.assertIn(b'export function renderStatistics', body)

    def test_history_script_is_served(self):
        status, body = self.request('/history.js')
        self.assertEqual(status, 200)
        self.assertIn(b'export function renderHistory', body)

    def test_planning_script_is_served(self):
        status, body = self.request('/planning.js')
        self.assertEqual(status, 200)
        self.assertIn(b'export function renderPlan', body)

    def test_review_script_is_served(self):
        status, body = self.request('/review.js')
        self.assertEqual(status, 200)
        self.assertIn(b'export function renderReviews', body)

    def test_index_exposes_accessible_delivery_views(self):
        class ViewParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.navigation = {}
                self.current = []
                self.views = {}

            def handle_starttag(self, tag, attrs):
                attributes = dict(attrs)
                if tag == 'a' and attributes.get('data-view'):
                    self.navigation[attributes['data-view']] = attributes.get('href')
                    if attributes.get('aria-current') == 'page':
                        self.current.append(attributes['data-view'])
                if tag == 'section' and attributes.get('id', '').endswith('-view'):
                    self.views[attributes['id']] = 'hidden' in attributes

        status, body = self.request('/')
        self.assertEqual(status, 200)
        parser = ViewParser()
        parser.feed(body.decode())
        self.assertEqual(parser.navigation, {
            'workflow': '#workflow',
            'plan': '#plan',
            'progress': '#progress',
            'history': '#history',
            'backlog': '#backlog',
            'agents': '#agents',
            'activity': '#activity',
            'review': '#review',
            'statistics': '#statistics',
        })
        self.assertEqual(parser.current, ['workflow'])
        self.assertEqual(parser.views, {
            'workflow-view': False,
            'plan-view': True,
            'progress-view': True,
            'history-view': True,
            'backlog-view': True,
            'agents-view': True,
            'activity-view': True,
            'review-view': True,
            'statistics-view': True,
        })


class DashboardEntrypointTests(unittest.TestCase):
    def test_direct_and_module_entrypoints_reach_the_same_credential_guard(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        environment = os.environ.copy()
        environment.pop('CAO_AUTH_LOCAL_TOKEN', None)
        environment.pop('COUNCIL_ACTION_TOKEN', None)
        for arguments in (
            [sys.executable, str(root / 'tools/council_dashboard.py')],
            [sys.executable, '-m', 'tools.council_dashboard'],
        ):
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    arguments, cwd=root, env=environment, capture_output=True, text=True, timeout=5,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('CAO_AUTH_LOCAL_TOKEN is required', result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                self.assertNotIn('ModuleNotFoundError', result.stderr)


if __name__ == '__main__':
    unittest.main()
