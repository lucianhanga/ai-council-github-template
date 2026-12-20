#!/usr/bin/env python3
"""Publish an approved local plan through an explicit host-only command."""
import argparse
import contextlib
import datetime
import fcntl
import functools
import hashlib
import hmac
import http.client
import json
import os
import pathlib
import re
import stat
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools import council_github_app
from tools import council_project_credentials
from tools.council_github import atomic_write, read_token as read_token_file_value
from tools.council_planning import KEY, load_plan, preview_from_plan, preview_plan
from tools.council_delivery import load_delivery_config
from tools.council_runs import timestamp
from tools.council_workflow import safe_path


API_HOST = 'api.github.com'
API_VERSION = '2026-03-10'
MAX_BODY = 64 * 1024
MAX_RESPONSE = 1024 * 1024
MAX_PAGES = 25
MARKER = re.compile(r'<!-- ai-council:key=([A-Z][A-Z0-9]{0,15}-[0-9]{3}) -->')
REPOSITORY = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
PROJECT_MUTATION = '''mutation CouncilPublish($projectId: ID!, $contentId: ID!) {
  addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) { item { id } }
}'''
PROJECT_MEMBERSHIP_QUERY = '''query CouncilProjectMembership($projectId: ID!, $after: String) {
  node(id: $projectId) { ... on ProjectV2 { items(first: 100, after: $after) {
    pageInfo { hasNextPage endCursor } nodes { content { __typename ... on Issue { id } } }
  } } }
}'''


class PublicationError(ValueError):
    pass


class PublicationConflict(PublicationError):
    pass


class PublicationUncertain(PublicationError):
    pass


def utc_now():
    return timestamp(datetime.datetime.now(datetime.timezone.utc))


def read_write_token(path=None):
    path = pathlib.Path(path or os.environ.get('AI_COUNCIL_GITHUB_WRITE_TOKEN_FILE') or (pathlib.Path.home() / '.config/ai-council/github-write-token'))
    try:
        info = path.lstat()
        if path.is_symlink() or not stat.S_ISREG(info.st_mode):
            raise PublicationError('Write token must be a regular non-symlink file')
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise PublicationError('Write token file must be current-user-owned with mode 0600')
        token = path.read_text().strip()
        if not token:
            raise PublicationError('Write token file is empty')
        return token
    except OSError:
        raise PublicationError('Write token file is unavailable')


def app_operation_credential(repository, operation, app_config=None, repository_only=False):
    try:
        expected_app, expected_installation = council_github_app.configured_app_identity({'app': app_config})
        options = {'repository_only': True} if repository_only else {}
        credential = council_github_app.issue_credential(
            repository, operation,
            expected_app=expected_app, expected_installation=expected_installation, **options,
        )
    except council_github_app.AppError as error:
        raise PublicationError(f'GitHub App {operation} credential is unavailable') from error
    if not isinstance(credential, dict) or not isinstance(credential.get('value'), str) or not credential['value']:
        raise PublicationError(f'GitHub App {operation} credential is invalid')
    return credential['value']


def ensure_distinct_credentials(read_value, write_value, read_path=None, write_path=None):
    if read_path is not None and write_path is not None and pathlib.Path(read_path).resolve() == pathlib.Path(write_path).resolve():
        raise PublicationError('Read and write credential files must be separate')
    if hmac.compare_digest(read_value.encode(), write_value.encode()):
        raise PublicationError('Read and write credentials must be distinct')


def http_transport(method, path, payload, token):
    if not isinstance(path, str) or not path.startswith('/') or path.startswith('//'):
        raise PublicationError('Only fixed GitHub API paths are allowed')
    body = None if payload is None else json.dumps(payload, separators=(',', ':')).encode()
    if body is not None and len(body) > MAX_BODY:
        raise PublicationError('GitHub request body is too large')
    connection = http.client.HTTPSConnection(API_HOST, timeout=15)
    try:
        connection.request(method, path, body=body, headers={
            'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': API_VERSION, 'User-Agent': 'ai-council/1.0',
            'Content-Type': 'application/json',
        })
        response = connection.getresponse()
        if 300 <= response.status < 400:
            raise PublicationError('GitHub redirects are refused')
        content = response.read(MAX_RESPONSE + 1)
        if len(content) > MAX_RESPONSE:
            raise PublicationError('GitHub response is too large')
        try:
            decoded = json.loads(content) if content else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise PublicationError('GitHub returned malformed JSON')
        return response.status, decoded
    except (OSError, http.client.HTTPException) as error:
        raise PublicationError('GitHub request failed') from error
    finally:
        connection.close()


def api_request(method, path, payload, token):
    if not isinstance(path, str) or not path.startswith('/') or path.startswith('//'):
        raise PublicationError('Only fixed GitHub API paths are allowed')
    status, payload = http_transport(method, path, payload, token)
    if status not in (200, 201):
        raise PublicationError(f'GitHub returned HTTP {status}')
    return payload


def issue_body(item):
    return f"{item['description']}\n\n<!-- ai-council:key={item['key']} -->"


def milestone_body(milestone):
    return f"{milestone['description']}\n\n<!-- ai-council:key={milestone['key']} -->"


def milestone_payload(milestone):
    return {
        'title': milestone['title'], 'description': milestone_body(milestone),
        'state': 'open', 'due_on': f"{milestone['dueOn']}T00:00:00Z" if milestone['dueOn'] else None,
    }


def remote_due_date(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise PublicationError('Remote milestone due date is invalid')
    try:
        parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise PublicationError('Remote milestone due date is invalid')
    if parsed.tzinfo is None:
        raise PublicationError('Remote milestone due date must be timezone-aware')
    return parsed.astimezone(datetime.timezone.utc).date().isoformat()


def publication_path(root):
    return safe_path(root, '.ai/council/runtime/publication.json')


def write_journal(root, journal):
    body = json.dumps(journal, separators=(',', ':'), sort_keys=True).encode() + b'\n'
    if len(body) > MAX_BODY:
        raise PublicationError('Publication journal is too large')
    ignore = safe_path(root, '.ai/council/runtime/.gitignore')
    atomic_write(ignore, b'*\n')
    path = publication_path(root)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    atomic_write(path, body)
    return journal


def new_journal(repository, revision, previous_revision=None):
    return {
        'schema': 2, 'repository': repository, 'revision': revision, 'status': 'in-progress',
        'items': {}, 'milestones': {}, 'completedOperations': [], 'error': None, 'previousRevision': previous_revision,
        'startedAt': utc_now(), 'updatedAt': utc_now(),
    }


def validate_journal(journal, repository):
    required = {'schema', 'repository', 'revision', 'status', 'items', 'milestones', 'completedOperations', 'error', 'previousRevision', 'startedAt', 'updatedAt'}
    if not isinstance(journal, dict) or set(journal) != required or journal['schema'] != 2:
        raise PublicationError('Publication journal schema is invalid')
    if not isinstance(journal['revision'], str) or not isinstance(journal['completedOperations'], list):
        raise PublicationError('Publication journal revision or operations are invalid')
    if journal['repository'] != repository or not re.fullmatch(r'[a-f0-9]{64}', journal['revision']):
        raise PublicationError('Publication journal repository or revision is invalid')
    if journal['status'] not in ('in-progress', 'complete', 'uncertain', 'conflict'):
        raise PublicationError('Publication journal status is invalid')
    if not isinstance(journal['items'], dict) or not isinstance(journal['milestones'], dict) or not isinstance(journal['completedOperations'], list):
        raise PublicationError('Publication journal content is invalid')
    if any(not isinstance(value, str) for value in journal['completedOperations']):
        raise PublicationError('Publication journal operations are invalid')
    if len(set(journal['completedOperations'])) != len(journal['completedOperations']):
        raise PublicationError('Publication journal operations are invalid')
    for key, identity in journal['items'].items():
        if not KEY.fullmatch(key) or not isinstance(identity, dict) or set(identity) != {'number', 'id', 'nodeId', 'url', 'contentHash', 'milestoneNumber'}:
            raise PublicationError('Publication journal item identity is invalid')
        if type(identity['number']) is not int or type(identity['id']) is not int or not isinstance(identity['contentHash'], str) or not re.fullmatch(r'[a-f0-9]{64}', identity['contentHash']):
            raise PublicationError('Publication journal item identity is invalid')
        if identity['milestoneNumber'] is not None and (type(identity['milestoneNumber']) is not int or identity['milestoneNumber'] < 1):
            raise PublicationError('Publication journal milestone assignment is invalid')
    for key, identity in journal['milestones'].items():
        if not KEY.fullmatch(key) or not isinstance(identity, dict) or set(identity) != {'number', 'id', 'url', 'contentHash'}:
            raise PublicationError('Publication journal milestone identity is invalid')
        if type(identity['number']) is not int or type(identity['id']) is not int or not isinstance(identity['contentHash'], str) or not re.fullmatch(r'[a-f0-9]{64}', identity['contentHash']):
            raise PublicationError('Publication journal milestone identity is invalid')
    return journal


def normalize_journal(journal):
    if isinstance(journal, dict) and journal.get('schema') == 1:
        journal['schema'] = 2
        journal.setdefault('milestones', {})
        if isinstance(journal.get('items'), dict):
            for identity in journal['items'].values():
                if isinstance(identity, dict):
                    identity.setdefault('milestoneNumber', None)
    return journal


def load_journal(root, repository, revision):
    path = publication_path(root)
    if not path.exists():
        return new_journal(repository, revision), None
    if path.is_symlink() or not path.is_file():
        raise PublicationError('Publication journal must be a regular non-symlink file')
    with path.open('rb') as source:
        body = source.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise PublicationError('Publication journal is too large')
    try:
        journal = normalize_journal(json.loads(body))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PublicationError('Publication journal is malformed')
    validate_journal(journal, repository)
    if journal['revision'] == revision:
        previous_revision = journal['previousRevision']
        if previous_revision is None:
            return journal, None
        if not isinstance(previous_revision, str) or not re.fullmatch(r'[a-f0-9]{64}', previous_revision):
            raise PublicationError('Publication journal previous revision is invalid')
        history = safe_path(root, f'.ai/council/runtime/publication-history/{previous_revision}.json')
        if history.is_symlink() or not history.is_file():
            raise PublicationError('Archived publication journal required for retry is unavailable')
        try:
            previous = normalize_journal(json.loads(history.read_bytes()))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise PublicationError('Archived publication journal is unreadable')
        validate_journal(previous, repository)
        if previous['revision'] != previous_revision:
            raise PublicationError('Archived publication journal identity is invalid')
        return journal, previous
    previous_revision = journal['revision']
    history = safe_path(root, f'.ai/council/runtime/publication-history/{previous_revision}.json')
    if history.exists() and history.read_bytes() != body:
        raise PublicationConflict('Publication history already contains different bytes for the prior revision')
    atomic_write(history, body)
    return new_journal(repository, revision, previous_revision), journal


def record_operation(journal, operation):
    if operation not in journal['completedOperations']:
        journal['completedOperations'].append(operation)
    journal['updatedAt'] = utc_now()
    return journal


def issue_identity(issue):
    if not isinstance(issue, dict):
        raise PublicationError('Remote issue identity is malformed')
    for field in ('id', 'number'):
        if type(issue.get(field)) is not int or issue[field] < 1:
            raise PublicationError('Remote issue integer identity is invalid')
    for field in ('node_id', 'title', 'state', 'html_url'):
        if not isinstance(issue.get(field), str) or not issue[field]:
            raise PublicationError('Remote issue identity is incomplete')
    if issue.get('body') is not None and not isinstance(issue['body'], str):
        raise PublicationError('Remote issue body is invalid')
    milestone = issue.get('milestone')
    if milestone is None:
        milestone_number = None
    elif isinstance(milestone, dict) and type(milestone.get('number')) is int and milestone['number'] > 0:
        milestone_number = milestone['number']
    else:
        raise PublicationError('Remote issue milestone identity is invalid')
    content_hash = hashlib.sha256(json.dumps(
        [issue['title'], issue.get('body') or '', issue['state']],
        separators=(',', ':'), ensure_ascii=True,
    ).encode()).hexdigest()
    return {
        'number': issue['number'], 'id': issue['id'], 'nodeId': issue['node_id'],
        'url': issue['html_url'], 'contentHash': content_hash, 'milestoneNumber': milestone_number,
    }


def validate_created_issue(issue, item, milestone_number):
    if not isinstance(issue, dict):
        raise PublicationError('Created issue response must be an object')
    if issue.get('title') != item['title'] or (issue.get('body') or '') != issue_body(item) or issue.get('state') != 'open':
        raise PublicationConflict(f"Created issue {item['key']} did not match the approved content")
    identity = issue_identity(issue)
    if identity['milestoneNumber'] != milestone_number:
        raise PublicationConflict(f"Created issue {item['key']} did not match the approved milestone")
    return identity


def milestone_identity(milestone):
    if not isinstance(milestone, dict):
        raise PublicationError('Remote milestone identity is malformed')
    for field in ('id', 'number'):
        if type(milestone.get(field)) is not int or milestone[field] < 1:
            raise PublicationError('Remote milestone integer identity is invalid')
    for field in ('title', 'state', 'html_url'):
        if not isinstance(milestone.get(field), str) or not milestone[field]:
            raise PublicationError('Remote milestone identity is incomplete')
    description = milestone.get('description')
    if description is not None and not isinstance(description, str):
        raise PublicationError('Remote milestone description is invalid')
    due_date = remote_due_date(milestone.get('due_on'))
    content_hash = hashlib.sha256(json.dumps(
        [milestone['title'], milestone.get('description') or '', due_date, milestone['state']],
        separators=(',', ':'), ensure_ascii=True,
    ).encode()).hexdigest()
    return {
        'number': milestone['number'], 'id': milestone['id'],
        'url': milestone['html_url'], 'contentHash': content_hash,
    }


def validate_created_milestone(milestone, planned):
    if not isinstance(milestone, dict):
        raise PublicationError('Created milestone response must be an object')
    expected = milestone_payload(planned)
    if milestone.get('title') != expected['title'] or (milestone.get('description') or '') != expected['description'] or milestone.get('state') != 'open':
        raise PublicationConflict(f"Created milestone {planned['key']} did not match the approved content")
    if remote_due_date(milestone.get('due_on')) != planned['dueOn']:
        raise PublicationConflict(f"Created milestone {planned['key']} did not match the approved due date")
    return milestone_identity(milestone)


def read_remote_milestones(repository, read_value, transport):
    milestones = []
    for page in range(1, MAX_PAGES + 1):
        path = f'/repos/{repository}/milestones?state=all&per_page=100&page={page}'
        batch = api_request('GET', path, None, read_value) if transport is None else transport_api(transport, 'GET', path, None, read_value)
        if not isinstance(batch, list):
            raise PublicationError('Repository milestone page is malformed')
        milestones.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise PublicationError('Repository milestone pagination exceeds its bound')
    return milestones


def reconcile_milestones(planned, remote, previous=None):
    mapping = {}
    updates = {}
    previous_milestones = previous['milestones'] if previous and previous['status'] == 'complete' else {}
    for milestone in planned:
        matches = []
        for candidate in remote:
            if not isinstance(candidate, dict):
                raise PublicationError('Remote milestone is malformed')
            description = candidate.get('description')
            if description is not None and not isinstance(description, str):
                raise PublicationError('Remote milestone description is invalid')
            description = description or ''
            found = MARKER.findall(description)
            if len(found) > 1:
                raise PublicationConflict('Remote milestone has ambiguous stable keys')
            if found and found[0] == milestone['key']:
                matches.append(candidate)
        if len(matches) > 1:
            raise PublicationConflict(f"Multiple remote milestones match {milestone['key']}")
        if not matches:
            continue
        candidate = matches[0]
        identity = milestone_identity(candidate)
        previous_identity = previous_milestones.get(milestone['key'])
        if previous_identity and any(identity[field] != previous_identity[field] for field in ('number', 'id')):
            raise PublicationConflict(f"Remote identity changed for milestone {milestone['key']}")
        expected = milestone_payload(milestone)
        exact = (
            candidate.get('title') == expected['title']
            and (candidate.get('description') or '') == expected['description']
            and candidate.get('state') == 'open'
            and remote_due_date(candidate.get('due_on')) == milestone['dueOn']
        )
        if exact:
            mapping[milestone['key']] = identity
        elif previous_milestones.get(milestone['key'], {}).get('contentHash') == identity['contentHash'] and candidate.get('state') == 'open':
            updates[milestone['key']] = identity
        else:
            raise PublicationConflict(f"Remote milestone {milestone['key']} was edited or closed; reconcile manually")
    return mapping, updates


def read_remote_issues(repository, read_value, transport):
    if not REPOSITORY.fullmatch(repository):
        raise PublicationError('Repository must use owner/name')
    issues = []
    for page in range(1, MAX_PAGES + 1):
        path = f'/repos/{repository}/issues?state=all&per_page=100&page={page}'
        batch = api_request('GET', path, None, read_value) if transport is None else transport_api(transport, 'GET', path, None, read_value)
        if not isinstance(batch, list):
            raise PublicationError('Repository issue page is malformed')
        issues.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise PublicationError('Repository issue pagination exceeds its bound')
    return issues


def transport_api(transport, method, path, payload, token):
    if not isinstance(path, str) or not path.startswith('/') or path.startswith('//'):
        raise PublicationError('Only fixed GitHub API paths are allowed')
    status, payload = transport(method, path, payload, token)
    if status not in (200, 201):
        raise PublicationError(f'GitHub returned HTTP {status}')
    return payload


def reconcile(items, remote, previous=None, milestone_numbers=None):
    milestone_numbers = milestone_numbers or {}
    mapping = {}
    updates = {}
    previous_items = previous['items'] if previous and previous['status'] == 'complete' else {}
    for item in items:
        matches = []
        for issue in remote:
            if not isinstance(issue, dict):
                raise PublicationError('Remote issue is malformed')
            if issue.get('body') is not None and not isinstance(issue['body'], str):
                raise PublicationError('Remote issue body is invalid')
            body = issue.get('body') or ''
            found = MARKER.findall(body)
            if len(found) > 1:
                raise PublicationConflict('Remote issue has ambiguous stable keys')
            if found and found[0] == item['key']:
                matches.append(issue)
        if len(matches) > 1:
            raise PublicationConflict(f"Multiple remote issues match {item['key']}")
        if not matches:
            continue
        issue = matches[0]
        identity = issue_identity(issue)
        expected_milestone = milestone_numbers.get(item['milestone']) if item['milestone'] else None
        if item['milestone'] and item['milestone'] not in milestone_numbers:
            expected_milestone = -1
        previous_identity = previous_items.get(item['key'], {})
        if previous_identity and any(identity[field] != previous_identity[field] for field in ('number', 'id', 'nodeId')):
            raise PublicationConflict(f"Remote identity changed for {item['key']}")
        if issue.get('title') == item['title'] and (issue.get('body') or '') == issue_body(item) and issue.get('state') == 'open' and identity['milestoneNumber'] == expected_milestone:
            mapping[item['key']] = identity
        elif previous_identity.get('contentHash') == identity['contentHash'] and previous_identity.get('milestoneNumber') == identity['milestoneNumber'] and issue.get('state') == 'open':
            updates[item['key']] = identity
        else:
            raise PublicationConflict(f"Remote issue {item['key']} was edited or closed; reconcile manually")
    return mapping, updates


def relationship_exists(repository, kind, item, target, read_value, transport):
    for page in range(1, MAX_PAGES + 1):
        if kind == 'parent':
            path = f"/repos/{repository}/issues/{item['number']}/sub_issues?per_page=100&page={page}"
        else:
            path = f"/repos/{repository}/issues/{item['number']}/dependencies/blocked_by?per_page=100&page={page}"
        related = transport_api(transport, 'GET', path, None, read_value) if transport else api_request('GET', path, None, read_value)
        if not isinstance(related, list):
            raise PublicationError('Remote relationship page is malformed')
        if any(isinstance(issue, dict) and issue.get('id') == target['id'] for issue in related):
            return True
        if len(related) < 100:
            return False
    raise PublicationError('Relationship pagination exceeds its bound')


def project_contains(project_id, node_id, read_value, transport):
    after = None
    for _ in range(MAX_PAGES):
        payload = {'query': PROJECT_MEMBERSHIP_QUERY, 'variables': {'projectId': project_id, 'after': after}}
        response = transport_api(transport, 'POST', '/graphql', payload, read_value) if transport else api_request('POST', '/graphql', payload, read_value)
        try:
            page = response['data']['node']['items']
            nodes = page['nodes']
            page_info = page['pageInfo']
            if not isinstance(nodes, list) or type(page_info['hasNextPage']) is not bool:
                raise TypeError
        except (KeyError, TypeError):
            raise PublicationError('Project membership response is malformed')
        for entry in nodes:
            if not isinstance(entry, dict) or not isinstance(entry.get('content') or {}, dict):
                raise PublicationError('Project membership entry is malformed')
            if (entry.get('content') or {}).get('id') == node_id:
                return True
        if not page_info['hasNextPage']:
            return False
        after = page_info.get('endCursor')
        if not isinstance(after, str) or not after:
            raise PublicationError('Project membership cursor is invalid')
    raise PublicationError('Project membership pagination exceeds its bound')


@contextlib.contextmanager
def publication_lock(root):
    path = safe_path(root, '.ai/council/runtime/publication.lock')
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


def synchronized_publication(function):
    @functools.wraps(function)
    def wrapped(root, apply=False, *args, **kwargs):
        if not apply:
            return function(root, apply, *args, **kwargs)
        with publication_lock(root):
            return function(root, apply, *args, **kwargs)
    return wrapped


@synchronized_publication
def publish_plan(root, apply=False, revision=None, repository=None, project_id=None, read_token=None, write_token=None, transport=None):
    root = pathlib.Path(root).resolve()
    if not apply:
        return preview_plan(root)
    plan = load_plan(root)
    if plan['approvalStatus'] != 'approved' or not revision or plan['approval']['revision'] != revision or plan['revision'] != revision:
        raise PublicationError('Publication requires the exact current human-approved plan revision')
    from tools.council_github_lifecycle import assert_no_active_lifecycle
    assert_no_active_lifecycle(root)
    config_path = safe_path(root, '.ai/council/project.json')
    app_ready = False
    config = None
    if config_path.exists() or repository is None:
        config = load_delivery_config(root)
        if not isinstance(config, dict):
            raise PublicationError('Delivery configuration is required')
        configured_repository = config.get('repository')
        app_ready = config.get('authStatus') == 'app-ready'
        if repository is not None and configured_repository != repository:
            raise PublicationConflict('Explicit repository differs from configured repository')
        repository = configured_repository
        configured_project = (config.get('project') or {}).get('id')
        if project_id is not None and configured_project and configured_project != project_id:
            raise PublicationConflict('Explicit project differs from configured project')
        if project_id is None:
            project_id = configured_project
    if not isinstance(repository, str) or not REPOSITORY.fullmatch(repository):
        raise PublicationError('Repository must use owner/name')
    read_path = os.environ.get('AI_COUNCIL_GITHUB_TOKEN_FILE') or str(pathlib.Path.home() / '.config/ai-council/github-read-token')
    write_path = os.environ.get('AI_COUNCIL_GITHUB_WRITE_TOKEN_FILE') or str(pathlib.Path.home() / '.config/ai-council/github-write-token')
    if pathlib.Path(read_path).resolve() == pathlib.Path(write_path).resolve():
        raise PublicationError('Read and write credential files must be separate')
    project_read_token = project_write_token = None
    if (project_id and isinstance(config, dict) and (config.get('project') or {}).get('ownerType') == 'user'
            and (council_project_credentials.available('project-read') or council_project_credentials.available('project-write'))):
        try:
            project_read_token = council_project_credentials.load('project-read', config)['value']
            project_write_token = council_project_credentials.load('project-write', config)['value']
        except (council_project_credentials.ProjectCredentialError, KeyError) as error:
            raise PublicationError('Project credentials are unavailable or invalid') from error
    repository_only = project_read_token is not None
    if app_ready and read_token is None:
        read_token = app_operation_credential(repository, 'publication-read', config.get('app'), repository_only=repository_only)
    if app_ready and write_token is None:
        write_token = app_operation_credential(repository, 'publication-write', config.get('app'), repository_only=repository_only)
    if read_token is None:
        read_token = read_token_file_value(read_path)
    if write_token is None:
        write_token = read_write_token(write_path)
    ensure_distinct_credentials(read_token, write_token, read_path, write_path)

    def call(method, path, payload=None, write=False):
        value = write_token if write else read_token
        return transport_api(transport, method, path, payload, value) if transport else api_request(method, path, payload, value)

    journal, previous = load_journal(root, repository, revision)
    try:
        journal['status'] = 'in-progress'
        journal['error'] = None
        write_journal(root, journal)
        remote = read_remote_issues(repository, read_token, transport)
        remote_milestones = read_remote_milestones(repository, read_token, transport)
        milestone_mapping, milestone_updates = reconcile_milestones(plan['milestones'], remote_milestones, previous)
        known_milestones = dict(milestone_mapping)
        known_milestones.update(milestone_updates)
        milestone_numbers = {key: identity['number'] for key, identity in known_milestones.items()}
        mapping, updates = reconcile(plan['items'], remote, previous, milestone_numbers)
        for milestone in plan['milestones']:
            key = milestone['key']
            marker = f'milestone:{key}'
            if marker in journal['completedOperations'] and key not in milestone_mapping and key not in milestone_updates:
                raise PublicationConflict(f'Previously published milestone {key} is missing remotely')
            if key in milestone_mapping and key in journal['milestones'] and journal['milestones'][key] != milestone_mapping[key]:
                raise PublicationConflict(f'Remote identity changed for milestone {key}')
        for item in plan['items']:
            key = item['key']
            marker = f'create:{key}'
            if marker in journal['completedOperations'] and key not in mapping and key not in updates:
                raise PublicationConflict(f'Previously published issue {key} is missing remotely')
            if key in mapping and key in journal['items'] and journal['items'][key] != mapping[key]:
                raise PublicationConflict(f'Remote identity changed for {key}')
        journal['milestones'].update(milestone_mapping)
        journal['items'].update(mapping)
        write_journal(root, journal)
        preview = preview_from_plan(plan)
        for operation in preview['operations']:
            action = operation['action']
            key = operation['key']
            if action == 'create-milestone':
                milestone = next(value for value in plan['milestones'] if value['key'] == key)
                if key in milestone_updates:
                    identity = milestone_updates[key]
                    updated = call('PATCH', f"/repos/{repository}/milestones/{identity['number']}", milestone_payload(milestone), write=True)
                    milestone_mapping[key] = validate_created_milestone(updated, milestone)
                elif key not in milestone_mapping:
                    created = call('POST', f'/repos/{repository}/milestones', milestone_payload(milestone), write=True)
                    milestone_mapping[key] = validate_created_milestone(created, milestone)
                journal['milestones'][key] = milestone_mapping[key]
                record_operation(journal, f'milestone:{key}')
                write_journal(root, journal)
                continue
            item = next(item for item in plan['items'] if item['key'] == key)
            if action == 'create-issue':
                milestone_number = milestone_mapping[item['milestone']]['number'] if item['milestone'] else None
                if key in updates:
                    identity = updates[key]
                    updated = call('PATCH', f"/repos/{repository}/issues/{identity['number']}", {
                        'title': item['title'], 'body': issue_body(item), 'milestone': milestone_number,
                    }, write=True)
                    mapping[key] = validate_created_issue(updated, item, milestone_number)
                elif key not in mapping:
                    created = call('POST', f'/repos/{repository}/issues', {
                        'title': item['title'], 'body': issue_body(item), 'milestone': milestone_number,
                    }, write=True)
                    mapping[key] = validate_created_issue(created, item, milestone_number)
                journal['items'][key] = mapping[key]
                record_operation(journal, f'create:{key}')
                write_journal(root, journal)
            elif action == 'set-parent':
                parent = mapping[operation['parent']]
                child = mapping[key]
                if not relationship_exists(repository, 'parent', parent, child, read_token, transport):
                    call('POST', f"/repos/{repository}/issues/{parent['number']}/sub_issues", {
                        'sub_issue_id': child['id'], 'replace_parent': False,
                    }, write=True)
                record_operation(journal, f'parent:{key}')
                write_journal(root, journal)
            elif action == 'set-blocked-by':
                blocker = mapping[operation['blockedBy']]
                item_identity = mapping[key]
                if not relationship_exists(repository, 'blocked-by', item_identity, blocker, read_token, transport):
                    call('POST', f"/repos/{repository}/issues/{item_identity['number']}/dependencies/blocked_by", {
                        'issue_id': blocker['id'],
                    }, write=True)
                record_operation(journal, f"blocked-by:{key}:{operation['blockedBy']}")
                write_journal(root, journal)
        if project_id:
            if not isinstance(project_id, str) or not project_id:
                raise PublicationError('Project identity is invalid')
            for key in sorted(mapping):
                membership_token = project_read_token or read_token
                if not project_contains(project_id, mapping[key]['nodeId'], membership_token, transport):
                    payload = {'query': PROJECT_MUTATION, 'variables': {'projectId': project_id, 'contentId': mapping[key]['nodeId']}}
                    mutation_token = project_write_token or write_token
                    response = transport_api(transport, 'POST', '/graphql', payload, mutation_token) if transport else api_request('POST', '/graphql', payload, mutation_token)
                    if not isinstance(response, dict) or not response.get('data', {}).get('addProjectV2ItemById', {}).get('item', {}).get('id'):
                        raise PublicationError('Project insertion was not confirmed')
                record_operation(journal, f'project:{key}')
                write_journal(root, journal)
        current = load_plan(root)
        if current['revision'] != revision or current['approvalStatus'] != 'approved':
            raise PublicationConflict('Plan changed during publication; reconcile the new approval')
        journal['status'] = 'complete'
        journal['error'] = None
        write_journal(root, journal)
        return journal
    except PublicationConflict:
        journal['status'] = 'conflict'
        journal['error'] = 'remote-conflict'
        write_journal(root, journal)
        raise
    except (OSError, PublicationError) as error:
        journal['status'] = 'uncertain'
        journal['error'] = 'mutation-outcome-uncertain'
        write_journal(root, journal)
        raise PublicationUncertain('Mutation outcome is uncertain; reread and reconcile before retrying') from error


def read_token_file():
    return read_token_file_value()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    parser.add_argument('--repository')
    parser.add_argument('--project-id')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--revision')
    args = parser.parse_args()
    try:
        result = publish_plan(
            pathlib.Path(args.root).resolve(), apply=args.apply, revision=args.revision,
            repository=args.repository, project_id=args.project_id,
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (OSError, ValueError) as error:
        print(f'ERROR: {str(error)[:500]}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
