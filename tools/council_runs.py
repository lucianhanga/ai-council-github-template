import argparse
import datetime
import hashlib
import http.client
import json
import os
import pathlib
import re
import stat
import sys
import urllib.parse
import urllib.request

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_delivery import bounded_errors
from tools.council_github import atomic_write
from tools.council_workflow import safe_path


MAX_RECORD_BYTES = 64 * 1024
MAX_RECORDS = 200
MAX_TOTAL_RECORD_BYTES = 1024 * 1024
ROLES = {'discovery', 'architect', 'planner', 'reviewer', 'implementer'}
TERMINAL_ID = re.compile(r'^[a-f0-9]{8}$')
ISSUE = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[1-9][0-9]*$')
CHANGE = re.compile(r'^[a-z0-9][a-z0-9-]{0,127}$')
RECORD_FIELDS = {
    'schema', 'runId', 'repository', 'issue', 'change', 'terminalId',
    'sessionName', 'incarnation', 'role', 'provider', 'model', 'worktree',
    'firstSeenAt', 'lastSeenAt',
}


class RunRecordError(ValueError):
    pass


def timestamp(value):
    return value.astimezone(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def valid_time(value):
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.tzinfo is not None
    except ValueError:
        return False


def exact_run_id(session_name, incarnation):
    canonical = json.dumps([session_name, incarnation], separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def confined_worktree(root, value):
    if not isinstance(value, str) or not value:
        raise RunRecordError('worktree must be a nonempty path')
    path = pathlib.Path(value)
    if not path.is_absolute():
        raise RunRecordError('worktree must be an absolute path')
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError:
        raise RunRecordError('worktree must stay inside the current repository')
    return str(resolved)


def validate_record(record, root=None):
    if not isinstance(record, dict):
        raise RunRecordError('Run record must be an object')
    unknown = set(record) - RECORD_FIELDS
    if unknown:
        raise RunRecordError(f'Run record contains unknown fields: {", ".join(sorted(unknown))}')
    missing = RECORD_FIELDS - set(record)
    if missing:
        raise RunRecordError(f'Run record is missing fields: {", ".join(sorted(missing))}')
    if type(record['schema']) is not int or record['schema'] != 1:
        raise RunRecordError('Run record schema must be 1')
    for field in ('runId', 'repository', 'issue', 'change', 'terminalId', 'sessionName', 'incarnation', 'role', 'provider', 'model', 'worktree', 'firstSeenAt', 'lastSeenAt'):
        if not isinstance(record[field], str) or not record[field]:
            raise RunRecordError(f'{field} must be a nonempty string')
    if not TERMINAL_ID.fullmatch(record['terminalId']):
        raise RunRecordError('Invalid terminal ID')
    if not ISSUE.fullmatch(record['issue']):
        raise RunRecordError('Issue must use owner/name#number')
    if not CHANGE.fullmatch(record['change']):
        raise RunRecordError('Invalid OpenSpec change name')
    if record['role'] not in ROLES:
        raise RunRecordError('Invalid run role')
    if not valid_time(record['firstSeenAt']) or not valid_time(record['lastSeenAt']):
        raise RunRecordError('Run timestamps must be timezone-aware ISO-8601 values')
    first_seen = datetime.datetime.fromisoformat(record['firstSeenAt'].replace('Z', '+00:00'))
    last_seen = datetime.datetime.fromisoformat(record['lastSeenAt'].replace('Z', '+00:00'))
    if first_seen > last_seen:
        raise RunRecordError('firstSeenAt must not be after lastSeenAt')
    for field in ('issue', 'change', 'sessionName', 'incarnation', 'provider', 'model'):
        if len(record[field]) > 4096:
            raise RunRecordError(f'{field} exceeds its 4096-character limit')
    repository = pathlib.Path(record['repository'])
    if not repository.is_absolute():
        raise RunRecordError('repository must be an absolute path')
    if root is not None and repository.resolve() != pathlib.Path(root).resolve():
        raise RunRecordError('Run record belongs to another repository')
    confined_worktree(repository, record['worktree'])
    if record['runId'] != exact_run_id(record['sessionName'], record['incarnation']):
        raise RunRecordError('runId does not match session/incarnation')
    return record


def read_cao_token():
    if os.environ.get('CAO_AUTH_LOCAL_TOKEN'):
        return os.environ['CAO_AUTH_LOCAL_TOKEN']
    path = pathlib.Path.home() / '.cao-token'
    try:
        info = path.lstat()
        if path.is_symlink() or not stat.S_ISREG(info.st_mode):
            raise RunRecordError('CAO token must be a regular non-symlink file')
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise RunRecordError('CAO token file must be current-user-owned with mode 0600')
        token = path.read_text().strip()
        if not token:
            raise RunRecordError('CAO token file is empty')
        return token
    except OSError:
        raise RunRecordError('CAO token file is unavailable')


def read_current_terminal(terminal_id, transport, cao_url='http://127.0.0.1:9889'):
    if not TERMINAL_ID.fullmatch(terminal_id):
        raise RunRecordError('Invalid terminal ID')
    parsed = urllib.parse.urlparse(cao_url)
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', 'council'):
        raise RunRecordError('CAO reads require a loopback HTTP endpoint')
    request = urllib.request.Request(
        f'{cao_url}/terminals/{terminal_id}',
        headers={'Authorization': f'Bearer {read_cao_token()}', 'User-Agent': 'ai-council/1.0'},
    )
    return transport(request, 15, MAX_RECORD_BYTES)


def http_terminal_transport(request, timeout, max_bytes):
    parsed = urllib.parse.urlparse(request.full_url)
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', 'council'):
        raise RunRecordError('CAO reads require a loopback HTTP endpoint')
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=timeout)
    try:
        path = parsed.path or '/'
        if parsed.query:
            path += f'?{parsed.query}'
        headers = dict(request.header_items())
        if parsed.hostname == 'council':
            headers['Host'] = '127.0.0.1:9889'
        connection.request('GET', path, headers=headers)
        response = connection.getresponse()
        if 300 <= response.status < 400:
            raise RunRecordError('CAO redirects are refused')
        if response.status != 200:
            raise RunRecordError(f'CAO returned HTTP {response.status}')
        body = response.read(max_bytes + 1)
    except (OSError, http.client.HTTPException):
        raise RunRecordError('CAO terminal read failed')
    finally:
        connection.close()
    if len(body) > max_bytes:
        raise RunRecordError('CAO terminal response is too large')
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RunRecordError('CAO returned malformed terminal JSON')
    if not isinstance(payload, dict):
        raise RunRecordError('CAO terminal response must be an object')
    return payload


def record_path(root, run_id):
    return safe_path(root, f'.ai/council/runtime/runs/{run_id}.json')


def read_record(path):
    with path.open('rb') as source:
        body = source.read(MAX_RECORD_BYTES + 1)
    if len(body) > MAX_RECORD_BYTES:
        raise RunRecordError('Run record exceeds 64 KiB')
    try:
        record = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RunRecordError('Run record is malformed')
    return validate_record(record)


def write_record(root, record):
    root = pathlib.Path(root).resolve()
    validate_record(record, root)
    body = json.dumps(record, separators=(',', ':'), sort_keys=True).encode() + b'\n'
    if len(body) > MAX_RECORD_BYTES:
        raise RunRecordError('Run record exceeds 64 KiB')
    ignore = safe_path(root, '.ai/council/runtime/.gitignore')
    atomic_write(ignore, b'*\n')
    ignore.parent.chmod(0o700)
    path = record_path(root, record['runId'])
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    atomic_write(path, body)
    return record


def load_records(root):
    root = pathlib.Path(root).resolve()
    directory = safe_path(root, '.ai/council/runtime/runs')
    records = []
    errors = []
    seen = set()
    total_bytes = 0
    if not directory.exists():
        return {'schema': 1, 'runs': [], 'errors': []}
    if not directory.is_dir():
        raise RunRecordError('Run record directory is not a directory')
    for index, path in enumerate(sorted(directory.iterdir())):
        if path.suffix != '.json':
            continue
        if index >= MAX_RECORDS:
            errors.append(f'Run record directory exceeds the {MAX_RECORDS}-record limit')
            break
        try:
            size = path.stat().st_size
            if total_bytes + size > MAX_TOTAL_RECORD_BYTES:
                errors.append('Run records exceed the 1 MiB aggregate-read limit')
                break
            if path.is_symlink() or not path.is_file():
                raise RunRecordError('Run record must be a regular non-symlink file')
            record = validate_record(read_record(path), root)
            if path.name != f"{record['runId']}.json":
                raise RunRecordError('Run record filename does not match runId')
            if record['runId'] in seen:
                raise RunRecordError('Duplicate runId is not allowed')
            seen.add(record['runId'])
            records.append(record)
            total_bytes += size
        except (OSError, ValueError) as error:
            errors.extend(bounded_errors([f'{path.name}: {error}']))
    return {'schema': 1, 'runs': records, 'errors': errors[:8]}


def link_run(root, terminal_id, issue, change, role, expected_incarnation, transport=None, now=None):
    root = pathlib.Path(root).resolve()
    if not TERMINAL_ID.fullmatch(terminal_id):
        raise RunRecordError('Invalid terminal ID')
    if not ISSUE.fullmatch(issue):
        raise RunRecordError('Issue must use owner/name#number')
    if not CHANGE.fullmatch(change):
        raise RunRecordError('Invalid OpenSpec change name')
    if role not in ROLES:
        raise RunRecordError('Invalid run role')
    if not isinstance(expected_incarnation, str) or not expected_incarnation:
        raise RunRecordError('A nonempty expected incarnation is required')
    current = read_current_terminal(terminal_id, transport or http_terminal_transport)
    if current.get('id') != terminal_id:
        raise RunRecordError('CAO returned a different terminal identity')
    session_name = current.get('sessionName') or current.get('session_name')
    incarnation = current.get('session_incarnation_id')
    if not session_name or not incarnation:
        raise RunRecordError('Current CAO session/incarnation is unavailable')
    if incarnation != expected_incarnation:
        raise RunRecordError('Current CAO incarnation differs from the selected run')
    worktree = current.get('worktree') or current.get('working_directory') or str(root / '.cao/worktrees' / terminal_id)
    observed = timestamp(now or datetime.datetime.now(datetime.timezone.utc))
    run_id = exact_run_id(session_name, incarnation)
    record = {
        'schema': 1,
        'runId': run_id,
        'repository': str(root),
        'issue': issue,
        'change': change,
        'terminalId': terminal_id,
        'sessionName': session_name,
        'incarnation': incarnation,
        'role': role,
        'provider': str(current.get('provider') or 'unknown'),
        'model': str(current.get('model') or 'unknown'),
        'worktree': confined_worktree(root, worktree),
        'firstSeenAt': observed,
        'lastSeenAt': observed,
    }
    path = record_path(root, run_id)
    if path.exists():
        previous = validate_record(read_record(path), root)
        for field in RECORD_FIELDS - {'firstSeenAt', 'lastSeenAt'}:
            if previous[field] != record[field]:
                raise RunRecordError(f'{field} differs from the existing run; create a new run or explicitly reassign it')
        record['firstSeenAt'] = previous['firstSeenAt']
    return write_record(root, record)


def public_terminal(current):
    return {
        'terminalId': current.get('id'),
        'sessionName': current.get('sessionName') or current.get('session_name'),
        'incarnation': current.get('session_incarnation_id'),
        'provider': current.get('provider'),
        'model': current.get('model'),
        'worktree': current.get('worktree') or current.get('working_directory'),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    subparsers = parser.add_subparsers(dest='command', required=True)
    show = subparsers.add_parser('show')
    show.add_argument('--terminal', required=True)
    link = subparsers.add_parser('link')
    link.add_argument('--terminal', required=True)
    link.add_argument('--issue', required=True)
    link.add_argument('--change', required=True)
    link.add_argument('--role', choices=sorted(ROLES), required=True)
    link.add_argument('--incarnation', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'show':
            current = read_current_terminal(args.terminal, http_terminal_transport)
            print(json.dumps(public_terminal(current), indent=2))
            return 0
        record = link_run(
            pathlib.Path(args.root).resolve(), args.terminal, args.issue,
            args.change, args.role, args.incarnation,
        )
        print(json.dumps({'state': 'linked', 'runId': record['runId']}))
        return 0
    except (RunRecordError, OSError) as error:
        message = bounded_errors([str(error)])[0]
        print(f'ERROR: {message}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
