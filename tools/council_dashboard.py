#!/usr/bin/env python3
import fcntl
import hashlib
import hmac
import http.client
import json
import mimetypes
import os
import pathlib
import re
import stat
import sys
import threading
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_delivery import derive_delivery, load_delivery_config
from tools.council_github import read_runtime_json
from tools.council_runs import load_records
from tools.council_review import load_reviews
from tools.council_host_jobs import HostJobError, read_host_token
from tools.council_history import load_history
from tools.council_statistics import derive_statistics, load_parallelism, read_current_terminals
from tools.council_planning import (
    KEY as PLAN_KEY, PlanningError, RevisionConflict, approve_plan, create_item,
    create_milestone, delete_item, delete_milestone, empty_plan, load_plan,
    preview_plan, update_item, update_milestone,
)
from tools.council_bootstrap import BootstrapError, load_state as load_bootstrap_state, public_state as public_bootstrap_state
from tools.council_automation import AutomationError, matching_runs, select_next
from tools.council_lifecycle import submit_automation, submit_bootstrap
from tools.council_jobs import JobError, load_jobs_for_read, recover_jobs
from tools.council_workflow import ManifestTooLargeError, load_manifest, safe_path, validate_manifest


TERMINAL_ID = re.compile(r'^[a-f0-9]{8}$')
MAX_UPSTREAM_BODY = 1024 * 1024
MAX_MESSAGE_BODY = 16 * 1024
MAX_PLAN_BODY = 64 * 1024
SAFE_QUESTION_STATUSES = {'idle', 'completed'}
NATIVE_ANSWER_PROVIDERS = {'claude_code', 'codex'}


class FollowupError(ValueError):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def normalize_terminal(raw):
    if not isinstance(raw, dict):
        return {}
    return {
        'id': raw.get('id', ''),
        'provider': raw.get('provider', ''),
        'model': raw.get('model', ''),
        'status': raw.get('status', 'unknown'),
        'sessionName': raw.get('session_name', ''),
        'worktree': raw.get('worktree', raw.get('working_directory', '')),
        'lastActive': raw.get('last_active', ''),
        'description': raw.get('description') or raw.get('name') or raw.get('id', ''),
    }


def normalize_terminals(payload):
    if isinstance(payload, dict):
        payload = payload.get('terminals', [])
    if not isinstance(payload, list):
        return []
    return [normalized for item in payload if (normalized := normalize_terminal(item))]


def read_artifact_bytes(root, path):
    root = pathlib.Path(root).resolve()
    path = pathlib.Path(path)
    directory = os.open(root, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    root_descriptor = directory
    try:
        parts = path.relative_to(root).parts
        for part in parts[:-1]:
            next_directory = os.open(
                part,
                os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_DIRECTORY', 0),
                dir_fd=directory,
            )
            if directory != root_descriptor:
                os.close(directory)
            directory = next_directory
        descriptor = os.open(
            parts[-1],
            os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0),
            dir_fd=directory,
        )
        with os.fdopen(descriptor, 'rb', closefd=True) as source:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise OSError('Review artifact is not a regular file')
            return source.read(MAX_UPSTREAM_BODY + 1)
    finally:
        os.close(directory)


class DashboardServer:
    def __init__(self, host, port, upstream_url, dashboard_token, static_dir, project_root=None, action_token=None):
        self.cao_token = dashboard_token
        self.action_token = action_token or ''
        self.static_dir = pathlib.Path(static_dir).resolve()
        self.project_root = pathlib.Path(project_root or pathlib.Path.cwd()).resolve()
        lock_path = safe_path(self.project_root, '.ai/council/runtime/dashboard.lock')
        lock_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        lock_path.parent.chmod(0o700)
        self._singleton_lock = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            fcntl.flock(self._singleton_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self._singleton_lock)
            raise OSError('Dashboard is already running for this repository')
        recover_jobs(self.project_root)
        parsed = urllib.parse.urlparse(upstream_url)
        if parsed.scheme != 'http' or not parsed.hostname or not parsed.port:
            raise ValueError('Dashboard upstream must be an http URL with an explicit port')
        self.upstream_host = parsed.hostname
        self.upstream_port = parsed.port
        self.host = host
        self.httpd = ThreadingHTTPServer((host, port), self._handler_class())
        self.server_port = self.httpd.server_port

    def _handler_class(self):
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                if not dashboard._valid_host(self):
                    return
                if self.path in ('/', '/index.html', '/style.css', '/app.js', '/delivery.js', '/orientation.js', '/agents.js', '/review.js', '/planning.js', '/history.js', '/statistics.js', '/lifecycle.js', '/activity.js'):
                    dashboard._serve_static(self)
                elif self.path == '/api/workflow':
                    dashboard._serve_workflow(self)
                elif self.path == '/api/bootstrap':
                    dashboard._serve_bootstrap(self)
                elif self.path == '/api/delivery':
                    dashboard._serve_delivery(self)
                elif self.path == '/api/runs':
                    dashboard._serve_runs(self)
                elif self.path == '/api/lifecycle/next':
                    dashboard._serve_lifecycle_next(self)
                elif self.path == '/api/lifecycle/jobs':
                    dashboard._serve_lifecycle_jobs(self)
                elif self.path == '/api/reviews':
                    dashboard._serve_reviews(self)
                elif self.path.split('?', 1)[0] == '/api/review-artifact':
                    dashboard._serve_review_artifact(self)
                elif self.path == '/api/plan':
                    dashboard._serve_plan(self)
                elif self.path == '/api/plan/preview':
                    dashboard._serve_plan_preview(self)
                elif self.path == '/api/history' or self.path.startswith('/api/history?'):
                    dashboard._serve_history(self)
                elif self.path == '/api/statistics':
                    dashboard._serve_statistics(self)
                elif self.path == '/api/dashboard/health':
                    dashboard._send_json(self, 200, {
                        'schema': 1, 'status': 'ok', 'hostJobPort': int(os.environ.get('HOST_JOB_PORT', '0')) or None,
                    })
                elif self.path == '/api/dashboard/config':
                    dashboard._send_json(self, 200, {
                        'actionToken': dashboard.action_token,
                        'approvalMode': 'external',
                    })
                elif self.path == '/api/health':
                    dashboard._proxy(self, 'GET', '/health')
                elif self.path.startswith('/api/sessions/') and self.path.endswith('/terminals'):
                    dashboard._proxy_session_terminals(self)
                elif self.path == '/api/sessions':
                    dashboard._proxy(self, 'GET', '/sessions')
                elif self.path == '/api/agents/providers':
                    dashboard._proxy(self, 'GET', '/agents/providers')
                elif self.path.split('?', 1)[0].startswith('/api/terminals/') and self.path.split('?', 1)[0].endswith('/messages'):
                    dashboard._send_json(self, 405, {'error': 'method not allowed'})
                elif self.path.startswith('/api/terminals/'):
                    dashboard._proxy_terminal(self)
                else:
                    dashboard._send_json(self, 404, {'error': 'not found'})

            def do_POST(self):
                if not dashboard._valid_host(self):
                    return
                if self.path == '/api/lifecycle/host':
                    dashboard._proxy_host_job(self)
                    return
                if self.path == '/api/lifecycle/automation':
                    dashboard._mutate_automation_job(self)
                    return
                if self.path == '/api/lifecycle/jobs':
                    dashboard._mutate_lifecycle_job(self)
                    return
                if self.path == '/api/plan/items':
                    dashboard._mutate_plan(self, 'create')
                    return
                if self.path == '/api/plan/milestones':
                    dashboard._mutate_plan(self, 'milestone-create')
                    return
                if self.path == '/api/plan/approve':
                    dashboard._mutate_plan(self, 'approve')
                    return
                if self.path.startswith('/api/plan/'):
                    dashboard._send_json(self, 404, {'error': 'not found'})
                    return
                if not self.path.startswith('/api/terminals/') or not self.path.endswith('/messages'):
                    dashboard._send_json(self, 404, {'error': 'not found'})
                    return
                terminal_id = self.path[len('/api/terminals/'):-len('/messages')]
                if not TERMINAL_ID.fullmatch(terminal_id):
                    dashboard._send_json(self, 404, {'error': 'not found'})
                    return
                if not dashboard._valid_action(self):
                    return
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if length < 1 or length > MAX_MESSAGE_BODY:
                        dashboard._send_json(self, 413, {'error': 'invalid message size'})
                        return
                    message = self.rfile.read(length).decode('utf-8')
                except (ValueError, UnicodeDecodeError):
                    dashboard._send_json(self, 400, {'error': 'invalid message'})
                    return
                try:
                    terminal = dashboard._read_terminal(terminal_id)
                    dashboard._validate_followup(terminal, self.headers)
                except FollowupError as error:
                    dashboard._send_json(self, error.status, {'error': error.code, 'details': [str(error)]})
                    return
                query = urllib.parse.urlencode({'message': message, 'sender_id': 'dashboard'})
                dashboard._proxy(self, 'POST', f'/terminals/{terminal_id}/input?{query}', body=b'')

            def do_DELETE(self):
                if not dashboard._valid_host(self):
                    return
                if self.path.startswith('/api/plan/items/'):
                    key = self.path.removeprefix('/api/plan/items/')
                    if PLAN_KEY.fullmatch(key):
                        dashboard._mutate_plan(self, 'delete', key)
                    else:
                        dashboard._send_json(self, 404, {'error': 'not found'})
                    return
                if self.path.startswith('/api/plan/milestones/'):
                    key = self.path.removeprefix('/api/plan/milestones/')
                    if PLAN_KEY.fullmatch(key):
                        dashboard._mutate_plan(self, 'milestone-delete', key)
                    else:
                        dashboard._send_json(self, 404, {'error': 'not found'})
                    return
                dashboard._send_json(self, 405, {'error': 'method not allowed'})

            def do_PUT(self):
                dashboard._send_json(self, 405, {'error': 'method not allowed'})

            def do_PATCH(self):
                if not dashboard._valid_host(self):
                    return
                if self.path.startswith('/api/plan/items/'):
                    key = self.path.removeprefix('/api/plan/items/')
                    if PLAN_KEY.fullmatch(key):
                        dashboard._mutate_plan(self, 'update', key)
                    else:
                        dashboard._send_json(self, 404, {'error': 'not found'})
                    return
                if self.path.startswith('/api/plan/milestones/'):
                    key = self.path.removeprefix('/api/plan/milestones/')
                    if PLAN_KEY.fullmatch(key):
                        dashboard._mutate_plan(self, 'milestone-update', key)
                    else:
                        dashboard._send_json(self, 404, {'error': 'not found'})
                    return
                dashboard._send_json(self, 405, {'error': 'method not allowed'})

        return Handler

    def _valid_host(self, handler):
        hostname = handler.headers.get('Host', '').split(':', 1)[0]
        if hostname not in ('127.0.0.1', 'localhost'):
            self._send_json(handler, 403, {'error': 'invalid host'})
            return False
        return True

    def _valid_action(self, handler):
        origin = handler.headers.get('Origin', '')
        hostname = urllib.parse.urlparse(origin).hostname
        if hostname not in ('127.0.0.1', 'localhost'):
            self._send_json(handler, 403, {'error': 'invalid origin'})
            return False
        provided = handler.headers.get('X-Council-Token', '')
        if not provided or not self.action_token or not hmac.compare_digest(provided.encode('utf-8'), self.action_token.encode('utf-8')):
            self._send_json(handler, 403, {'error': 'invalid action token'})
            return False
        return True

    def _serve_static(self, handler):
        relative = 'index.html' if handler.path == '/' else handler.path.lstrip('/')
        path = (self.static_dir / relative).resolve()
        if path.parent != self.static_dir or not path.is_file():
            self._send_json(handler, 404, {'error': 'not found'})
            return
        body = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        handler.send_response(200)
        handler.send_header('Content-Type', content_type)
        handler.send_header('Content-Length', str(len(body)))
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'")
        handler.end_headers()
        handler.wfile.write(body)

    def _serve_runs(self, handler):
        try:
            model = load_records(self.project_root)
            if len(json.dumps(model).encode()) > MAX_UPSTREAM_BODY:
                self._send_json(handler, 413, {'error': 'run response too large'})
                return
            self._send_json(handler, 200, model)
        except (OSError, ValueError) as error:
            self._send_json(handler, 200, {'schema': 1, 'runs': [], 'errors': [str(error)[:200]]})

    def _serve_statistics(self, handler):
        errors = []
        try:
            terminals = read_current_terminals(self.upstream_host, self.upstream_port, self.cao_token)
        except (OSError, ValueError) as error:
            terminals = None
            errors.append(str(error)[:500])
        try:
            current = derive_statistics(self.project_root, terminals, datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'))
            parallelism = load_parallelism(self.project_root)
            history = load_history(self.project_root)
            delivery = {
                'throughput': history['metrics']['throughput'],
                'velocity': history['metrics']['velocity'],
                'coverageComplete': history['coverage']['complete'],
            }
            errors.extend(current.get('errors', []))
            errors.extend(parallelism.get('errors', []))
            errors.extend(history['errors'])
        except (OSError, ValueError) as error:
            current = {'schema': 1, 'current': None, 'past': None, 'providers': None, 'roles': None, 'health': None, 'durations': None}
            parallelism = {'series': [], 'errors': []}
            delivery = {'throughput': None, 'velocity': None, 'coverageComplete': False}
            errors.append(str(error)[:500])
        model = {
            **current, 'parallelism': parallelism, 'delivery': delivery,
            'prCi': {'status': 'unavailable', 'reason': 'No verified PR/CI evidence source is configured'},
            'usage': {'status': 'unavailable', 'reason': 'No verified provider token, quota, or cost evidence source is configured'},
            'errors': errors[:8],
        }
        if len(json.dumps(model).encode()) > MAX_UPSTREAM_BODY:
            self._send_json(handler, 413, {'error': 'statistics response too large'})
            return
        self._send_json(handler, 200, model)

    def _serve_history(self, handler):
        parsed = urllib.parse.urlsplit(handler.path)
        parameters = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=False)
        if parsed.query and any(not segment or '=' not in segment for segment in parsed.query.split('&')):
            self._send_json(handler, 400, {'error': 'invalid history query'})
            return
        if len(parameters) > 1 or (parameters and parameters[0][0] != 'iteration') or (parameters and not parameters[0][1]):
            self._send_json(handler, 400, {'error': 'history accepts only one nonempty iteration parameter'})
            return
        try:
            model = load_history(self.project_root, parameters[0][1] if parameters else 'all')
            if len(json.dumps(model).encode()) > MAX_UPSTREAM_BODY:
                self._send_json(handler, 413, {'error': 'history response too large'})
                return
            self._send_json(handler, 200, model)
        except (OSError, ValueError) as error:
            self._send_json(handler, 200, {'schema': 1, 'series': [], 'events': [], 'errors': [str(error)[:500]]})

    def _serve_plan(self, handler):
        try:
            model = load_plan(self._active_bootstrap_root())
            model['errors'] = []
        except (OSError, ValueError) as error:
            model = empty_plan()
            model['errors'] = [str(error)[:500]]
        self._send_json(handler, 200, model)

    def _serve_plan_preview(self, handler):
        try:
            self._send_json(handler, 200, preview_plan(self._active_bootstrap_root()))
        except (OSError, ValueError) as error:
            self._send_json(handler, 422, {'error': 'invalid plan', 'details': [str(error)[:500]]})

    def _mutate_plan(self, handler, action, key=None):
        if not self._valid_action(handler):
            return
        root = self._active_bootstrap_root()
        try:
            try:
                length = int(handler.headers.get('Content-Length', '0'))
            except ValueError:
                self._send_json(handler, 400, {'error': 'invalid Content-Length'})
                return
            if length < 1 or length > MAX_PLAN_BODY:
                self._send_json(handler, 413, {'error': 'invalid plan size'})
                return
            payload = json.loads(handler.rfile.read(length))
            if not isinstance(payload, dict):
                raise PlanningError('Plan mutation must be a JSON object')
            expected = {
                'create': {'baseRevision', 'item'},
                'update': {'baseRevision', 'item'},
                'delete': {'baseRevision'},
                'milestone-create': {'baseRevision', 'milestone'},
                'milestone-update': {'baseRevision', 'milestone'},
                'milestone-delete': {'baseRevision'},
                'approve': {'baseRevision', 'approver'},
            }[action]
            if set(payload) != expected:
                raise PlanningError(f'Plan mutation requires exactly: {", ".join(sorted(expected))}')
            if action == 'create':
                model = create_item(root, payload['item'], payload['baseRevision'])
            elif action == 'update':
                model = update_item(root, key, payload['item'], payload['baseRevision'])
            elif action == 'delete':
                model = delete_item(root, key, payload['baseRevision'])
            elif action == 'milestone-create':
                model = create_milestone(root, payload['milestone'], payload['baseRevision'])
            elif action == 'milestone-update':
                model = update_milestone(root, key, payload['milestone'], payload['baseRevision'])
            elif action == 'milestone-delete':
                model = delete_milestone(root, key, payload['baseRevision'])
            else:
                model = approve_plan(root, payload['baseRevision'], payload['approver'])
            self._send_json(handler, 200, model)
        except RevisionConflict as error:
            self._send_json(handler, 409, {'error': 'revision-conflict', 'details': [str(error)[:500]]})
        except json.JSONDecodeError:
            self._send_json(handler, 400, {'error': 'invalid plan JSON'})
        except PlanningError as error:
            self._send_json(handler, 422, {'error': 'invalid plan', 'details': [str(error)[:500]]})
        except UnicodeDecodeError:
            self._send_json(handler, 400, {'error': 'plan mutation could not be decoded'})
        except OSError:
            self._send_json(handler, 503, {
                'error': 'mutation-outcome-uncertain',
                'details': ['Re-read the current plan and reconcile before retrying'],
            })

    def _serve_lifecycle_next(self, handler):
        try:
            selected = select_next(self.project_root)
            implementer = matching_runs(self.project_root, selected, 'implementer')
            self._send_json(handler, 200, dict(
                selected,
                reviewEligible=bool(implementer),
                implementationRunId=implementer[0]['runId'] if implementer else None,
            ))
        except AutomationError as error:
            self._send_json(handler, 409, {'error': str(error)[:500]})

    def _serve_lifecycle_jobs(self, handler):
        try:
            records, errors = load_jobs_for_read(self.project_root)
            payload = {'schema': 1, 'jobs': records, 'errors': errors}
            if len(json.dumps(payload).encode()) > MAX_UPSTREAM_BODY:
                self._send_json(handler, 413, {'error': 'lifecycle response too large'})
                return
            self._send_json(handler, 200, payload)
        except JobError as error:
            self._send_json(handler, 503, {'error': str(error)[:200]})

    def _proxy_host_job(self, handler):
        if not self._valid_action(handler):
            return
        try:
            length = int(handler.headers.get('Content-Length', '0'))
            if length < 1 or length > MAX_PLAN_BODY:
                self._send_json(handler, 413, {'error': 'invalid host payload size'})
                return
            payload = json.loads(handler.rfile.read(length).decode('utf-8'))
            if not isinstance(payload, dict) or payload.get('action') not in ('publish', 'pr-create', 'pr-merge', 'pr-checks'):
                self._send_json(handler, 400, {'error': 'invalid host action'})
                return
            if set(payload) - {'action', 'revision', 'runId', 'branch', 'base', 'title', 'body', 'number', 'head', 'headSha', 'idempotencyKey', 'recoveryJobId', 'recoveryKey'}:
                self._send_json(handler, 400, {'error': 'host payload contains unknown fields'})
                return
            if not payload.get('idempotencyKey'):
                self._send_json(handler, 400, {'error': 'idempotencyKey is required'})
                return
            port = int(os.environ.get('HOST_JOB_PORT', ''))
            if not 1 <= port <= 65535:
                raise ValueError('Host job broker port is invalid')
            token = read_host_token(self.project_root)
            connection = http.client.HTTPConnection(os.environ.get('HOST_JOB_HOST', 'host.docker.internal'), port, timeout=15)
            try:
                active_root = self._active_bootstrap_root()
                worktree = active_root.relative_to(self.project_root).as_posix()
                connection.request('POST', '/jobs', body=json.dumps(payload, separators=(',', ':')).encode(), headers={
                    'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
                    'X-Council-Worktree': worktree,
                })
                response = connection.getresponse()
                body = response.read(MAX_UPSTREAM_BODY + 1)
            finally:
                connection.close()
            if len(body) > MAX_UPSTREAM_BODY:
                self._send_json(handler, 413, {'error': 'host response too large'})
                return
            result = json.loads(body)
            if not isinstance(result, dict):
                self._send_json(handler, 503, {'error': 'host response is invalid'})
                return
            self._send_json(handler, response.status, result)
        except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError, HostJobError) as error:
            self._send_json(handler, 503, {'error': str(error)[:200]})

    def _mutate_automation_job(self, handler):
        if not self._valid_action(handler):
            return
        try:
            length = int(handler.headers.get('Content-Length', '0'))
            if length < 1 or length > MAX_PLAN_BODY:
                self._send_json(handler, 413, {'error': 'invalid automation payload size'})
                return
            payload = json.loads(handler.rfile.read(length).decode('utf-8'))
            if not isinstance(payload, dict) or not payload.get('action') or not payload.get('issue') or not payload.get('idempotencyKey'):
                self._send_json(handler, 400, {'error': 'action, issue, and idempotencyKey are required'})
                return
            allowed = {'action', 'issue', 'change', 'session', 'reconcile', 'idempotencyKey', 'recoveryJobId', 'recoveryKey'}
            if set(payload) - allowed:
                self._send_json(handler, 400, {'error': 'automation payload contains unknown fields'})
                return
            command = payload.pop('action')
            idempotency_key = payload.pop('idempotencyKey')
            record = submit_automation(self.project_root, command, payload, idempotency_key)
            self._send_json(handler, 202, record)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            self._send_json(handler, 400, {'error': str(error)[:200]})
        except (JobError, AutomationError) as error:
            self._send_json(handler, 400, {'error': str(error)[:500]})

    def _mutate_lifecycle_job(self, handler):
        if not self._valid_action(handler):
            return
        try:
            length = int(handler.headers.get('Content-Length', '0'))
            if length < 1 or length > MAX_PLAN_BODY:
                self._send_json(handler, 413, {'error': 'invalid lifecycle payload size'})
                return
            payload = json.loads(handler.rfile.read(length).decode('utf-8'))
            if not isinstance(payload, dict) or set(payload) != {'action', 'payload', 'idempotencyKey'}:
                self._send_json(handler, 400, {'error': 'lifecycle action, payload, and idempotencyKey are required'})
                return
            action = payload['action']
            evidence = payload['payload']
            if action not in ('run', 'resume', 'reconcile', 'approve') or not isinstance(evidence, dict):
                self._send_json(handler, 400, {'error': 'invalid lifecycle action or payload'})
                return
            if action == 'run' and (
                not isinstance(evidence.get('name'), str) or not isinstance(evidence.get('description'), str)
            ):
                self._send_json(handler, 400, {'error': 'application name and description must be strings'})
                return
            if action == 'run' and (len(evidence['name']) > 100 or len(evidence['description']) > 4000):
                self._send_json(handler, 413, {'error': 'application name or description is too large'})
                return
            record = submit_bootstrap(self.project_root, action, evidence, payload['idempotencyKey'])
            self._send_json(handler, 202, record)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            self._send_json(handler, 400, {'error': str(error)[:200]})
        except (JobError, BootstrapError) as error:
            self._send_json(handler, 400, {'error': str(error)[:500]})

    def _serve_reviews(self, handler):
        try:
            model = load_reviews(self._active_bootstrap_root())
            if len(json.dumps(model).encode()) > MAX_UPSTREAM_BODY:
                self._send_json(handler, 413, {'error': 'review response too large'})
                return
            self._send_json(handler, 200, model)
        except (OSError, ValueError) as error:
            self._send_json(handler, 200, {'schema': 1, 'reviews': [], 'errors': [str(error)[:200]]})

    def _serve_review_artifact(self, handler):
        parsed = urllib.parse.urlsplit(handler.path)
        try:
            query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True, max_num_fields=8)
        except ValueError:
            self._send_json(handler, 400, {'error': 'invalid review artifact query'})
            return
        values = query.get('review', [])
        if set(query) != {'review'} or len(values) != 1 or not re.fullmatch(r'[a-f0-9]{64}', values[0]):
            self._send_json(handler, 400, {'error': 'exactly one valid review ID is required'})
            return
        root = self._active_bootstrap_root()
        try:
            reviews = load_reviews(root)['reviews']
            review = next(item for item in reviews if item['reviewId'] == values[0])
            path = safe_path(root, review['artifact'])
            if path.is_symlink() or not path.is_file():
                self._send_json(handler, 404, {'error': 'review artifact is unavailable'})
                return
            body = read_artifact_bytes(root, path)
        except StopIteration:
            self._send_json(handler, 404, {'error': 'review not found'})
            return
        except (OSError, ValueError):
            self._send_json(handler, 404, {'error': 'review artifact is unavailable'})
            return
        if len(body) > MAX_UPSTREAM_BODY:
            self._send_json(handler, 413, {'error': 'review artifact exceeds 1 MiB'})
            return
        try:
            content = body.decode('utf-8')
        except UnicodeDecodeError:
            self._send_json(handler, 422, {'error': 'review artifact is not valid UTF-8'})
            return
        if hashlib.sha256(body).hexdigest() != review['artifactHash']:
            self._send_json(handler, 409, {'error': 'review artifact content is stale'})
            return
        self._send_json(handler, 200, {
            'artifact': review['artifact'], 'artifactHash': review['artifactHash'], 'content': content,
        })

    def _serve_delivery(self, handler):
        try:
            config = load_delivery_config(self.project_root)
        except (OSError, ValueError, json.JSONDecodeError):
            self._send_json(handler, 200, {
                'schema': 1,
                'source': {'kind': 'github', 'syncMode': 'host'},
                'freshness': 'config-invalid',
                'complete': False,
                'iteration': None,
                'errors': ['Delivery configuration is invalid'],
            })
            return
        try:
            snapshot = read_runtime_json(self.project_root, 'snapshot.json')
            attempt = read_runtime_json(self.project_root, 'last-attempt.json')
            model = derive_delivery(snapshot, attempt, config, datetime.now(timezone.utc))
            if len(json.dumps(model).encode()) > MAX_UPSTREAM_BODY:
                self._send_json(handler, 413, {'error': 'delivery response too large'})
                return
            self._send_json(handler, 200, model)
        except (OSError, ValueError, json.JSONDecodeError):
            self._send_json(handler, 200, {
                'schema': 1,
                'source': {'kind': 'github', 'syncMode': 'host'},
                'freshness': 'error',
                'complete': False,
                'iteration': None,
                'errors': ['Delivery data is unavailable or invalid'],
            })

    def _proxy_session_terminals(self, handler):
        session_name = handler.path[len('/api/sessions/'):-len('/terminals')]
        if not re.fullmatch(r'[A-Za-z0-9_-]+', session_name):
            self._send_json(handler, 404, {'error': 'not found'})
            return
        self._proxy(handler, 'GET', f'/sessions/{urllib.parse.quote(session_name)}/terminals')

    def _active_bootstrap_root(self):
        try:
            state = load_bootstrap_state(self.project_root)
            if state['worktree']:
                path = safe_path(self.project_root, state['worktree'])
                if path.is_dir():
                    return path
        except (BootstrapError, OSError, ValueError):
            pass
        return self.project_root

    def _serve_bootstrap(self, handler):
        try:
            model = public_bootstrap_state(load_bootstrap_state(self.project_root))
            self._send_json(handler, 200, model)
        except BootstrapError as error:
            if not safe_path(self.project_root, '.ai/council/runtime/bootstrap.json').exists():
                self._send_json(handler, 200, {'schema': 1, 'stage': 'not-started', 'status': 'not-started', 'error': None})
            else:
                self._send_json(handler, 200, {'schema': 1, 'stage': 'unknown', 'status': 'failed', 'error': str(error)[:500]})
        except OSError:
            self._send_json(handler, 200, {'schema': 1, 'stage': 'unknown', 'status': 'failed', 'error': 'Bootstrap state is unavailable'})

    def _serve_workflow(self, handler):
        root = self._active_bootstrap_root()
        try:
            path = safe_path(root, '.ai/council/workflow.json')
            if not path.is_file():
                self._send_json(handler, 404, {'error': 'workflow not found', 'status': 'empty'})
                return
            payload = load_manifest(root)
            errors = validate_manifest(root, payload)
            if errors:
                self._send_json(handler, 422, {'error': 'invalid workflow', 'details': errors})
                return
            self._send_json(handler, 200, payload)
        except ManifestTooLargeError as error:
            self._send_json(handler, 413, {'error': 'workflow manifest too large', 'details': [str(error)]})
        except FileNotFoundError:
            self._send_json(handler, 404, {'error': 'workflow not found', 'status': 'empty'})
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self._send_json(handler, 422, {'error': 'invalid workflow', 'details': [str(error)]})

    def _proxy_terminal(self, handler):
        suffix = handler.path[len('/api/terminals/'):]
        terminal_id = suffix.split('/', 1)[0].split('?', 1)[0]
        if not TERMINAL_ID.fullmatch(terminal_id):
            self._send_json(handler, 404, {'error': 'not found'})
            return
        remainder = suffix[len(terminal_id):]
        base, separator, query = remainder.partition('?')
        if base not in ('', '/output', '/output/range', '/working-directory'):
            self._send_json(handler, 404, {'error': 'not found'})
            return
        if base == '/output/range':
            try:
                parameters = urllib.parse.parse_qsl(query, keep_blank_values=True, strict_parsing=True)
                if len(parameters) != 2 or {key for key, _ in parameters} != {'offset', 'length'}:
                    raise ValueError('offset and length are required')
                values = dict(parameters)
                if not values['offset'].isdigit() or not values['length'].isdigit():
                    raise ValueError('offset and length must be integers')
                offset = int(values['offset'])
                length = int(values['length'])
                if length < 1 or length > 16384:
                    raise ValueError('length exceeds its bound')
            except ValueError:
                self._send_json(handler, 400, {'error': 'output range requires one nonnegative offset and length 1..16384'})
                return
            self._proxy(handler, 'GET', f'/terminals/{terminal_id}/output/range-bytes?offset={offset}&length={length}')
            return
        if not base:
            if separator:
                self._send_json(handler, 400, {'error': 'terminal state accepts no query parameters'})
                return
            self._proxy(handler, 'GET', f'/terminals/{terminal_id}')
            return
        if base == '/working-directory':
            if separator:
                self._send_json(handler, 400, {'error': 'working directory accepts no query parameters'})
                return
            self._proxy(handler, 'GET', f'/terminals/{terminal_id}/working-directory')
            return
        try:
            parameters = urllib.parse.parse_qsl(query, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            parameters = []
        if len(parameters) != 1 or parameters[0][0] != 'mode' or parameters[0][1] not in ('last', 'full'):
            self._send_json(handler, 400, {'error': 'output accepts exactly one mode parameter: last or full'})
            return
        self._proxy(handler, 'GET', f'/terminals/{terminal_id}/output?mode={parameters[0][1]}')

    def _read_terminal(self, terminal_id):
        connection = http.client.HTTPConnection(self.upstream_host, self.upstream_port, timeout=10)
        try:
            connection.request('GET', f'/terminals/{terminal_id}', headers={
                'Authorization': f'Bearer {self.cao_token}',
                'Content-Type': 'application/json',
                **({'Host': '127.0.0.1:9889'} if self.upstream_host == 'council' else {}),
            })
            response = connection.getresponse()
            payload = response.read(MAX_UPSTREAM_BODY + 1)
            if len(payload) > MAX_UPSTREAM_BODY:
                raise FollowupError(502, 'upstream-too-large', 'Current terminal state is too large to verify')
            if response.status != 200:
                raise FollowupError(502, 'state-unavailable', 'Current terminal state is unavailable; nothing was sent')
            terminal = json.loads(payload)
            if not isinstance(terminal, dict) or terminal.get('id') != terminal_id:
                raise FollowupError(409, 'stale-run', 'Terminal identity changed; nothing was sent')
            return terminal
        except FollowupError:
            raise
        except (OSError, http.client.HTTPException, json.JSONDecodeError):
            raise FollowupError(502, 'state-unavailable', 'Current terminal state is unavailable; nothing was sent')
        finally:
            connection.close()

    @staticmethod
    def _validate_followup(terminal, headers):
        intent = headers.get('X-Council-Intent', 'ask')
        if intent not in ('ask', 'guide', 'answer'):
            raise FollowupError(400, 'invalid-intent', 'Intent must be ask, guide, or answer')
        expected_incarnation = headers.get('X-Council-Session-Incarnation', '')
        if not expected_incarnation or terminal.get('session_incarnation_id') != expected_incarnation:
            raise FollowupError(409, 'stale-run', 'Terminal session incarnation is stale or unverified; nothing was sent')
        try:
            expected_generation = int(headers.get('X-Council-Status-Generation', ''))
        except ValueError:
            raise FollowupError(409, 'stale-state', 'Terminal status generation is stale or unverified; nothing was sent')
        if terminal.get('status_generation') != expected_generation:
            raise FollowupError(409, 'stale-state', 'Terminal status generation changed; nothing was sent')
        status = terminal.get('status')
        if intent == 'answer':
            if terminal.get('provider') not in NATIVE_ANSWER_PROVIDERS:
                raise FollowupError(409, 'unsupported-answer', 'This provider has no verified native answer state; nothing was sent')
            if status != 'waiting_user_answer':
                raise FollowupError(409, 'not-waiting', 'The provider is not waiting for an answer; nothing was sent')
        elif status not in SAFE_QUESTION_STATUSES:
            if status == 'processing':
                message = 'The agent is processing; your draft was not sent'
            elif status == 'waiting_user_answer':
                message = (
                    'This provider is waiting, but native answers are unsupported; nothing was sent'
                    if terminal.get('provider') not in NATIVE_ANSWER_PROVIDERS
                    else 'Use answer intent only after verifying the provider prompt; nothing was sent'
                )
            else:
                message = f'Terminal state {status or "unknown"} is not safe for follow-up; nothing was sent'
            raise FollowupError(409, 'unsafe-state', message)

    def _proxy(self, handler, method, path, body=None):
        connection = http.client.HTTPConnection(self.upstream_host, self.upstream_port, timeout=30 if method == 'POST' else 10)
        try:
            connection.request(method, path, body=body, headers={
                'Authorization': f'Bearer {self.cao_token}',
                'Content-Type': 'application/json',
                **({'Host': '127.0.0.1:9889'} if self.upstream_host == 'council' else {}),
            })
            response = connection.getresponse()
            payload = response.read(MAX_UPSTREAM_BODY + 1)
            if len(payload) > MAX_UPSTREAM_BODY:
                self._send_json(handler, 502, {'error': 'upstream response too large'})
                return
            handler.send_response(response.status)
            handler.send_header('Content-Type', response.getheader('Content-Type') or 'application/json')
            handler.send_header('Content-Length', str(len(payload)))
            handler.send_header('Cache-Control', 'no-store')
            handler.end_headers()
            handler.wfile.write(payload)
        except (OSError, http.client.HTTPException):
            self._send_json(handler, 502, {'error': 'upstream unavailable'})
        finally:
            connection.close()

    @staticmethod
    def _send_json(handler, status, value):
        body = json.dumps(value).encode()
        handler.send_response(status)
        handler.send_header('Content-Type', 'application/json')
        handler.send_header('Content-Length', str(len(body)))
        handler.send_header('Cache-Control', 'no-store')
        handler.end_headers()
        handler.wfile.write(body)

    def serve_forever(self):
        self.httpd.serve_forever()

    def shutdown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._singleton_lock is not None:
            os.close(self._singleton_lock)
            self._singleton_lock = None


def main():
    host = os.environ.get('DASHBOARD_HOST', '0.0.0.0')
    port = int(os.environ.get('DASHBOARD_PORT', '4322'))
    upstream = os.environ.get('CAO_API_URL', 'http://127.0.0.1:9889')
    token = os.environ.get('CAO_AUTH_LOCAL_TOKEN')
    action_token = os.environ.get('COUNCIL_ACTION_TOKEN')
    if not token:
        raise SystemExit('CAO_AUTH_LOCAL_TOKEN is required')
    if not action_token:
        raise SystemExit('COUNCIL_ACTION_TOKEN is required')
    static_dir = pathlib.Path(__file__).resolve().parent / 'dashboard'
    server = DashboardServer(host, port, upstream, token, static_dir, action_token=action_token)
    print(f'Workflow dashboard listening on {host}:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == '__main__':
    main()
