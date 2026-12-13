import argparse
import fcntl
import hashlib
import hmac
import json
import os
import pathlib
import re
import secrets
import stat
import subprocess
import sys
import threading

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_github import atomic_write
from tools.council_automation import git_output, load_automation_records
from tools.council_jobs import JobError, recover_jobs, submit_job, transition_job
from tools.council_lifecycle import public_evidence
from tools.council_publish import PublicationConflict, PublicationUncertain, publish_plan
from tools.council_workflow import safe_path
from tools.council_delivery import load_delivery_config


MAX_BODY = 64 * 1024
MAX_GH_OUTPUT = 64 * 1024
HOST_JOB_LOCK = threading.Lock()


class HostJobError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def config_home():
    return pathlib.Path(os.environ.get('AI_COUNCIL_HOST_CONFIG_HOME', pathlib.Path.home() / '.config/ai-council'))


def repository_key(root):
    return hashlib.sha256(str(pathlib.Path(root).resolve()).encode()).hexdigest()[:12]


def token_path(root):
    return config_home() / f'broker-{repository_key(root)}-token'


def metadata_path(root):
    return config_home() / f'broker-{repository_key(root)}.json'


def write_private(path, value):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    atomic_write(path, value.encode() + b'\n')


def read_private(path):
    info = path.lstat()
    if path.is_symlink() or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
        raise HostJobError(500, 'Host job credential is invalid')
    if info.st_uid != os.getuid():
        raise HostJobError(500, 'Host job credential owner is invalid')
    value = path.read_text().strip()
    if not value:
        raise HostJobError(500, 'Host job credential is empty')
    return value


def read_host_token(root=None):
    configured = os.environ.get('HOST_JOB_TOKEN')
    if configured:
        return configured
    return read_private(token_path(root))


def read_host_metadata(root):
    try:
        payload = json.loads(read_private(metadata_path(root)))
    except (OSError, json.JSONDecodeError) as error:
        raise HostJobError(503, 'Host job broker is unavailable') from error
    if not isinstance(payload, dict) or not isinstance(payload.get('pid'), int) or not isinstance(payload.get('port'), int):
        raise HostJobError(503, 'Host job broker metadata is invalid')
    return payload


def run_gh(arguments, allow_404=False):
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HostJobError(503, 'GitHub CLI outcome is uncertain') from error
    if allow_404 and result.returncode == 1 and '404' in result.stderr:
        return None
    if result.returncode:
        raise HostJobError(503, 'GitHub CLI operation failed')
    result.stdout = result.stdout[-MAX_GH_OUTPUT:]
    result.stderr = result.stderr[-16000:]
    return result


def json_gh(arguments, allow_404=False, allow_list=False):
    result = run_gh(arguments, allow_404=allow_404)
    if result is None:
        return None
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise HostJobError(503, 'GitHub CLI returned malformed JSON') from error
    if not isinstance(payload, dict) and not (allow_list and isinstance(payload, list)):
        raise HostJobError(503, 'GitHub CLI returned an invalid object')
    return payload


def ref(value, label):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9._/-]{1,100}', value) or '..' in value:
        raise HostJobError(400, f'{label} is invalid')
    return value


def repository(root):
    try:
        config = load_delivery_config(root)
    except (OSError, ValueError) as error:
        raise HostJobError(409, 'Repository identity is unavailable') from error
    if not isinstance(config, dict) or not isinstance(config.get('repository'), str):
        raise HostJobError(409, 'Repository identity is unavailable')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', config['repository']):
        raise HostJobError(409, 'Repository identity is invalid')
    if config.get('authStatus') == 'pending-app':
        raise HostJobError(409, 'Host publication and PR operations require the M2 App broker or a distinct approved ongoing credential')
    return config['repository']


def implementation_evidence(root, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[a-f0-9]{64}', run_id):
        raise HostJobError(400, 'Exact implementation run is required')
    matches = [record for record in load_automation_records(root) if record['runId'] == run_id and record['role'] == 'implementer']
    if len(matches) != 1:
        raise HostJobError(409, 'Exactly one implementer run is required')
    record = matches[0]
    config = load_delivery_config(root)
    base = config.get('baseBranch', 'main')
    number = record['issue'].rsplit('#', 1)[1]
    return {
        'runId': run_id,
        'branch': f"council/{number}-{record['change']}-implement",
        'base': ref(base, 'PR base'),
        'headSha': git_output(pathlib.Path(record['worktree']), 'rev-parse', 'HEAD'),
    }


def pr_view(root, number, fields):
    return json_gh(['gh', 'pr', 'view', str(number), '--repo', repository(root), '--json', fields])


def require_pr_url(root, current, number):
    expected = f'https://github.com/{repository(root)}/pull/{number}'
    if current.get('url') != expected:
        raise HostJobError(409, 'PR repository identity does not match')


def find_open_pr(root, evidence):
    matches = json_gh([
        'gh', 'pr', 'list', '--repo', repository(root), '--head', evidence['branch'], '--base', evidence['base'],
        '--state', 'open', '--json', 'number,url,headRefName,baseRefName,headRefOid,state',
    ], allow_list=True)
    exact = [item for item in matches if (
        item.get('state') == 'OPEN' and item.get('headRefName') == evidence['branch']
        and item.get('baseRefName') == evidence['base'] and item.get('headRefOid') == evidence['headSha']
    )]
    if len(exact) > 1:
        raise HostJobError(409, 'Multiple matching open PRs are ambiguous')
    if not exact:
        return None
    require_pr_url(root, exact[0], exact[0].get('number'))
    return exact[0]


def requested_implementation(root, payload):
    evidence = implementation_evidence(root, payload.get('runId'))
    for field, key in (('head', 'branch'), ('base', 'base'), ('headSha', 'headSha')):
        if payload.get(field) != evidence[key]:
            raise HostJobError(409, 'PR evidence differs from the implementation run')
    return evidence


def check_green(root, number, head_sha):
    current = pr_view(root, number, 'number,headRefName,baseRefName,headRefOid,statusCheckRollup,url,state,mergeCommit')
    if current.get('state') != 'OPEN':
        raise HostJobError(409, 'PR is not open')
    require_pr_url(root, current, number)
    if current.get('headRefOid') != head_sha:
        raise HostJobError(409, 'PR head SHA changed before merge')
    checks = current.get('statusCheckRollup')
    if not isinstance(checks, list) or not checks:
        raise HostJobError(409, 'Required PR checks are unavailable')
    if any((item.get('conclusion') or item.get('state')) != 'SUCCESS' for item in checks):
        raise HostJobError(409, 'Required PR checks are not green')
    required = json_gh(['gh', 'api', f'repos/{repository(root)}/branches/{current["baseRefName"]}/protection/required_status_checks'], allow_404=True)
    if required is None:
        raise HostJobError(503, 'Required check metadata is unavailable')
    contexts = required.get('contexts')
    if not isinstance(contexts, list):
        raise HostJobError(503, 'Required check contexts are invalid')
    for context in contexts:
        matching = [item for item in checks if item.get('context') == context or item.get('name') == context]
        if not matching or any((item.get('conclusion') or item.get('state')) != 'SUCCESS' for item in matching):
            raise HostJobError(409, f'Required check is not green: {context}')
    return current


def execute(root, payload):
    action = payload.get('action')
    if action == 'publish':
        revision = payload.get('revision')
        if not isinstance(revision, str) or not re.fullmatch(r'[a-f0-9]{64}', revision):
            raise HostJobError(400, 'Exact plan revision is required')
        repository(root)
        return publish_plan(root, apply=True, revision=revision)
    if action == 'pr-create':
        evidence = implementation_evidence(root, payload.get('runId'))
        branch = ref(payload.get('branch'), 'PR branch')
        base = ref(payload.get('base'), 'PR base')
        if branch != evidence['branch'] or base != evidence['base']:
            raise HostJobError(409, 'PR refs differ from the implementation run')
        title = payload.get('title')
        body = payload.get('body', '')
        if not isinstance(title, str) or not 1 <= len(title) <= 200 or not isinstance(body, str) or len(body) > 4000:
            raise HostJobError(400, 'PR title or body is invalid')
        existing = find_open_pr(root, evidence)
        if existing is not None:
            return {'number': existing['number'], 'url': existing['url'], 'state': 'OPEN', 'headSha': evidence['headSha'], 'runId': evidence['runId']}
        result = run_gh(['gh', 'pr', 'create', '--repo', repository(root), '--base', base, '--head', branch, '--title', title, '--body', body])
        url = result.stdout.strip()
        match = re.fullmatch(r'https://github.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/([1-9][0-9]*)', url)
        if not match:
            raise HostJobError(503, 'PR creation returned an invalid URL')
        number = int(match.group(1))
        if url != f'https://github.com/{repository(root)}/pull/{number}':
            raise HostJobError(409, 'PR creation returned a different repository')
        created = json_gh(['gh', 'pr', 'view', url, '--json', 'number,url,headRefName,baseRefName,headRefOid,state'])
        if created.get('number') != number or created.get('state') != 'OPEN' or created.get('headRefName') != branch or created.get('baseRefName') != base or created.get('headRefOid') != evidence['headSha']:
            raise HostJobError(409, 'PR evidence differs from the implementation run')
        return {'number': number, 'url': created['url'], 'state': 'OPEN', 'headSha': evidence['headSha'], 'runId': evidence['runId']}
    if action == 'pr-checks':
        number = payload.get('number')
        if type(number) is not int or number < 1:
            raise HostJobError(400, 'PR number is invalid')
        head = ref(payload.get('head'), 'PR head')
        base = ref(payload.get('base'), 'PR base')
        head_sha = payload.get('headSha')
        if not isinstance(head_sha, str) or not re.fullmatch(r'[a-f0-9]{40}', head_sha):
            raise HostJobError(400, 'Exact PR head SHA is required')
        evidence = requested_implementation(root, payload)
        current = pr_view(root, number, 'number,headRefName,baseRefName,headRefOid,statusCheckRollup,url,state,mergeCommit')
        if current.get('number') != number or current.get('headRefName') != head or current.get('baseRefName') != base or current.get('headRefOid') != head_sha:
            raise HostJobError(409, 'PR identity does not match the requested checks')
        require_pr_url(root, current, number)
        check_green(root, number, head_sha)
        return {'state': 'green', 'headSha': head_sha, 'runId': evidence['runId']}
    if action == 'pr-merge':
        number = payload.get('number')
        if type(number) is not int or number < 1:
            raise HostJobError(400, 'PR number is invalid')
        head = ref(payload.get('head'), 'PR head')
        base = ref(payload.get('base'), 'PR base')
        head_sha = payload.get('headSha')
        if not isinstance(head_sha, str) or not re.fullmatch(r'[a-f0-9]{40}', head_sha):
            raise HostJobError(400, 'Exact PR head SHA is required')
        evidence = requested_implementation(root, payload)
        current = pr_view(root, number, 'number,headRefName,baseRefName,headRefOid,statusCheckRollup,url,state,mergeCommit')
        if current.get('number') != number or current.get('headRefName') != head or current.get('baseRefName') != base or current.get('headRefOid') != head_sha:
            raise HostJobError(409, 'PR identity does not match the requested merge')
        require_pr_url(root, current, number)
        if current.get('state') == 'MERGED':
            merge_commit = current.get('mergeCommit')
            if not isinstance(merge_commit, dict) or not re.fullmatch(r'[a-f0-9]{40}', merge_commit.get('oid', '')):
                raise HostJobError(503, 'Merged PR identity is unavailable')
            return {'number': number, 'url': current['url'], 'state': 'MERGED', 'mergeCommit': merge_commit['oid'], 'runId': evidence['runId']}
        check_green(root, number, head_sha)
        check_green(root, number, head_sha)
        run_gh(['gh', 'pr', 'merge', str(number), '--merge', '--repo', repository(root)])
        merged = pr_view(root, number, 'state,mergeCommit,headRefOid,url')
        require_pr_url(root, merged, number)
        if merged.get('state') != 'MERGED' or not isinstance(merged.get('mergeCommit'), dict) or not merged['mergeCommit'].get('oid') or merged.get('headRefOid') != head_sha:
            raise HostJobError(503, 'PR merge identity could not be verified')
        return {'number': number, 'url': current.get('url'), 'state': 'MERGED', 'mergeCommit': merged['mergeCommit']['oid'], 'runId': evidence['runId']}
    raise HostJobError(400, 'Unknown host job action')


def operation_evidence(action, result):
    fields = {
        'publish': ('status', 'repository', 'revision'),
        'pr-create': ('number', 'url', 'state', 'headSha', 'runId'),
        'pr-checks': ('state', 'headSha', 'runId'),
        'pr-merge': ('number', 'url', 'state', 'mergeCommit', 'runId'),
    }[action]
    if not isinstance(result, dict):
        raise HostJobError(503, 'Host operation returned invalid evidence')
    evidence = {}
    for field in fields:
        value = result.get(field)
        if value is None or isinstance(value, (str, int, bool)):
            evidence[field] = value
    return public_evidence(evidence)


def execute_host_job(root, job_id, payload, execution_root, lease):
    try:
        transition_job(root, job_id, 'running', 'host-operation', worker='host', lease=lease)
        with HOST_JOB_LOCK:
            result = execute(execution_root, payload)
        transition_job(root, job_id, 'completed', 'complete', evidence_patch=operation_evidence(payload['action'], result), worker='host', lease=lease)
    except PublicationUncertain as error:
        transition_job(root, job_id, 'uncertain', 'uncertain', error=str(error)[:500], worker='host', lease=lease)
    except PublicationConflict as error:
        transition_job(root, job_id, 'failed', 'conflict', error=str(error)[:500], worker='host', lease=lease)
    except HostJobError as error:
        transition_job(root, job_id, 'uncertain' if error.status >= 500 else 'failed', 'uncertain' if error.status >= 500 else 'failed', error=str(error)[:500], worker='host', lease=lease)
    except JobError:
        return
    except (OSError, ValueError) as error:
        transition_job(root, job_id, 'uncertain', 'uncertain', error=str(error)[:500], worker='host', lease=lease)
    except Exception:
        transition_job(root, job_id, 'uncertain', 'uncertain', error='Host operation outcome is uncertain', worker='host', lease=lease)


def submit_host_job(root, payload, idempotency_key, execution_root=None):
    if ('recoveryJobId' in payload or 'recoveryKey' in payload) and not all(
        isinstance(payload.get(key), str) and payload[key] for key in ('recoveryJobId', 'recoveryKey')
    ):
        raise HostJobError(400, 'Exact recovery job and idempotency key are required')
    worker_payload = {key: value for key, value in payload.items() if key not in ('recoveryJobId', 'recoveryKey')}
    selected_root = pathlib.Path(execution_root or root).resolve()
    evidence = public_evidence(worker_payload)
    evidence['worktree'] = selected_root.relative_to(pathlib.Path(root).resolve()).as_posix()
    record = submit_job(
        root, f"host-{payload.get('action')}", evidence, payload.get('recoveryKey', idempotency_key),
        worker='host', recover_job_id=payload.get('recoveryJobId'),
    )
    if record.worker_lease:
        threading.Thread(
            target=execute_host_job,
            args=(root, record['jobId'], worker_payload, selected_root, record.worker_lease),
            daemon=True,
        ).start()
    return record


class HostJobServer:
    def __init__(self, root):
        self.root = pathlib.Path(root).resolve()
        lock_path = config_home() / f'broker-{repository_key(self.root)}.lock'
        lock_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        lock_path.parent.chmod(0o700)
        self._singleton_lock = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            fcntl.flock(self._singleton_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self._singleton_lock)
            raise OSError('Host job broker is already running for this repository')
        recover_jobs(self.root, worker='host')
        path = token_path(self.root)
        if not path.exists():
            write_private(path, secrets.token_urlsafe(32))
        self.token = read_host_token(self.root)
        self.token_path = path
        self.httpd = self._make_server()
        self.server_port = self.httpd.server_port
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def _make_server(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                if self.path != '/jobs':
                    self.send_error(404)
                    return
                try:
                    provided = self.headers.get('Authorization', '')
                    expected = f'Bearer {server.token}'
                    if not provided or not hmac.compare_digest(provided.encode(), expected.encode()):
                        server.send_json(self, 403, {'error': 'invalid broker token'})
                        return
                    length = int(self.headers.get('Content-Length', '0'))
                    if length < 1 or length > MAX_BODY:
                        server.send_json(self, 413, {'error': 'invalid payload size'})
                        return
                    payload = json.loads(self.rfile.read(length).decode('utf-8'))
                    if not isinstance(payload, dict) or 'idempotencyKey' not in payload:
                        server.send_json(self, 400, {'error': 'idempotencyKey is required'})
                        return
                    if payload.get('action') not in ('publish', 'pr-create', 'pr-merge', 'pr-checks'):
                        server.send_json(self, 400, {'error': 'invalid host action'})
                        return
                    if set(payload) - {'action', 'revision', 'runId', 'branch', 'base', 'title', 'body', 'number', 'head', 'headSha', 'idempotencyKey', 'recoveryJobId', 'recoveryKey'}:
                        server.send_json(self, 400, {'error': 'unknown payload field'})
                        return
                    worktree = self.headers.get('X-Council-Worktree', '.')
                    root = safe_path(server.root, worktree)
                    if not root.is_dir():
                        raise HostJobError(400, 'Host job worktree is unavailable')
                    result = submit_host_job(server.root, payload, payload['idempotencyKey'], execution_root=root)
                    server.send_json(self, 202, result)
                except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
                    server.send_json(self, 400, {'error': 'invalid host job payload'})
                except Exception as error:
                    server.send_json(self, 400, {'error': str(error)[:500]})

        return ThreadingHTTPServer(('127.0.0.1', 0), Handler)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._singleton_lock is not None:
            os.close(self._singleton_lock)
            self._singleton_lock = None

    @staticmethod
    def send_json(handler, status, payload):
        body = json.dumps(payload, separators=(',', ':'), ensure_ascii=True).encode()
        handler.send_response(status)
        handler.send_header('Content-Type', 'application/json')
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    args = parser.parse_args(argv)
    server = HostJobServer(args.root)
    write_private(metadata_path(args.root), json.dumps({'pid': os.getpid(), 'port': server.server_port}, separators=(',', ':')))
    try:
        server.thread.join()
    finally:
        server.close()
        path = metadata_path(args.root)
        if path.exists():
            path.unlink()


if __name__ == '__main__':
    main()
