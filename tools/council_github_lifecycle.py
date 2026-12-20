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
from tools import council_github_app
from tools import council_publish
from tools import council_project_credentials
from tools import council_runs
from tools import council_host_jobs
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
GIT_SHA = re.compile(r'[a-f0-9]{40}')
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
    if details.st_uid != os.getuid():
        raise LifecycleError('Lifecycle runtime directory ownership is unsafe')
    path.chmod(0o700)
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


@contextlib.contextmanager
def ordered_lifecycle_locks(root, repository_name, key):
    with publication_lock_context(root):
        with lifecycle_locks(root, repository_name, key):
            yield


def verify_publication_handoff(root, repository_name, key, loader=None, publication_lock=None):
    repository_identity(repository_name)
    stable_key(key)
    loader = loader or council_automation.current_publication
    lock = publication_lock or contextlib.nullcontext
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
    elif isinstance(value, str) and (
            value.startswith(('ghp_', 'ghs_', 'ghu_', 'ghr_', 'github_pat_'))
            or 'PRIVATE KEY-----' in value or value.startswith('Bearer ')):
        raise LifecycleError('Lifecycle journal contains credential-shaped values')


def validate_accepted_evidence(record):
    accepted = record['accepted']
    publication = accepted.get('publication')
    if publication is not None:
        if set(publication) != {'revision', 'issue'} or not HEX64.fullmatch(publication['revision']):
            raise LifecycleError('Lifecycle publication evidence is invalid')
        issue = publication['issue']
        if set(issue) != {'number', 'id', 'nodeId', 'url', 'contentHash', 'milestoneNumber'}:
            raise LifecycleError('Lifecycle publication issue evidence is invalid')
    run = accepted.get('run')
    if run is not None and (
            set(run) != {'runId', 'worktree', 'branch', 'baseline'}
            or not RUN_ID.fullmatch(run['runId']) or not all(isinstance(run[field], str) and run[field] for field in ('worktree', 'branch', 'baseline'))):
        raise LifecycleError('Lifecycle run evidence is invalid')
    implementation = accepted.get('implementation')
    if implementation is not None and (
            set(implementation) != {'runId', 'commit', 'tree', 'changedPaths'}
            or not RUN_ID.fullmatch(implementation['runId'])
            or not GIT_SHA.fullmatch(implementation['commit']) or not GIT_SHA.fullmatch(implementation['tree'])
            or not isinstance(implementation['changedPaths'], list)
            or any(not isinstance(path, str) or not path for path in implementation['changedPaths'])):
        raise LifecycleError('Lifecycle implementation evidence is invalid')
    review = accepted.get('review')
    if review is not None:
        if set(review) != {'runId', 'role', 'commit', 'tree', 'quality'} or review['role'] != 'reviewer' or not RUN_ID.fullmatch(review['runId']):
            raise LifecycleError('Lifecycle review evidence is invalid')
        quality = review['quality']
        if (set(quality) != {'status', 'check', 'headSha'} or quality.get('status') != 'passed'
                or quality.get('check') != 'quality-gate' or quality.get('headSha') != review['commit']):
            raise LifecycleError('Lifecycle quality evidence is invalid')
    pr = accepted.get('pr')
    if pr is not None and (
            set(pr) != {'number', 'url', 'head', 'base'} or type(pr['number']) is not int or pr['number'] < 1
            or pr['url'] != f'https://github.com/{record["repository"]}/pull/{pr["number"]}'
            or not isinstance(pr['head'], str) or not GIT_SHA.fullmatch(pr['head']) or pr['base'] != 'main'):
        raise LifecycleError('Lifecycle PR evidence is invalid')
    merge = accepted.get('merge')
    if merge is not None and (
            set(merge) != {'commit', 'pr'} or not GIT_SHA.fullmatch(merge['commit'])
            or type(merge['pr']) is not int or merge['pr'] < 1):
        raise LifecycleError('Lifecycle merge evidence is invalid')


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
    validate_accepted_evidence(record)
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


def issue_credential(factory, repository_name, operation, key_root=None, journal_root=None):
    factory = factory or council_github_app.issue_credential
    credential = factory(repository_name, operation, key_root=key_root, journal_root=journal_root)
    if not isinstance(credential, dict) or not isinstance(credential.get('value'), str) or not credential['value']:
        raise LifecycleError('Issue credential is unavailable')
    return credential['value']


def issue_api(transport, method, path, payload, credential):
    try:
        result = council_github_app.call_api(transport, method, path, payload, credential)
    except council_github_app.AppNotFound as error:
        raise LifecycleConflict('Issue resource is unavailable') from error
    if not isinstance(result, (dict, list)):
        raise LifecycleError('Issue API response is malformed')
    return result


def read_issue(repository_name, number, credential, transport):
    result = issue_api(transport, 'GET', f'/repos/{repository_name}/issues/{number}', None, credential)
    if not isinstance(result, dict):
        raise LifecycleError('Issue response is malformed')
    try:
        identity = council_publish.issue_identity(result)
    except council_publish.PublicationError as error:
        raise LifecycleError('Issue identity is malformed') from error
    return result, identity


def accepted_issue_identity(record):
    return record['accepted'].get('issueLifecycle') or record['accepted']['publication']['issue']


def assert_issue_unchanged(expected, current):
    for field in ('number', 'id', 'nodeId', 'url', 'contentHash', 'milestoneNumber'):
        if expected.get(field) != current.get(field):
            raise LifecycleConflict('Issue identity or content changed outside the accepted lifecycle')


def issue_labels(issue):
    labels = issue.get('labels')
    if not isinstance(labels, list) or any(not isinstance(label, dict) or not isinstance(label.get('name'), str) for label in labels):
        raise LifecycleError('Issue labels are malformed')
    return {label['name'] for label in labels}


def validate_issue_mutation(operation, payload, before, response, current_identity):
    if not isinstance(response, dict):
        raise LifecycleError('Issue mutation response is malformed')
    _, identity = read_issue_from_payload(response)
    identity['state'] = response['state']
    for field in ('number', 'id', 'nodeId', 'url'):
        if identity[field] != current_identity[field]:
            raise LifecycleConflict('Issue mutation returned a different identity')
    if response.get('title') != before.get('title') or response.get('body') != before.get('body'):
        raise LifecycleConflict('Issue mutation changed unexpected content')
    if operation == 'issue-close' and identity['contentHash'] == current_identity['contentHash']:
        raise LifecycleConflict('Issue close was not accepted')
    if operation == 'issue-reopen' and identity['contentHash'] == current_identity['contentHash']:
        raise LifecycleConflict('Issue reopen was not accepted')
    if operation == 'issue-close' and response.get('state') != 'closed':
        raise LifecycleConflict('Issue close response state is invalid')
    if operation == 'issue-reopen' and response.get('state') != 'open':
        raise LifecycleConflict('Issue reopen response state is invalid')
    if operation == 'issue-labels' and issue_labels(response) != set(payload['labels']):
        raise LifecycleConflict('Issue label response differs from the approved labels')
    if operation == 'issue-milestone' and identity['milestoneNumber'] != payload['milestone']:
        raise LifecycleConflict('Issue milestone response differs from the approved milestone')
    return identity


def read_issue_from_payload(response):
    if not isinstance(response, dict):
        raise LifecycleError('Issue response is malformed')
    try:
        return response, council_publish.issue_identity(response)
    except council_publish.PublicationError as error:
        raise LifecycleError('Issue identity is malformed') from error


def comment_operation_id(repository_name, key, body):
    canonical = json.dumps({'repository': repository_name.lower(), 'stableKey': key, 'body': body}, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(canonical).hexdigest()


def marked_comment_body(repository_name, key, body):
    return f'{body}\n\n<!-- ai-council:lifecycle={comment_operation_id(repository_name, key, body)} -->'


def find_lifecycle_comment(repository_name, issue_number, operation_id, body, credential, transport):
    matches = []
    for page in range(1, 26):
        result = issue_api(transport, 'GET', f'/repos/{repository_name}/issues/{issue_number}/comments?per_page=100&page={page}', None, credential)
        if not isinstance(result, list):
            raise LifecycleError('Issue comments response is malformed')
        matches.extend(comment for comment in result if isinstance(comment, dict) and comment.get('body') == body)
        if len(result) < 100:
            break
    if len(matches) > 1:
        raise LifecycleConflict('Issue comment identity is ambiguous')
    return matches[0] if matches else None


def validate_comment(response, repository_name, issue_number, body):
    if (not isinstance(response, dict) or type(response.get('id')) is not int or response['id'] < 1
            or not isinstance(response.get('node_id'), str) or not response['node_id']
            or response.get('body') != body
            or response.get('html_url') != f'https://github.com/{repository_name}/issues/{issue_number}#issuecomment-{response["id"]}'):
        raise LifecycleError('Issue comment response is invalid')
    return {
        'id': response['id'], 'nodeId': response['node_id'], 'url': response['html_url'],
        'bodyHash': hashlib.sha256(body.encode()).hexdigest(),
    }


def accept_issue_result(root, record, identity, operation, comment=None, labels=None):
    record['accepted']['issueLifecycle'] = identity
    if labels is not None:
        record['accepted']['issueLabels'] = sorted(labels)
    if comment is not None:
        record['accepted']['comment'] = comment
    record['accepted']['lastOperation'] = operation
    record['updatedAt'] = utc_now()
    write_lifecycle_journal(root, record)
    result = {
        'action': 'issue-operation', 'operation': operation,
        'issue': identity['number'], 'state': identity.get('state', 'open'),
        'milestoneNumber': identity.get('milestoneNumber'),
    }
    if comment is not None:
        result['id'] = comment['id']
    return result


def execute_issue_operation(root, repository_name, key, operation, payload, configured_repository=None, key_root=None, journal_root=None, transport=None, handoff_loader=None, credential_factory=None):
    validate_operation(repository_name, operation, payload, configured_repository=configured_repository or repository_name)
    if operation not in ('issue-close', 'issue-reopen', 'issue-comment', 'issue-labels', 'issue-milestone'):
        raise LifecycleError('Lifecycle issue operation is invalid')
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        try:
            record = load_lifecycle_journal(root, repository_name, key)
            if record['publicationRevision'] != handoff['publicationRevision'] or record['accepted']['publication']['issue'] != handoff['issue']:
                raise LifecycleConflict('Lifecycle publication identity changed')
            if record['status'] in ('complete', 'awaiting-human-merge'):
                raise LifecycleConflict('Lifecycle issue operation is not available in its current state')
            if record['status'] in ('failed', 'uncertain', 'conflict'):
                raise LifecycleConflict('Lifecycle requires explicit recovery before another mutation')
        except LifecycleError as error:
            if 'unavailable' not in str(error):
                raise
            record = new_lifecycle_journal(handoff)
        if record['phase'] == 'planned':
            advance_lifecycle_journal(record, 'publication-verified')
            write_lifecycle_journal(root, record)
        number = handoff['issue']['number']
        read_value = issue_credential(credential_factory, repository_name, 'issue-read', key_root, journal_root)
        before, current_identity = read_issue(repository_name, number, read_value, transport)
        assert_issue_unchanged(accepted_issue_identity(record), current_identity)
        if 'issueLabels' in record['accepted'] and set(record['accepted']['issueLabels']) != issue_labels(before):
            raise LifecycleConflict('Issue labels changed outside the accepted lifecycle')
        if operation == 'issue-close' and before['state'] == 'closed':
            return accept_issue_result(root, record, current_identity, operation, labels=issue_labels(before))
        if operation == 'issue-reopen' and before['state'] == 'open':
            raise LifecycleConflict('Issue reopen requires a closed issue')
        if operation == 'issue-close' and before['state'] != 'open':
            raise LifecycleConflict('Issue close requires an open issue')
        if operation == 'issue-reopen' and before['state'] != 'closed':
            raise LifecycleConflict('Issue reopen requires a closed issue')
        if operation in ('issue-labels', 'issue-milestone') and before['state'] != 'open':
            raise LifecycleConflict('Issue operation requires an open issue')
        if operation == 'issue-comment':
            marked_body = marked_comment_body(repository_name, key, payload['body'])
            existing = find_lifecycle_comment(repository_name, number, comment_operation_id(repository_name, key, payload['body']), marked_body, read_value, transport)
            if existing is not None:
                comment = validate_comment(existing, repository_name, number, marked_body)
                return accept_issue_result(root, record, current_identity, operation, comment, labels=issue_labels(before))
        write_value = issue_credential(credential_factory, repository_name, 'issue-write', key_root, journal_root)
        if operation == 'issue-comment':
            method, path, mutation = 'POST', f'/repos/{repository_name}/issues/{number}/comments', {'body': marked_body}
        else:
            method, path = 'PATCH', f'/repos/{repository_name}/issues/{number}'
            if operation in ('issue-close', 'issue-reopen'):
                mutation = {'state': 'closed' if operation == 'issue-close' else 'open'}
            elif operation == 'issue-labels':
                mutation = {'labels': payload['labels']}
            else:
                mutation = {'milestone': payload['milestone']}
        try:
            response = issue_api(transport, method, path, mutation, write_value)
            if operation == 'issue-comment':
                comment = validate_comment(response, repository_name, number, marked_body)
                return accept_issue_result(root, record, current_identity, operation, comment, labels=issue_labels(before))
            identity = validate_issue_mutation(operation, payload, before, response, current_identity)
            return accept_issue_result(root, record, identity, operation, labels=issue_labels(response))
        except (council_github_app.AppError, LifecycleError, LifecycleConflict) as error:
            try:
                if operation == 'issue-comment':
                    existing = find_lifecycle_comment(repository_name, number, comment_operation_id(repository_name, key, payload['body']), marked_body, read_value, transport)
                    if existing is None:
                        raise LifecycleUncertain('Issue comment outcome is uncertain')
                    comment = validate_comment(existing, repository_name, number, marked_body)
                    return accept_issue_result(root, record, current_identity, operation, comment, labels=issue_labels(before))
                after, _ = read_issue(repository_name, number, read_value, transport)
                identity = validate_issue_mutation(operation, payload, before, after, current_identity)
                return accept_issue_result(root, record, identity, operation, labels=issue_labels(after))
            except (council_github_app.AppError, LifecycleError, LifecycleConflict, LifecycleUncertain) as reconciliation_error:
                record_lifecycle_error(record, 'uncertain', 'transport-uncertain')
                write_lifecycle_journal(root, record)
                raise LifecycleUncertain('Issue operation outcome is uncertain') from reconciliation_error


PROJECT_MEMBERSHIP_QUERY = '''query CouncilProjectMembership($projectId: ID!, $after: String) {
  node(id: $projectId) { ... on ProjectV2 { items(first: 100, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { id content { __typename ... on Issue { id } } }
  } } }
}'''
PROJECT_FIELD_QUERY = '''query CouncilProjectField($fieldId: ID!) {
  node(id: $fieldId) {
    ... on ProjectV2SingleSelectField { id options { id name } }
    ... on ProjectV2IterationField { id configuration { iterations { id title } } }
  }
}'''
PROJECT_ITEM_QUERY = '''query CouncilProjectItem($itemId: ID!) {
  node(id: $itemId) { ... on ProjectV2Item { id fieldValues(first: 50) { nodes {
    ... on ProjectV2ItemFieldSingleSelectValue { singleSelectOptionId: optionId field { ... on ProjectV2FieldCommon { id } } }
    ... on ProjectV2ItemFieldIterationValue { iterationId field { ... on ProjectV2FieldCommon { id } } }
    ... on ProjectV2ItemFieldNumberValue { number field { ... on ProjectV2FieldCommon { id } } }
    ... on ProjectV2ItemFieldTextValue { text field { ... on ProjectV2FieldCommon { id } } }
  } } } }
}'''
PROJECT_INSERT_MUTATION = '''mutation CouncilProjectInsert($projectId: ID!, $contentId: ID!) {
  addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) { item { id } }
}'''
PROJECT_FIELD_MUTATION = '''mutation CouncilProjectFieldUpdate($projectId: ID!, $itemId: ID!, $fieldId: ID!, $value: ProjectV2FieldValue!) {
  updateProjectV2ItemFieldValue(input: {projectId: $projectId, itemId: $itemId, fieldId: $fieldId, value: $value}) { projectV2Item { id } }
}'''


def project_credential_value(loader, role, config):
    try:
        credential = (loader or council_project_credentials.load)(role, config)
    except council_project_credentials.ProjectCredentialError as error:
        raise LifecycleError('Project credential is unavailable') from error
    if not isinstance(credential, dict) or not isinstance(credential.get('value'), str) or not credential['value']:
        raise LifecycleError('Project credential is invalid')
    return credential['value']


def project_membership(project_id, node_id, credential, transport):
    after = None
    for _ in range(25):
        variables = {'projectId': project_id}
        if after is not None:
            variables['after'] = after
        response = council_project_credentials.graphql('project-read', PROJECT_MEMBERSHIP_QUERY, variables, credential, transport)
        items = ((response.get('data') or {}).get('node') or {}).get('items')
        if not isinstance(items, dict) or not isinstance(items.get('nodes'), list):
            raise LifecycleError('Project membership response is malformed')
        for item in items['nodes']:
            if not isinstance(item, dict):
                raise LifecycleError('Project item response is malformed')
            content = item.get('content')
            if isinstance(content, dict) and content.get('id') == node_id and isinstance(item.get('id'), str):
                return item['id']
        page_info = items.get('pageInfo') or {}
        if not page_info.get('hasNextPage'):
            return None
        cursor = page_info.get('endCursor')
        if not cursor or cursor == after:
            raise LifecycleError('Project membership cursor is invalid')
        after = cursor
    raise LifecycleError('Project membership exceeds its page bound')


def project_field_value(config, field, value, credential, transport):
    fields = config.get('fields')
    if field not in ('status', 'iteration', 'priority', 'estimate') or not isinstance(fields, dict) or not isinstance(fields.get(field), dict):
        raise LifecycleError('Lifecycle Project field is invalid')
    field_id = fields[field].get('id')
    if not isinstance(field_id, str) or not field_id:
        raise LifecycleError('Lifecycle Project field identity is invalid')
    if field == 'estimate':
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise LifecycleError('Lifecycle estimate must be numeric')
        return field_id, {'number': value}
    response = council_project_credentials.graphql('project-read', PROJECT_FIELD_QUERY, {'fieldId': field_id}, credential, transport)
    remote = (response.get('data') or {}).get('node')
    if not isinstance(remote, dict) or remote.get('id') != field_id:
        raise LifecycleConflict('Project field configuration changed')
    if field in ('status', 'priority'):
        options = remote.get('options')
        if not isinstance(options, list) or not any(isinstance(option, dict) and option.get('id') == value for option in options):
            raise LifecycleConflict('Project option configuration changed')
        return field_id, {'singleSelectOptionId': value}
    iterations = (remote.get('configuration') or {}).get('iterations')
    if not isinstance(iterations, list) or not any(isinstance(iteration, dict) and iteration.get('id') == value for iteration in iterations):
        raise LifecycleConflict('Project iteration configuration changed')
    return field_id, {'iterationId': value}


def current_project_field(item_id, field_id, credential, transport):
    response = council_project_credentials.graphql('project-read', PROJECT_ITEM_QUERY, {'itemId': item_id}, credential, transport)
    node = (response.get('data') or {}).get('node')
    if not isinstance(node, dict) or node.get('id') != item_id or not isinstance(node.get('fieldValues'), dict):
        raise LifecycleError('Project item field response is malformed')
    values = node['fieldValues'].get('nodes')
    if not isinstance(values, list):
        raise LifecycleError('Project item field values are malformed')
    result = []
    for value in values:
        if not isinstance(value, dict) or (value.get('field') or {}).get('id') != field_id:
            continue
        for key in ('singleSelectOptionId', 'iterationId', 'number', 'text'):
            if key in value:
                result.append({key: value[key]})
    return result


def accept_project_result(root, record, item_id, operation, field=None, value=None, dependency=None):
    if record['phase'] == 'publication-verified':
        advance_lifecycle_journal(record, 'project-verified')
    record['accepted']['projectItem'] = item_id
    record['accepted']['lastOperation'] = operation
    if field is not None:
        fields = record['accepted'].setdefault('projectFields', {})
        fields[field] = value
    if dependency is not None:
        record['accepted']['dependency'] = dependency
    record['updatedAt'] = utc_now()
    write_lifecycle_journal(root, record)
    result = {'action': 'project-operation', 'operation': operation, 'itemId': item_id}
    if dependency is not None:
        result['blockedBy'] = dependency['blockedBy']
    return result


def execute_project_operation(root, repository_name, key, operation, payload, config, transport=None, handoff_loader=None, project_credential_loader=None, issue_credential_factory=None, issue_transport=None):
    validate_operation(repository_name, operation, payload, configured_repository=config['repository'])
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        try:
            record = load_lifecycle_journal(root, repository_name, key)
            if record['publicationRevision'] != handoff['publicationRevision'] or record['accepted']['publication']['issue'] != handoff['issue']:
                raise LifecycleConflict('Lifecycle publication identity changed')
            if record['status'] in ('complete', 'awaiting-human-merge', 'failed', 'uncertain', 'conflict'):
                raise LifecycleConflict('Lifecycle requires explicit recovery before another Project mutation')
        except LifecycleError as error:
            if 'unavailable' not in str(error):
                raise
            record = new_lifecycle_journal(handoff)
        if record['phase'] == 'planned':
            advance_lifecycle_journal(record, 'publication-verified')
            write_lifecycle_journal(root, record)
        node_id = handoff['issue']['nodeId']
        if operation in ('project-insert', 'project-dependency') and payload['issue'] != handoff['issue']['number']:
            raise LifecycleConflict('Lifecycle issue identity differs from the publication')
        if operation == 'project-dependency':
            project_read = project_credential_value(project_credential_loader, 'project-read', config)
            if project_membership(config['project']['id'], node_id, project_read, transport) is None:
                raise LifecycleConflict('Project item must be inserted before dependency mutation')
            plan, publication = handoff_loader(root, repository_name)
            accepted_ids = {identity['id'] for identity in publication.get('items', {}).values()}
            if payload['blockedBy'] not in accepted_ids:
                raise LifecycleConflict('Dependency target is not an accepted repository issue')
            blocker_number = next(identity['number'] for identity in publication['items'].values() if identity['id'] == payload['blockedBy'])
            read_value = issue_credential(issue_credential_factory, repository_name, 'issue-read')
            _, blocker_identity = read_issue(repository_name, blocker_number, read_value, issue_transport)
            if blocker_identity['id'] != payload['blockedBy']:
                raise LifecycleConflict('Dependency target identity changed')
            blockers = issue_api(issue_transport, 'GET', f'/repos/{repository_name}/issues/{handoff["issue"]["number"]}/dependencies/blocked_by?per_page=100&page=1', None, read_value)
            if not isinstance(blockers, list):
                raise LifecycleError('Issue dependency response is malformed')
            if any(isinstance(blocker, dict) and blocker.get('id') == payload['blockedBy'] for blocker in blockers):
                dependency = {'issue': handoff['issue']['number'], 'blockedBy': payload['blockedBy']}
                return accept_project_result(root, record, record['accepted'].get('projectItem', 'dependency-only'), operation, dependency=dependency)
            write_value = issue_credential(issue_credential_factory, repository_name, 'issue-write')
            try:
                response = issue_api(issue_transport, 'POST', f'/repos/{repository_name}/issues/{handoff["issue"]["number"]}/dependencies/blocked_by', {'issue_id': payload['blockedBy']}, write_value)
            except council_github_app.AppError:
                reconciled = issue_api(issue_transport, 'GET', f'/repos/{repository_name}/issues/{handoff["issue"]["number"]}/dependencies/blocked_by?per_page=100&page=1', None, read_value)
                if not any(isinstance(blocker, dict) and blocker.get('id') == payload['blockedBy'] for blocker in reconciled):
                    record_lifecycle_error(record, 'uncertain', 'transport-uncertain')
                    write_lifecycle_journal(root, record)
                    raise LifecycleUncertain('Issue dependency outcome is uncertain')
                response = {'id': payload['blockedBy']}
            if not isinstance(response, dict) or response.get('id') != payload['blockedBy']:
                raise LifecycleConflict('Issue dependency response identity is invalid')
            dependency = {'issue': handoff['issue']['number'], 'blockedBy': payload['blockedBy']}
            return accept_project_result(root, record, record['accepted'].get('projectItem', 'dependency-only'), operation, dependency=dependency)
        read_value = project_credential_value(project_credential_loader, 'project-read', config)
        project_id = config['project']['id']
        existing = project_membership(project_id, node_id, read_value, transport)
        if operation == 'project-insert':
            if existing is not None:
                return accept_project_result(root, record, existing, operation)
            write_value = project_credential_value(project_credential_loader, 'project-write', config)
            try:
                response = council_project_credentials.graphql('project-write', PROJECT_INSERT_MUTATION, {
                    'projectId': project_id, 'contentId': node_id,
                }, write_value, transport)
            except council_project_credentials.ProjectCredentialError:
                existing = project_membership(project_id, node_id, read_value, transport)
                if existing is None:
                    record_lifecycle_error(record, 'uncertain', 'transport-uncertain')
                    write_lifecycle_journal(root, record)
                    raise LifecycleUncertain('Project insertion outcome is uncertain')
                return accept_project_result(root, record, existing, operation)
            item = ((response.get('data') or {}).get('addProjectV2ItemById') or {}).get('item') or {}
            if not isinstance(item.get('id'), str) or not item['id']:
                raise LifecycleError('Project insertion response is invalid')
            return accept_project_result(root, record, item['id'], operation)
        if operation == 'project-field':
            if existing is None:
                raise LifecycleConflict('Project item must be inserted before field mutation')
            if payload['item'] != existing:
                raise LifecycleConflict('Lifecycle Project item identity differs from the accepted membership')
            field_id, value = project_field_value(config, payload['field'], payload['value'], read_value, transport)
            current = current_project_field(existing, field_id, read_value, transport)
            accepted = (record['accepted'].get('projectFields') or {}).get(payload['field'])
            if accepted is not None and accepted != current:
                raise LifecycleConflict('Project field changed outside the accepted lifecycle')
            if accepted is None and current:
                raise LifecycleConflict('Project field was set outside the accepted lifecycle')
            if current == [value]:
                return accept_project_result(root, record, existing, operation, payload['field'], value)
            write_value = project_credential_value(project_credential_loader, 'project-write', config)
            record['accepted']['pendingProjectField'] = {'itemId': existing, 'field': payload['field'], 'value': [value]}
            write_lifecycle_journal(root, record)
            try:
                response = council_project_credentials.graphql('project-write', PROJECT_FIELD_MUTATION, {
                    'projectId': project_id, 'itemId': existing, 'fieldId': field_id, 'value': value,
                }, write_value, transport)
            except council_project_credentials.ProjectCredentialError:
                current = current_project_field(existing, field_id, read_value, transport)
                if current != [value]:
                    record_lifecycle_error(record, 'uncertain', 'transport-uncertain')
                    write_lifecycle_journal(root, record)
                    raise LifecycleUncertain('Project field outcome is uncertain')
                record['accepted'].pop('pendingProjectField', None)
                return accept_project_result(root, record, existing, operation, payload['field'], [value])
            item = ((response.get('data') or {}).get('updateProjectV2ItemFieldValue') or {}).get('projectV2Item') or {}
            if item.get('id') != existing:
                raise LifecycleConflict('Project field response returned a different item')
            record['accepted'].pop('pendingProjectField', None)
            return accept_project_result(root, record, existing, operation, payload['field'], [value])
        raise LifecycleError('Lifecycle Project operation is invalid')


def lifecycle_git(path, *arguments):
    try:
        return council_automation.git_output(pathlib.Path(path), *arguments)
    except ValueError as error:
        raise LifecycleError('Lifecycle Git operation failed') from error


def lifecycle_run_record(root, run_id, loader=None, role='implementer'):
    loader = loader or council_automation.load_automation_records
    matches = [record for record in loader(root) if record.get('runId') == run_id and record.get('role') == role]
    if len(matches) != 1:
        raise LifecycleConflict(f'Exactly one {role} run is required')
    try:
        return council_runs.validate_record(matches[0], root)
    except council_runs.RunRecordError as error:
        raise LifecycleConflict(f'{role} run record is invalid') from error


def lifecycle_record(root, repository_name, key, handoff):
    try:
        record = load_lifecycle_journal(root, repository_name, key)
        if record['publicationRevision'] != handoff['publicationRevision'] or record['accepted']['publication']['issue'] != handoff['issue']:
            raise LifecycleConflict('Lifecycle publication identity changed')
        if record['status'] in ('complete', 'failed', 'uncertain', 'conflict'):
            raise LifecycleConflict('Lifecycle requires explicit recovery before another mutation')
        return record
    except LifecycleError as error:
        if 'unavailable' not in str(error):
            raise
        return new_lifecycle_journal(handoff)


def link_implementation_run(root, repository_name, key, run_id, run_loader=None, handoff_loader=None):
    validate_operation(repository_name, 'commit', {'runId': run_id})
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        record = lifecycle_record(root, repository_name, key, handoff)
        if record['phase'] != 'project-verified':
            raise LifecycleConflict('Lifecycle must be Project-verified before linking an implementer run')
        run = lifecycle_run_record(root, run_id, run_loader)
        if run.get('issue') != f'{repository_name}#{handoff["issue"]["number"]}':
            raise LifecycleConflict('Implementer run issue differs from the publication')
        change = run.get('change')
        if not isinstance(change, str) or not STABLE_KEY.fullmatch(change):
            raise LifecycleError('Implementer run change is invalid')
        expected_branch = f'council/{handoff["issue"]["number"]}-{change}-implement'
        worktree = pathlib.Path(run.get('worktree', ''))
        confined = root.resolve() / '.cao/worktrees'
        try:
            worktree.resolve().relative_to(confined)
            worktree.relative_to(root)
        except ValueError as error:
            raise LifecycleError('Implementer worktree is outside its confined root') from error
        if worktree.is_symlink() or not worktree.is_dir() or (worktree / '.git').is_symlink() or not (worktree / '.git').exists():
            raise LifecycleError('Implementer worktree is invalid')
        council_automation.repair_worktree(root, worktree)
        if lifecycle_git(worktree, 'branch', '--show-current') != expected_branch:
            raise LifecycleConflict('Implementer worktree branch differs from the run')
        if lifecycle_git(worktree, 'status', '--porcelain'):
            raise LifecycleConflict('Implementer baseline contains unrelated pre-existing changes')
        baseline = lifecycle_git(worktree, 'rev-parse', 'HEAD')
        accepted = {
            'run': {
                'runId': run_id, 'worktree': str(worktree),
                'branch': expected_branch, 'baseline': baseline,
            },
        }
        advance_lifecycle_journal(record, 'run-linked', accepted)
        write_lifecycle_journal(root, record)
        return accepted['run']


def commit_implementation(root, repository_name, key, run_id, message, handoff_loader=None):
    validate_operation(repository_name, 'commit', {'runId': run_id})
    if not isinstance(message, str) or not message.strip() or len(message) > 200 or any(ord(character) < 32 for character in message):
        raise LifecycleError('Lifecycle commit message is invalid')
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        record = lifecycle_record(root, repository_name, key, handoff)
        if record['phase'] not in ('run-linked', 'implementation-committed', 'review-approved'):
            raise LifecycleConflict('Lifecycle requires an exact run link before commit')
        run = record['accepted']['run']
        if run['runId'] != run_id:
            raise LifecycleConflict('Lifecycle run identity differs')
        baseline = run['baseline'] if record['phase'] == 'run-linked' else record['accepted']['implementation']['commit']
        worktree = pathlib.Path(run['worktree'])
        if lifecycle_git(worktree, 'branch', '--show-current') != run['branch']:
            raise LifecycleConflict('Implementation worktree no longer matches its accepted baseline')
        head = lifecycle_git(worktree, 'rev-parse', 'HEAD')
        if record['phase'] == 'implementation-committed' and head == record['accepted']['implementation']['commit']:
            implementation = record['accepted']['implementation']
            return {'commit': implementation['commit'], 'tree': implementation['tree'], 'changedPaths': implementation['changedPaths'], 'phase': record['phase']}
        if record['phase'] == 'run-linked' and head != baseline:
            if lifecycle_git(worktree, 'rev-parse', 'HEAD^') != baseline or lifecycle_git(worktree, 'log', '-1', '--format=%s') != message:
                raise LifecycleConflict('Interrupted implementation commit cannot be reconciled')
            tree = lifecycle_git(worktree, 'rev-parse', 'HEAD^{tree}')
            paths = lifecycle_git(worktree, 'diff', '--name-only', baseline, 'HEAD').splitlines()
            accepted = {'implementation': {'runId': run_id, 'commit': head, 'tree': tree, 'changedPaths': paths}}
            advance_lifecycle_journal(record, 'implementation-committed', accepted)
            write_lifecycle_journal(root, record)
            return {'commit': head, 'tree': tree, 'changedPaths': paths, 'phase': record['phase']}
        if head != baseline:
            raise LifecycleConflict('Implementation worktree no longer matches its accepted baseline')
        changed = set(lifecycle_git(worktree, 'diff', '--name-only').splitlines())
        changed.update(lifecycle_git(worktree, 'diff', '--cached', '--name-only').splitlines())
        changed.update(lifecycle_git(worktree, 'ls-files', '--others', '--exclude-standard').splitlines())
        changed.discard('')
        paths = sorted(changed)
        if not paths:
            raise LifecycleConflict('Implementation has no changes to commit')
        for relative in paths:
            try:
                path = safe_path(worktree, relative)
            except ValueError as error:
                raise LifecycleError('Implementation path is unsafe') from error
            if path.is_symlink():
                raise LifecycleError('Implementation contains a symlinked path')
        lifecycle_git(worktree, 'add', '--', *paths)
        lifecycle_git(worktree, '-c', 'user.name=AI Council', '-c', 'user.email=ai-council@localhost', 'commit', '-m', message)
        commit = lifecycle_git(worktree, 'rev-parse', 'HEAD')
        tree = lifecycle_git(worktree, 'rev-parse', 'HEAD^{tree}')
        accepted = {
            'implementation': {
                'runId': run_id, 'commit': commit, 'tree': tree, 'changedPaths': paths,
            },
        }
        if record['phase'] == 'review-approved':
            record['phase'] = 'implementation-committed'
            record['status'] = 'running'
            record['accepted']['implementation'] = accepted['implementation']
        advance_lifecycle_journal(record, 'implementation-committed', accepted)
        write_lifecycle_journal(root, record)
        return {'commit': commit, 'tree': tree, 'changedPaths': paths, 'phase': record['phase']}


def push_implementation(root, repository_name, key, run_id, credential_factory=None, transport=None, handoff_loader=None):
    validate_operation(repository_name, 'push', {'runId': run_id})
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        record = lifecycle_record(root, repository_name, key, handoff)
        if record['phase'] != 'review-approved':
            raise LifecycleConflict('Lifecycle requires exact independent review before push')
        implementation = record['accepted']['implementation']
        if implementation['runId'] != run_id:
            raise LifecycleConflict('Lifecycle implementation identity differs')
        worktree = pathlib.Path(record['accepted']['run']['worktree'])
        branch = record['accepted']['run']['branch']
        if lifecycle_git(worktree, 'branch', '--show-current') != branch or lifecycle_git(worktree, 'rev-parse', 'HEAD') != implementation['commit']:
            raise LifecycleConflict('Implementation head changed after review')
        credential = issue_credential(credential_factory, repository_name, 'pr-write')
        try:
            council_github_app.push_activation_branch(worktree, repository_name, branch, implementation['commit'], {'value': credential}, transport)
        except council_github_app.AppError as error:
            raise LifecycleError('Implementation push could not be verified') from error
        advance_lifecycle_journal(record, 'pushed', {'push': {'branch': branch, 'head': implementation['commit']}})
        write_lifecycle_journal(root, record)
        return {'branch': branch, 'head': implementation['commit'], 'phase': record['phase']}


def approve_implementation_review(root, repository_name, key, run_id, review, run_loader=None, handoff_loader=None):
    validate_operation(repository_name, 'pr-create', {'runId': run_id})
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        record = lifecycle_record(root, repository_name, key, handoff)
        if record['phase'] != 'implementation-committed':
            raise LifecycleConflict('Lifecycle requires an implementation commit before review')
        implementation = record['accepted']['implementation']
        reviewer_run = lifecycle_run_record(root, review.get('runId'), run_loader, role='reviewer')
        if (reviewer_run['issue'] != f'{repository_name}#{handoff["issue"]["number"]}'
                or reviewer_run['worktree'] == record['accepted']['run']['worktree']):
            raise LifecycleConflict('Independent reviewer run identity is invalid')
        quality = review.get('quality') if isinstance(review, dict) else None
        if (not isinstance(review, dict) or set(review) != {'runId', 'role', 'commit', 'tree', 'quality'}
                or review['role'] != 'reviewer' or not RUN_ID.fullmatch(review['runId'])
                or review['runId'] == run_id
                or review['commit'] != implementation['commit'] or review['tree'] != implementation['tree']
                or not isinstance(quality, dict) or quality.get('status') != 'passed'
                or quality.get('check') != 'quality-gate' or quality.get('headSha') != implementation['commit']):
            raise LifecycleConflict('Independent review evidence is invalid or stale')
        if record['accepted'].get('review') and record['accepted']['review'] != review:
            record['accepted']['review'] = review
        advance_lifecycle_journal(record, 'review-approved', {'review': review})
        write_lifecycle_journal(root, record)
        return {'status': 'review-approved', 'commit': implementation['commit'], 'tree': implementation['tree']}


def pr_markers(run_id):
    return {
        'title': f'AI Council implementation [run:{run_id}]',
        'body': 'Implementation evidence',
    }


def validate_lifecycle_pr(pr, run_id, branch, commit):
    markers = pr_markers(run_id)
    if (not isinstance(pr, dict) or type(pr.get('number')) is not int or pr['number'] < 1
            or pr.get('title') != markers['title'] or pr.get('body') != markers['body']
            or not isinstance(pr.get('html_url'), str)
            or (pr.get('head') or {}).get('ref') != branch
            or (pr.get('head') or {}).get('sha') != commit
            or (pr.get('base') or {}).get('ref') != 'main'):
        raise LifecycleConflict('PR identity differs from the implementation')
    return pr


def accept_pr(root, record, pr, run_id):
    advance_lifecycle_journal(record, 'pr-created', {'pr': {
        'number': pr['number'], 'url': pr['html_url'],
        'head': pr['head']['sha'], 'base': pr['base']['ref'],
    }})
    advance_lifecycle_journal(record, 'awaiting-human-merge')
    write_lifecycle_journal(root, record)
    return {'status': 'awaiting-human-merge', 'pr': {
        'number': pr['number'], 'url': pr['html_url'], 'state': 'OPEN', 'headSha': pr['head']['sha'],
    }}


def create_or_reconcile_pr(root, repository_name, key, run_id, credential_factory=None, transport=None, handoff_loader=None, check_runner=None):
    validate_operation(repository_name, 'pr-create', {'runId': run_id})
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        record = lifecycle_record(root, repository_name, key, handoff)
        if record['phase'] not in ('pushed', 'pr-created', 'awaiting-human-merge'):
            raise LifecycleConflict('Lifecycle requires a reviewed pushed implementation before PR creation')
        implementation = record['accepted']['implementation']
        if implementation['runId'] != run_id:
            raise LifecycleConflict('Lifecycle implementation identity differs')
        branch = record['accepted']['run']['branch']
        check_runner = check_runner or council_host_jobs.check_green
        if record['phase'] in ('pr-created', 'awaiting-human-merge'):
            accepted = record['accepted']['pr']
            read_value = issue_credential(credential_factory, repository_name, 'pr-read')
            current = issue_api(transport, 'GET', f'/repos/{repository_name}/pulls/{accepted["number"]}', None, read_value)
            current = validate_lifecycle_pr(current, run_id, branch, implementation['commit'])
            if current.get('state') != 'open':
                raise LifecycleConflict('Implementation PR is closed or merged and cannot be replaced implicitly')
            try:
                check_runner(root, current['number'], implementation['commit'])
            except council_host_jobs.HostJobError as error:
                raise LifecycleError('Required PR checks are not green') from error
            return {'status': 'awaiting-human-merge', 'pr': {
                'number': current['number'], 'url': current['html_url'], 'state': 'OPEN', 'headSha': current['head']['sha'],
            }}
        markers = pr_markers(run_id)
        owner = repository_name.split('/', 1)[0]
        read_value = issue_credential(credential_factory, repository_name, 'pr-read')
        query = f'head={owner}:{branch}&base=main&state=all'
        pulls = issue_api(transport, 'GET', f'/repos/{repository_name}/pulls?{query}', None, read_value)
        if not isinstance(pulls, list):
            raise LifecycleError('PR list response is malformed')
        matches = [pr for pr in pulls if isinstance(pr, dict) and pr.get('title') == markers['title']]
        if len(matches) > 1:
            raise LifecycleConflict('Multiple implementation PRs match the run')
        if matches:
            pr = validate_lifecycle_pr(matches[0], run_id, branch, implementation['commit'])
            if pr.get('state') == 'open':
                return accept_pr(root, record, pr, run_id)
            raise LifecycleConflict('Implementation PR is closed or merged and cannot be replaced implicitly')
        write_value = issue_credential(credential_factory, repository_name, 'pr-write')
        try:
            created = issue_api(transport, 'POST', f'/repos/{repository_name}/pulls', {
                **markers, 'head': branch, 'base': 'main',
            }, write_value)
        except council_github_app.AppError:
            pulls = issue_api(transport, 'GET', f'/repos/{repository_name}/pulls?{query}', None, read_value)
            matches = [pr for pr in pulls if isinstance(pr, dict) and pr.get('title') == markers['title']]
            if len(matches) != 1:
                record_lifecycle_error(record, 'uncertain', 'transport-uncertain')
                write_lifecycle_journal(root, record)
                raise LifecycleUncertain('PR creation outcome is uncertain')
            created = matches[0]
        pr = validate_lifecycle_pr(created, run_id, branch, implementation['commit'])
        if pr.get('state') != 'open':
            raise LifecycleConflict('Created PR is not open')
        try:
            check_runner(root, pr['number'], implementation['commit'])
        except council_host_jobs.HostJobError as error:
            raise LifecycleError('Required PR checks are not green') from error
        return accept_pr(root, record, pr, run_id)


def pr_status(root, repository_name, key, run_id, credential_factory=None, transport=None, handoff_loader=None):
    validate_operation(repository_name, 'pr-status', {'runId': run_id})
    with ordered_lifecycle_locks(root, repository_name, key):
        handoff = verify_publication_handoff(root, repository_name, key, loader=handoff_loader)
        record = lifecycle_record(root, repository_name, key, handoff)
        if record['phase'] not in ('pr-created', 'awaiting-human-merge'):
            raise LifecycleConflict('Lifecycle PR has not been created')
        implementation = record['accepted']['implementation']
        branch = record['accepted']['run']['branch']
        accepted = record['accepted']['pr']
        read_value = issue_credential(credential_factory, repository_name, 'pr-read')
        pr = issue_api(transport, 'GET', f'/repos/{repository_name}/pulls/{accepted["number"]}', None, read_value)
        pr = validate_lifecycle_pr(pr, run_id, branch, implementation['commit'])
        if pr.get('state') == 'open':
            return {'status': 'awaiting-human-merge', 'pr': {'number': pr['number'], 'url': pr['html_url'], 'state': 'OPEN'}}
        merge_commit = pr.get('merge_commit_sha')
        if pr.get('merged_at') and merge_commit is None:
            try:
                merge_commit = council_github_app.merged_commit_graphql(
                    repository_name, pr['number'], implementation['commit'], pr['merged_at'], transport, read_value,
                )
            except council_github_app.AppError as error:
                raise LifecycleConflict('PR is closed without a verified merge commit') from error
        if not pr.get('merged_at') or not isinstance(merge_commit, str) or not re.fullmatch(r'[a-f0-9]{40}', merge_commit):
            raise LifecycleConflict('PR is closed without a verified merge commit')
        if record['phase'] == 'pr-created':
            advance_lifecycle_journal(record, 'awaiting-human-merge')
        advance_lifecycle_journal(record, 'complete', {'merge': {'commit': merge_commit, 'pr': pr['number']}})
        write_lifecycle_journal(root, record)
        return {'status': 'complete', 'mergeCommit': merge_commit, 'pr': {'number': pr['number'], 'url': pr['html_url'], 'state': 'MERGED'}}


def merge_implementation():
    raise LifecycleError('Lifecycle merges require an explicit human decision; no delegated merge route exists')


def assert_no_active_lifecycle(root):
    directory = safe_path(root, '.ai/council/runtime/lifecycle')
    if not directory.exists():
        return
    for path in directory.glob('*.json'):
        try:
            record = json.loads(path.read_text())
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise LifecycleConflict('Lifecycle journal is unavailable') from error
        if not isinstance(record, dict) or not isinstance(record.get('repository'), str) or not isinstance(record.get('stableKey'), str):
            raise LifecycleConflict('Lifecycle journal identity is invalid')
        load_lifecycle_journal(root, record['repository'], record['stableKey'])
        if record['status'] != 'complete':
            raise LifecycleConflict('An active lifecycle attempt blocks later publication revisions')
