#!/usr/bin/env python3
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import http.client
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse
import uuid

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_delivery import derive_delivery, load_delivery_config
from tools.council_github import read_runtime_json
from tools.council_planning import load_plan
from tools.council_publish import MAX_BODY as MAX_PUBLICATION_BYTES, publication_path, validate_journal
from tools.council_runs import (
    CHANGE, ISSUE, TERMINAL_ID, http_terminal_transport, link_run, load_records,
    read_cao_token, read_current_terminal, read_record, validate_record,
)
from tools.council_workflow import safe_path


class AutomationError(ValueError):
    pass


def parse_issue(value, expected_repository=None):
    if not isinstance(value, str) or not ISSUE.fullmatch(value):
        raise AutomationError('Issue must use owner/repository#number')
    repository, number = value.rsplit('#', 1)
    if expected_repository is not None and repository != expected_repository:
        raise AutomationError('Issue belongs to a different repository')
    return repository, int(number)


def focused_change(root, requested=None):
    changes_root = pathlib.Path(root) / 'openspec/changes'
    changes = sorted(path.name for path in changes_root.iterdir() if path.is_dir() and path.name != 'archive') if changes_root.exists() else []
    if requested is not None:
        if not isinstance(requested, str) or not CHANGE.fullmatch(requested) or requested not in changes:
            raise AutomationError('Requested OpenSpec change is not active')
        return requested
    if len(changes) != 1:
        raise AutomationError('Exactly one active change is required; use --change to disambiguate')
    return changes[0]


def current_publication(root, repository):
    plan = load_plan(root)
    if plan['approvalStatus'] != 'approved':
        raise AutomationError('The current plan requires exact human approval')
    path = publication_path(root)
    try:
        if path.is_symlink() or not path.is_file():
            raise AutomationError('A complete current publication journal is required')
        with path.open('rb') as source:
            body = source.read(MAX_PUBLICATION_BYTES + 1)
        if len(body) > MAX_PUBLICATION_BYTES:
            raise AutomationError('Publication journal exceeds its size bound')
        journal = json.loads(body)
        validate_journal(journal, repository)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AutomationError('Publication journal is unavailable or malformed') from error
    if journal['status'] != 'complete' or journal['revision'] != plan['revision']:
        raise AutomationError('Publication must be complete for the exact approved plan revision')
    return plan, journal


def select_next(root, change=None, now=None):
    root = pathlib.Path(root).resolve()
    try:
        config = load_delivery_config(root)
        if config is None:
            raise AutomationError('Delivery configuration is required')
        snapshot = read_runtime_json(root, 'snapshot.json')
        attempt = read_runtime_json(root, 'last-attempt.json')
        current = now or datetime.datetime.now(datetime.timezone.utc)
        delivery = derive_delivery(snapshot, attempt, config, current)
        if not delivery['complete'] or delivery['freshness'] != 'fresh':
            raise AutomationError('A complete fresh delivery snapshot is required')
        plan, journal = current_publication(root, config['repository'])
        candidates = []
        for item in delivery['items']:
            if item.get('repository') != config['repository'] or item.get('iterationId') is not None:
                continue
            if item.get('status') != 'todo' or item.get('issueState') != 'OPEN' or item.get('hasSubIssues') or item.get('excluded'):
                continue
            if any(dependency.get('state') != 'CLOSED' for dependency in item.get('blockedBy', [])):
                continue
            if not isinstance(item.get('number'), int) or not item.get('url'):
                continue
            matches = [(key, identity) for key, identity in journal['items'].items() if identity['number'] == item['number']]
            if len(matches) > 1:
                raise AutomationError('Publication journal has ambiguous issue mappings')
            if matches:
                candidates.append((item, matches[0][0]))
        if not candidates:
            raise AutomationError('No eligible approved published leaf issue is available')
        item, key = sorted(candidates, key=lambda candidate: candidate[0]['number'])[0]
        return {
            'issue': f"{config['repository']}#{item['number']}", 'key': key,
            'title': item['title'], 'url': item['url'], 'change': focused_change(root, change),
            'revision': plan['revision'],
        }
    except AutomationError:
        raise
    except (OSError, ValueError) as error:
        raise AutomationError(str(error)[:500]) from error


def git_output(root, *args):
    try:
        result = subprocess.run(
            ['git', '-C', str(root), *args], check=True, capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise AutomationError('Git worktree operation failed') from error
    return result.stdout.strip()


def repair_worktree(root, worktree):
    marker = pathlib.Path(worktree) / '.git'
    if marker.is_symlink():
        raise AutomationError('Task worktree Git marker must not be a symlink')
    if marker.is_file():
        git_output(root, 'worktree', 'repair', str(worktree))


@contextlib.contextmanager
def automation_lock(root):
    path = safe_path(root, '.ai/council/runtime/automation.lock')
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def load_automation_records(root):
    root = pathlib.Path(root).resolve()
    directory = safe_path(root, '.ai/council/runtime/runs')
    if not directory.exists():
        return []
    if directory.is_symlink() or not directory.is_dir():
        raise AutomationError('Run record directory is invalid')
    records = []
    identities = set()
    paths = sorted(directory.iterdir())
    if len(paths) > 200:
        raise AutomationError('Run record directory exceeds its bound')
    try:
        for path in paths:
            if path.suffix != '.json':
                continue
            if path.is_symlink() or not path.is_file():
                raise AutomationError('Run record must be a regular non-symlink file')
            record = read_record(path)
            if record['repository'] == '/workspace':
                relative = pathlib.PurePosixPath(record['worktree']).relative_to('/workspace')
                record = dict(
                    record, repository=str(root),
                    worktree=str(root / pathlib.Path(relative.as_posix())),
                )
            validate_record(record, root)
            if path.name != f"{record['runId']}.json" or record['runId'] in identities:
                raise AutomationError('Run record identity is invalid or duplicated')
            identities.add(record['runId'])
            records.append(record)
    except (OSError, ValueError) as error:
        raise AutomationError(str(error)[:500]) from error
    return records


def matching_runs(root, selected, role, worktree=None):
    matches = []
    for record in load_automation_records(root):
        if record['issue'] == selected['issue'] and record['change'] == selected['change'] and record['role'] == role:
            if worktree is None or record['worktree'] == str(worktree):
                matches.append(record)
    if len(matches) > 1:
        raise AutomationError('Multiple exact run records are ambiguous')
    return matches


def prepare_worktree(root, selected, role):
    root = pathlib.Path(root).resolve()
    if role not in ('implementer', 'reviewer'):
        raise AutomationError('Role must be implementer or reviewer')
    if not isinstance(selected, dict):
        raise AutomationError('Selected issue is invalid')
    with automation_lock(root):
        current = select_next(root, selected.get('change'))
        if current['issue'] != selected.get('issue') or current['key'] != selected.get('key'):
            raise AutomationError('Selected issue changed; run next again')
        repository, number = parse_issue(current['issue'], current['url'].split('/issues/')[0].removeprefix('https://github.com/'))
        branch = f"council/{number}-{current['change']}-{'implement' if role == 'implementer' else 'review'}"
        path = safe_path(root, f".cao/worktrees/{number}-{current['change']}-{role}")
        base_revision = None
        if role == 'reviewer':
            implementer = matching_runs(root, current, 'implementer')
            if not implementer:
                raise AutomationError('Review requires an exact implementation run')
            implementation_path = pathlib.Path(implementer[0]['worktree'])
            repair_worktree(root, implementation_path)
            if git_output(implementation_path, 'status', '--porcelain'):
                raise AutomationError('Implementation worktree has uncommitted changes; commit them before review')
            base_revision = git_output(implementation_path, 'rev-parse', 'HEAD')
        else:
            base_revision = git_output(root, 'rev-parse', 'HEAD')
        if path.exists():
            if path.is_symlink() or not path.is_dir():
                raise AutomationError('Task worktree must be a regular confined directory')
            repair_worktree(root, path)
            if git_output(path, 'branch', '--show-current') != branch:
                raise AutomationError('Existing worktree is on a different branch')
            if role == 'reviewer' and git_output(path, 'rev-parse', 'HEAD') != base_revision:
                raise AutomationError('Review worktree differs from the implementation revision')
            if git_output(path, 'status', '--porcelain'):
                raise AutomationError('Task worktree has uncommitted work; preserve and reconcile it')
        else:
            branch_exists = subprocess.run(
                ['git', '-C', str(root), 'show-ref', '--verify', '--quiet', f'refs/heads/{branch}'],
            ).returncode == 0
            if branch_exists:
                git_output(root, 'worktree', 'add', str(path), branch)
            else:
                git_output(root, 'worktree', 'add', '-b', branch, str(path), base_revision)
        head = git_output(path, 'rev-parse', 'HEAD')
        result = {
            'state': 'prepared', 'issue': current['issue'], 'key': current['key'], 'change': current['change'],
            'title': current['title'], 'role': role, 'branch': branch, 'worktree': str(path), 'head': head,
            'baseRevision': base_revision, 'revision': current['revision'],
        }
        existing = matching_runs(root, current, role, path)
        if existing:
            result.update(state='already-launched', runId=existing[0]['runId'])
        return result


class AutomationUncertain(AutomationError):
    def __init__(self, message, session=None):
        super().__init__(message)
        self.session = session


def cao_request(method, path, payload=None):
    parsed = urllib.parse.urlparse(os.environ.get('CAO_API_URL', 'http://127.0.0.1:9889'))
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', 'council') or not parsed.port:
        raise AutomationError('CAO API endpoint is invalid')
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=90)
    try:
        headers = {'Authorization': f'Bearer {read_cao_token()}', 'Accept': 'application/json', 'Content-Type': 'application/json'}
        if parsed.hostname == 'council':
            headers['Host'] = '127.0.0.1:9889'
        body = json.dumps(payload, separators=(',', ':'), ensure_ascii=True).encode() if payload is not None else None
        if body is not None and len(body) > 64 * 1024:
            raise AutomationError('CAO request is too large')
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        content = response.read(1024 * 1024 + 1)
        if response.status not in range(200, 300):
            raise AutomationError('CAO API request failed')
        if len(content) > 1024 * 1024:
            raise AutomationError('CAO response is too large')
        if not content:
            return None
        return json.loads(content)
    except (OSError, http.client.HTTPException, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AutomationError('CAO API response is unavailable') from error
    finally:
        connection.close()


def launch_arguments(arguments):
    session = arguments[arguments.index('--session-name') + 1]
    profile = arguments[arguments.index('--agents') + 1]
    provider = arguments[arguments.index('--provider') + 1]
    worktree = arguments[arguments.index('--working-directory') + 1]
    fields = {
        'session_name': session, 'agent_profile': profile, 'provider': provider,
        'working_directory': worktree, 'idempotency_key': session,
    }
    grants = [arguments[index + 1] for index, value in enumerate(arguments) if value == '--allowed-tools']
    if grants:
        fields['allowed_tools'] = ','.join(grants)
    query = urllib.parse.urlencode(fields)
    path = f'/sessions?{query}'
    return path, {'initial_message': arguments[-1]}


def cao_runner(arguments):
    try:
        path, payload = launch_arguments(arguments)
        cao_request('POST', path, payload)
    except (AutomationError, OSError, ValueError) as error:
        raise AutomationUncertain('CAO launch outcome is uncertain; reconcile the exact session before retrying') from error


def read_session_terminals(session):
    if not isinstance(session, str) or not re.fullmatch(r'[a-z0-9-]{1,128}', session):
        raise AutomationError('CAO session identity is invalid')
    payload = cao_request('GET', f'/sessions/{urllib.parse.quote(session, safe="")}/terminals')
    if payload == [] and not session.startswith('cao-'):
        payload = cao_request('GET', f'/sessions/cao-{urllib.parse.quote(session, safe="")}/terminals')
    if not isinstance(payload, list) or len(payload) > 200:
        raise AutomationError('CAO terminal list is invalid')
    return payload


def read_terminal_working_directory(terminal_id):
    if not isinstance(terminal_id, str) or not TERMINAL_ID.fullmatch(terminal_id):
        raise AutomationError('CAO terminal identity is invalid')
    payload = cao_request('GET', f'/terminals/{urllib.parse.quote(terminal_id, safe="")}/working-directory')
    if not isinstance(payload, dict) or not isinstance(payload.get('working_directory'), str):
        raise AutomationError('CAO working directory response is invalid')
    return payload['working_directory']


def record_matching_terminal(root, prepared, session, terminal_lister, terminal_reader, working_directory_reader=None):
    terminals = terminal_lister(session)
    if not isinstance(terminals, list) or len(terminals) > 200:
        raise AutomationError('CAO terminal list is invalid')
    provider = 'kimi_cli' if prepared['role'] == 'implementer' else 'codex'
    session_names = {session, session if session.startswith('cao-') else f'cao-{session}'}
    working_directory_reader = working_directory_reader or read_terminal_working_directory
    matches = []
    for entry in terminals:
        if not isinstance(entry, dict) or not isinstance(entry.get('id'), str):
            raise AutomationError('CAO terminal identity is malformed')
        current = terminal_reader(entry['id'])
        if current.get('id') != entry['id']:
            raise AutomationError('CAO returned a different terminal identity')
        current_session = current.get('sessionName') or current.get('session_name')
        current_worktree = current.get('worktree') or current.get('working_directory')
        if current_worktree is None:
            current_worktree = working_directory_reader(current['id'])
        current = dict(current, working_directory=current_worktree)
        if current_session in session_names and current.get('provider') == provider and current_worktree == prepared['worktree']:
            matches.append(current)
    if len(matches) != 1:
        raise AutomationError('Exactly one matching CAO terminal is required')
    current = matches[0]
    record = link_run(
        root, current['id'], prepared['issue'], prepared['change'], prepared['role'],
        current.get('session_incarnation_id'), transport=lambda request, timeout, maximum: current,
    )
    return {'state': 'launched', 'runId': record['runId'], 'session': session}


def _launch_internal_unlocked(root, prepared, runner=None, terminal_lister=None, terminal_reader=None, session=None, reconcile=False):
    root = pathlib.Path(root).resolve()
    runner = runner or cao_runner
    terminal_lister = terminal_lister or read_session_terminals
    terminal_reader = terminal_reader or (lambda terminal_id: read_current_terminal(
        terminal_id, http_terminal_transport, cao_url=os.environ.get('CAO_API_URL', 'http://127.0.0.1:9889'),
    ))
    if prepared.get('state') == 'already-launched':
        existing = matching_runs(root, prepared, prepared.get('role'), pathlib.Path(prepared['worktree']))
        if not existing or existing[0]['runId'] != prepared.get('runId'):
            raise AutomationError('Existing run identity is invalid')
        return {'state': 'already-launched', 'runId': existing[0]['runId']}
    role = prepared.get('role')
    if role not in ('implementer', 'reviewer'):
        raise AutomationError('Role must be implementer or reviewer')
    expected_worktree = safe_path(root, f".cao/worktrees/{parse_issue(prepared.get('issue'))[1]}-{prepared.get('change')}-{role}")
    if pathlib.Path(prepared.get('worktree', '')).absolute() != expected_worktree:
        raise AutomationError('Launch worktree identity is invalid')
    number = parse_issue(prepared['issue'])[1]
    current = select_next(root, prepared.get('change'))
    if any(prepared.get(field) != current[field] for field in ('issue', 'key', 'change', 'revision')):
        raise AutomationError('Selected issue or approved revision changed; prepare again')
    expected_branch = f"council/{number}-{current['change']}-{'implement' if role == 'implementer' else 'review'}"
    repair_worktree(root, expected_worktree)
    if prepared.get('branch') != expected_branch or git_output(expected_worktree, 'branch', '--show-current') != expected_branch:
        raise AutomationError('Launch branch identity is invalid')
    if git_output(expected_worktree, 'status', '--porcelain'):
        raise AutomationError('Task worktree has uncommitted work; preserve and reconcile it')
    if role == 'reviewer':
        implementer = matching_runs(root, current, 'implementer')
        if not implementer:
            raise AutomationError('Review requires an exact implementation run')
        implementation_path = pathlib.Path(implementer[0]['worktree'])
        repair_worktree(root, implementation_path)
        if git_output(implementation_path, 'status', '--porcelain'):
            raise AutomationError('Implementation worktree has uncommitted changes; commit them before review')
        implementation_revision = git_output(implementation_path, 'rev-parse', 'HEAD')
        if prepared.get('baseRevision') != implementation_revision or git_output(expected_worktree, 'rev-parse', 'HEAD') != implementation_revision:
            raise AutomationError('Review worktree differs from the exact implementation revision')
    session = session or f'council-m5-{number}-{role}-{uuid.uuid4().hex[:8]}'
    if not re.fullmatch(r'[a-z0-9-]{1,128}', session):
        raise AutomationError('CAO session identity is invalid')
    if reconcile:
        return record_matching_terminal(root, prepared, session, terminal_lister, terminal_reader)
    prompt = (
        f"Act as the {role} for {prepared['issue']} in OpenSpec change {prepared['change']}. "
        f"Work only in the current task worktree. Follow the project specifications and tests. "
        f"Do not merge or change protected main. Issue title: {str(prepared.get('title', ''))[:200]}"
    )
    profile = 'developer' if role == 'implementer' else 'reviewer'
    provider = 'kimi_cli' if role == 'implementer' else 'codex'
    arguments = [
        'cao', 'launch', '--agents', profile, '--provider', provider,
        '--session-name', session, '--working-directory', prepared['worktree'],
        '--headless', '--async', prompt,
    ]
    try:
        runner(arguments)
    except AutomationUncertain as error:
        if error.session is None:
            error.session = session
        raise
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise AutomationUncertain('CAO launch outcome is uncertain; reconcile the exact session before retrying', session) from error
    try:
        return record_matching_terminal(root, prepared, session, terminal_lister, terminal_reader)
    except (AutomationError, OSError, ValueError) as error:
        raise AutomationUncertain('CAO terminal could not be verified; reconcile the exact session before retrying', session) from error


def launch_internal(root, prepared, runner=None, terminal_lister=None, terminal_reader=None, session=None, reconcile=False):
    root = pathlib.Path(root).resolve()
    with automation_lock(root):
        if prepared.get('state') != 'already-launched':
            existing = matching_runs(root, prepared, prepared.get('role'), pathlib.Path(prepared.get('worktree', '')))
            if existing:
                return {'state': 'already-launched', 'runId': existing[0]['runId']}
        return _launch_internal_unlocked(root, prepared, runner, terminal_lister, terminal_reader, session, reconcile)


def compose_launch(root, arguments):
    root = pathlib.Path(root).resolve()
    project = 'aicouncil-' + hashlib.sha256(str(root).encode()).hexdigest()[:12]
    compose = root / 'infra/ai-council/compose.yaml'
    command = [
        'docker', 'compose', '--project-name', project, '--file', str(compose),
        'exec', 'council', 'python3', 'tools/council_automation.py', '--root', '/workspace', *arguments,
    ]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=90)
        payload = json.loads(result.stdout)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        session = arguments[arguments.index('--session') + 1] if '--session' in arguments else None
        raise AutomationUncertain('Container launch outcome is uncertain; reconcile the exact session before retrying', session) from error
    if not isinstance(payload, dict) or payload.get('state') not in ('launched', 'already-launched'):
        session = arguments[arguments.index('--session') + 1] if '--session' in arguments else None
        raise AutomationUncertain('Container launch result is invalid; reconcile the exact session before retrying', session)
    return payload


def run_command(command, issue=None, root=None, change=None, host_runner=None, session=None, reconcile=False):
    root = pathlib.Path(root or pathlib.Path.cwd()).resolve()
    selected = select_next(root, change)
    if command == 'next':
        return selected
    if command not in ('implement', 'review'):
        raise AutomationError('Unknown automation command')
    parse_issue(issue, selected['issue'].rsplit('#', 1)[0])
    if issue != selected['issue']:
        raise AutomationError('Requested issue is not the current eligible published issue')
    role = 'implementer' if command == 'implement' else 'reviewer'
    prepared = prepare_worktree(root, selected, role)
    if prepared['state'] == 'already-launched':
        return prepared
    relative_worktree = pathlib.Path(prepared['worktree']).resolve().relative_to(root).as_posix()
    container_worktree = pathlib.PurePosixPath('/workspace') / relative_worktree
    supplied_session = session is not None
    session = session or f'council-m5-{selected["issue"].rsplit("#", 1)[1]}-{role}-{uuid.uuid4().hex[:8]}'
    arguments = [
        'launch-internal', '--role', role, '--issue', selected['issue'], '--change', selected['change'],
        '--key', selected['key'], '--title', selected['title'], '--worktree', str(container_worktree),
        '--revision', prepared['revision'], '--branch', prepared['branch'],
        '--base-revision', prepared['baseRevision'],
    ]
    arguments.extend(['--session', session])
    if reconcile:
        if not supplied_session:
            raise AutomationError('Reconciliation requires an exact --session')
        arguments.append('--reconcile')
    return (host_runner or compose_launch)(root, arguments)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    subparsers = parser.add_subparsers(dest='command', required=True)
    next_parser = subparsers.add_parser('next')
    next_parser.add_argument('--change')
    for name in ('implement', 'review'):
        command = subparsers.add_parser(name)
        command.add_argument('issue')
        command.add_argument('--change')
        command.add_argument('--session')
        command.add_argument('--reconcile', action='store_true')
    internal = subparsers.add_parser('launch-internal')
    internal.add_argument('--role', required=True)
    internal.add_argument('--issue', required=True)
    internal.add_argument('--change', required=True)
    internal.add_argument('--key', required=True)
    internal.add_argument('--title', required=True)
    internal.add_argument('--worktree', required=True)
    internal.add_argument('--revision', required=True)
    internal.add_argument('--branch', required=True)
    internal.add_argument('--base-revision', required=True)
    internal.add_argument('--session')
    internal.add_argument('--reconcile', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.command == 'launch-internal':
            prepared = {
                'state': 'prepared', 'role': args.role, 'issue': args.issue, 'change': args.change,
                'key': args.key, 'title': args.title, 'worktree': args.worktree,
                'revision': args.revision, 'branch': args.branch, 'baseRevision': args.base_revision,
            }
            result = launch_internal(args.root, prepared, session=args.session, reconcile=args.reconcile)
        else:
            result = run_command(
                args.command, getattr(args, 'issue', None), args.root,
                getattr(args, 'change', None), session=getattr(args, 'session', None),
                reconcile=getattr(args, 'reconcile', False),
            )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (AutomationError, OSError) as error:
        print(f'ERROR: {str(error)[:500]}', file=sys.stderr)
        if getattr(error, 'session', None):
            print(f'SESSION={error.session}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
