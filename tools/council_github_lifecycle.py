import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import pathlib
import re
import stat

from tools import council_automation
from tools.council_github import atomic_write
from tools.council_publish import publication_lock as publication_lock_context
from tools.council_workflow import safe_path


PHASES = (
    'planned', 'publication-verified', 'project-verified', 'run-linked',
    'implementation-committed', 'review-approved', 'pushed', 'pr-created',
    'awaiting-human-merge', 'complete',
)
STATUSES = {'running', 'awaiting-human-merge', 'complete', 'failed', 'uncertain', 'conflict'}
ERROR_CODES = {
    'invalid-operation', 'publication-conflict', 'credential-unavailable',
    'remote-conflict', 'transport-uncertain', 'journal-invalid',
}
OPERATION_FIELDS = {
    'issue-close': {'issue'},
    'issue-reopen': {'issue'},
    'issue-comment': {'issue', 'body'},
    'issue-labels': {'issue', 'labels'},
    'issue-milestone': {'issue', 'milestone'},
    'project-insert': {'issue'},
    'project-field': {'item', 'field', 'value'},
    'project-dependency': {'issue', 'blockedBy'},
    'commit': {'runId'},
    'push': {'runId'},
    'pr-create': {'runId'},
    'pr-status': {'runId'},
}
REPOSITORY = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+')
STABLE_KEY = re.compile(r'[A-Za-z0-9._-]{1,100}')
RUN_ID = re.compile(r'[a-f0-9]{64}')
HEX64 = re.compile(r'[a-f0-9]{64}')
MAX_JOURNAL_BYTES = 64 * 1024
MAX_TRANSITIONS = 100
FORBIDDEN_JOURNAL_FRAGMENTS = ('token', 'secret', 'password', 'privatekey', 'credential', 'authorization')
FORBIDDEN_SCOPE_KEYS = {'route', 'credential', 'token', 'secret', 'authorization', 'permission', 'worktree', 'merge'}


class LifecycleError(ValueError):
    pass


class LifecycleConflict(LifecycleError):
    pass


class LifecycleUncertain(LifecycleError):
    pass


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def repository_identity(value):
    if not isinstance(value, str) or not REPOSITORY.fullmatch(value):
        raise LifecycleError('Lifecycle repository identity is invalid')
    return value


def stable_key(value):
    if not isinstance(value, str) or not STABLE_KEY.fullmatch(value):
        raise LifecycleError('Lifecycle stable key is invalid')
    return value


def validate_operation(repository_name, operation, payload, configured_repository=None):
    repository_identity(repository_name)
    if configured_repository is not None and repository_name != repository_identity(configured_repository):
        raise LifecycleError('Lifecycle operation repository differs from the configured repository')
    if operation not in OPERATION_FIELDS or not isinstance(payload, dict):
        raise LifecycleError('Lifecycle operation is invalid')
    if set(payload) != OPERATION_FIELDS[operation] or FORBIDDEN_SCOPE_KEYS.intersection(payload):
        raise LifecycleError('Lifecycle operation scope is invalid')
    if operation.startswith('issue-') or operation == 'project-dependency':
        for field in ('issue', 'blockedBy'):
            if field in payload and (type(payload[field]) is not int or payload[field] < 1):
                raise LifecycleError('Lifecycle issue identity is invalid')
    if operation == 'issue-comment' and (not isinstance(payload['body'], str) or not payload['body'] or len(payload['body']) > 65536):
        raise LifecycleError('Lifecycle comment is invalid')
    if operation == 'issue-labels' and (
            not isinstance(payload['labels'], list) or not payload['labels'] or len(payload['labels']) > 100
            or any(not isinstance(label, str) or not label or len(label) > 50 for label in payload['labels'])):
        raise LifecycleError('Lifecycle labels are invalid')
    if operation == 'issue-milestone' and payload['milestone'] is not None and (
            type(payload['milestone']) is not int or payload['milestone'] < 1):
        raise LifecycleError('Lifecycle milestone is invalid')
    if operation == 'project-field':
        if (not isinstance(payload['item'], str) or not payload['item']
                or not isinstance(payload['field'], str) or not payload['field']
                or not isinstance(payload['value'], (str, int, float, type(None)))):
            raise LifecycleError('Lifecycle Project field is invalid')
    if operation in ('commit', 'push', 'pr-create', 'pr-status') and not RUN_ID.fullmatch(payload['runId']):
        raise LifecycleError('Lifecycle run identity is invalid')


def lifecycle_key(repository_name, key):
    canonical = json.dumps({'repository': repository_identity(repository_name).lower(), 'stableKey': stable_key(key)}, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(canonical).hexdigest()


def lifecycle_journal_path(root, repository_name, key):
    try:
        return safe_path(root, f'.ai/council/runtime/lifecycle/{lifecycle_key(repository_name, key)}.json')
    except ValueError as error:
        raise LifecycleError('Lifecycle journal path is unsafe') from error


def secure_directory(path):
    path = pathlib.Path(path)
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise LifecycleError('Lifecycle runtime directory is unsafe')
    details = path.stat()
    if details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o700:
        raise LifecycleError('Lifecycle runtime directory permissions are unsafe')
    return path


@contextlib.contextmanager
def lifecycle_locks(root, repository_name, key):
    directory = secure_directory(safe_path(root, '.ai/council/runtime/lifecycle/locks'))
    identities = (
        'repository-' + hashlib.sha256(repository_identity(repository_name).lower().encode()).hexdigest(),
        'item-' + lifecycle_key(repository_name, key),
    )
    descriptors = []
    try:
        for identity in sorted(identities):
            path = directory / f'{identity}.lock'
            if path.is_symlink():
                raise LifecycleError('Lifecycle lock must not be a symlink')
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            details = os.fstat(descriptor)
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid():
                os.close(descriptor)
                raise LifecycleError('Lifecycle lock ownership or type is invalid')
            os.fchmod(descriptor, 0o600)
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            descriptors.append(descriptor)
        yield
    finally:
        for descriptor in reversed(descriptors):
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)


def verify_publication_handoff(root, repository_name, key, loader=None, publication_lock=None):
    repository_identity(repository_name)
    stable_key(key)
    loader = loader or council_automation.current_publication
    lock = publication_lock or publication_lock_context
    with lock(root):
        plan, journal = loader(root, repository_name)
    if (not isinstance(plan, dict) or not isinstance(journal, dict)
            or not isinstance(plan.get('revision'), str) or not HEX64.fullmatch(plan['revision'])
            or journal.get('status') != 'complete' or journal.get('revision') != plan['revision']):
        raise LifecycleConflict('A complete publication is required for the exact approved revision')
    items = journal.get('items')
    if not isinstance(items, dict) or key not in items or not isinstance(items[key], dict):
        raise LifecycleConflict('Published plan item is unavailable')
    identity = items[key]
    required = {'number', 'id', 'nodeId', 'url', 'contentHash', 'milestoneNumber'}
    if (set(identity) != required
            or type(identity['number']) is not int or identity['number'] < 1
            or type(identity['id']) is not int or identity['id'] < 1
            or not isinstance(identity['nodeId'], str) or not identity['nodeId']
            or not isinstance(identity['url'], str) or identity['url'] != f'https://github.com/{repository_name}/issues/{identity["number"]}'
            or not isinstance(identity['contentHash'], str) or not HEX64.fullmatch(identity['contentHash'])
            or identity['milestoneNumber'] is not None and (type(identity['milestoneNumber']) is not int or identity['milestoneNumber'] < 1)):
        raise LifecycleConflict('Published issue identity is invalid')
    return {
        'repository': repository_name,
        'stableKey': key,
        'publicationRevision': plan['revision'],
        'issue': dict(identity),
        'publicationStatus': journal['status'],
    }


def new_lifecycle_journal(handoff):
    required = {'repository', 'stableKey', 'publicationRevision', 'issue', 'publicationStatus'}
    if not isinstance(handoff, dict) or set(handoff) != required or handoff['publicationStatus'] != 'complete':
        raise LifecycleError('Lifecycle publication handoff is invalid')
    repository_identity(handoff['repository'])
    stable_key(handoff['stableKey'])
    if not isinstance(handoff['publicationRevision'], str) or not HEX64.fullmatch(handoff['publicationRevision']):
        raise LifecycleError('Lifecycle publication revision is invalid')
    observed = utc_now()
    return {
        'schema': 1,
        'repository': handoff['repository'],
        'stableKey': handoff['stableKey'],
        'publicationRevision': handoff['publicationRevision'],
        'issue': dict(handoff['issue']),
        'phase': 'planned',
        'status': 'running',
        'accepted': {'publication': {'revision': handoff['publicationRevision'], 'issue': dict(handoff['issue'])}},
        'transitions': [],
        'error': None,
        'createdAt': observed,
        'updatedAt': observed,
    }


def assert_secret_free(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise LifecycleError('Lifecycle journal keys are invalid')
            normalized = key.lower().replace('_', '').replace('-', '')
            if any(fragment in normalized for fragment in FORBIDDEN_JOURNAL_FRAGMENTS):
                raise LifecycleError('Lifecycle journal contains forbidden credential fields')
            assert_secret_free(child)
    elif isinstance(value, list):
        for child in value:
            assert_secret_free(child)


def validate_lifecycle_journal(record):
    required = {
        'schema', 'repository', 'stableKey', 'publicationRevision', 'issue', 'phase',
        'status', 'accepted', 'transitions', 'error', 'createdAt', 'updatedAt',
    }
    if not isinstance(record, dict) or set(record) != required or record['schema'] != 1:
        raise LifecycleError('Lifecycle journal schema is invalid')
    repository_identity(record['repository'])
    stable_key(record['stableKey'])
    if (not isinstance(record['publicationRevision'], str) or not HEX64.fullmatch(record['publicationRevision'])
            or record['phase'] not in PHASES or record['status'] not in STATUSES
            or not isinstance(record['accepted'], dict) or not isinstance(record['transitions'], list)
            or len(record['transitions']) > MAX_TRANSITIONS
            or record['error'] is not None and record['error'] not in ERROR_CODES
            or not isinstance(record['createdAt'], str) or not isinstance(record['updatedAt'], str)):
        raise LifecycleError('Lifecycle journal content is invalid')
    if record['phase'] == 'complete' and record['status'] != 'complete':
        raise LifecycleError('Lifecycle completion state is invalid')
    if record['phase'] == 'awaiting-human-merge' and record['status'] != 'awaiting-human-merge':
        raise LifecycleError('Lifecycle human-merge state is invalid')
    if record['phase'] not in ('complete', 'awaiting-human-merge') and record['status'] in ('complete', 'awaiting-human-merge'):
        raise LifecycleError('Lifecycle phase and status conflict')
    assert_secret_free(record)
    return record


def advance_lifecycle_journal(record, phase, accepted=None, now=None):
    validate_lifecycle_journal(record)
    current = PHASES.index(record['phase'])
    target = PHASES.index(phase) if phase in PHASES else -1
    if target < current or target > current + 1:
        raise LifecycleConflict('Lifecycle transition is out of order')
    accepted = accepted or {}
    if not isinstance(accepted, dict):
        raise LifecycleError('Lifecycle accepted evidence is invalid')
    for key, value in accepted.items():
        if key in record['accepted'] and record['accepted'][key] != value:
            raise LifecycleConflict('Lifecycle accepted identity conflicts with the journal')
    record['accepted'].update(accepted)
    if target == current + 1:
        record['phase'] = phase
        record['transitions'].append({'from': PHASES[current], 'to': phase, 'at': now or utc_now()})
    if phase == 'complete':
        record['status'] = 'complete'
    elif phase == 'awaiting-human-merge':
        record['status'] = 'awaiting-human-merge'
    else:
        record['status'] = 'running'
    record['error'] = None
    record['updatedAt'] = now or utc_now()
    validate_lifecycle_journal(record)
    return record


def record_lifecycle_error(record, status, code):
    if status not in ('failed', 'uncertain', 'conflict') or code not in ERROR_CODES:
        raise LifecycleError('Lifecycle error classification is invalid')
    record['status'] = status
    record['error'] = code
    record['updatedAt'] = utc_now()
    return record


def recover_lifecycle_journal(record):
    validate_lifecycle_journal(record)
    if record['status'] not in ('failed', 'uncertain', 'conflict'):
        raise LifecycleError('Lifecycle journal does not require recovery')
    record['status'] = 'running'
    record['error'] = None
    record['updatedAt'] = utc_now()
    return record


def write_lifecycle_journal(root, record):
    if len(record.get('transitions', [])) > MAX_TRANSITIONS:
        record['transitions'] = record['transitions'][-MAX_TRANSITIONS:]
    validate_lifecycle_journal(record)
    body = json.dumps(record, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode() + b'\n'
    if len(body) > MAX_JOURNAL_BYTES:
        raise LifecycleError('Lifecycle journal exceeds its size bound')
    path = lifecycle_journal_path(root, record['repository'], record['stableKey'])
    secure_directory(path.parent)
    atomic_write(path, body)
    return path


def load_lifecycle_journal(root, repository_name, key):
    path = lifecycle_journal_path(root, repository_name, key)
    if path.is_symlink() or not path.is_file():
        raise LifecycleError('Lifecycle journal is unavailable')
    details = path.stat()
    if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
        raise LifecycleError('Lifecycle journal permissions are unsafe')
    with path.open('rb') as source:
        body = source.read(MAX_JOURNAL_BYTES + 1)
    if len(body) > MAX_JOURNAL_BYTES:
        raise LifecycleError('Lifecycle journal exceeds its size bound')
    try:
        record = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LifecycleError('Lifecycle journal is malformed') from error
    if not isinstance(record, dict) or record.get('repository') != repository_name or record.get('stableKey') != key:
        raise LifecycleError('Lifecycle journal identity is invalid')
    return validate_lifecycle_journal(record)
