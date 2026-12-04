import http.client
import json
import os
import pathlib
import re
import stat
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone

from tools.council_delivery import bounded_errors, normalize_project, validate_delivery_config


API_URL = 'https://api.github.com/graphql'
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_PAGES = 25
REQUEST_TIMEOUT = 15

PROJECT_QUERY = '''
query CouncilDelivery($owner: String!, $number: Int!, $after: String) {
  userOrOrganization: user(login: $owner) {
    projectV2(number: $number) {
      id number title url
      fields(first: 100) {
        pageInfo { hasNextPage }
        nodes {
          ... on ProjectV2FieldCommon { id name }
          ... on ProjectV2SingleSelectField { id name options { id name } }
          ... on ProjectV2IterationField {
            id name
            configuration {
              iterations { id title startDate duration }
              completedIterations { id title startDate duration }
            }
          }
        }
      }
      items(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id type isArchived
          fieldValues(first: 50) {
            pageInfo { hasNextPage }
            nodes {
              __typename
              ... on ProjectV2ItemFieldSingleSelectValue { name optionId field { ... on ProjectV2FieldCommon { id name } } }
              ... on ProjectV2ItemFieldIterationValue { iterationId title startDate duration field { ... on ProjectV2FieldCommon { id name } } }
              ... on ProjectV2ItemFieldNumberValue { number field { ... on ProjectV2FieldCommon { id name } } }
              ... on ProjectV2ItemFieldTextValue { text field { ... on ProjectV2FieldCommon { id name } } }
            }
          }
          content {
            __typename
            ... on Issue {
              number title url state stateReason
              repository { nameWithOwner }
              parent { url }
              subIssuesSummary { total }
              labels(first: 50) { nodes { name } }
              blockedBy(first: 5) { nodes { number url state } }
            }
            ... on PullRequest { number title url state repository { nameWithOwner } }
            ... on DraftIssue { title }
          }
        }
      }
    }
  }
}
'''

ORGANIZATION_QUERY = PROJECT_QUERY.replace('user(login: $owner)', 'organization(login: $owner)')


@dataclass
class TransportResult:
    status: int
    headers: dict
    body: bytes


class GitHubReadError(ValueError):
    def __init__(self, code, message, retry_after=None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def read_token(path=None):
    path = pathlib.Path(path or os.environ.get('AI_COUNCIL_GITHUB_TOKEN_FILE') or (pathlib.Path.home() / '.config/ai-council/github-read-token'))
    try:
        info = path.lstat()
        if path.is_symlink() or not stat.S_ISREG(info.st_mode):
            raise GitHubReadError('auth-error', 'GitHub token path must be a regular non-symlink file')
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise GitHubReadError('auth-error', 'GitHub token file must be owned by the current user with mode 0600')
        with path.open('rb') as source:
            body = source.read(4097)
        if len(body) > 4096:
            raise GitHubReadError('auth-error', 'GitHub token file is too large')
        token = body.decode('utf-8').strip()
        if not token:
            raise GitHubReadError('auth-error', 'GitHub token file is empty')
        return token
    except GitHubReadError:
        raise
    except (OSError, UnicodeDecodeError):
        raise GitHubReadError('auth-error', 'GitHub token file is unavailable or invalid')


def https_transport(request, timeout, max_bytes):
    parsed = urllib.parse.urlparse(request.full_url)
    if parsed.scheme != 'https' or parsed.hostname != 'api.github.com' or parsed.port not in (None, 443):
        raise GitHubReadError('error', 'GitHub transport allows only api.github.com over HTTPS')
    connection = http.client.HTTPSConnection(parsed.hostname, timeout=timeout)
    try:
        path = parsed.path or '/'
        if parsed.query:
            path += '?' + parsed.query
        connection.request(request.method, path, body=request.data, headers=dict(request.header_items()))
        response = connection.getresponse()
        body = response.read(max_bytes + 1)
        return TransportResult(response.status, dict(response.getheaders()), body)
    finally:
        connection.close()


def execute_query(document, variables, token, transport):
    if not re.match(r'^\s*query\b', document) or re.search(r'\bmutation\b', document, re.I):
        raise GitHubReadError('error', 'Only fixed GraphQL query documents are allowed')
    request = urllib.request.Request(API_URL, data=json.dumps({'query': document, 'variables': variables}).encode(), method='POST', headers={
        'Authorization': f'Bearer {token}',
        'Accept': 'application/vnd.github+json',
        'Content-Type': 'application/json',
        'X-GitHub-Api-Version': '2026-03-10',
    })
    try:
        result = transport(request, REQUEST_TIMEOUT, MAX_RESPONSE_BYTES)
    except GitHubReadError:
        raise
    except (OSError, TimeoutError, http.client.HTTPException):
        raise GitHubReadError('error', 'GitHub request failed or timed out')
    headers = {str(key).lower(): value for key, value in result.headers.items()}
    scopes = {scope.strip() for scope in headers.get('x-oauth-scopes', '').split(',') if scope.strip()}
    if 'read:project' not in scopes or 'project' in scopes:
        raise GitHubReadError('auth-error', 'GitHub token must provide read:project without project-write scope')
    if len(result.body) > MAX_RESPONSE_BYTES:
        raise GitHubReadError('error', 'GitHub response exceeds the 1 MiB limit')
    if result.status == 401:
        raise GitHubReadError('auth-error', 'GitHub credential was rejected')
    if result.status == 429 or (result.status == 403 and headers.get('x-ratelimit-remaining') == '0'):
        raise GitHubReadError('rate-limited', 'GitHub rate limit requires a later explicit sync', headers.get('retry-after'))
    if result.status != 200:
        raise GitHubReadError('error', f'GitHub returned HTTP {result.status}')
    try:
        payload = json.loads(result.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GitHubReadError('error', 'GitHub returned malformed JSON')
    if not isinstance(payload, dict):
        raise GitHubReadError('error', 'GitHub response must be a JSON object')
    if payload.get('errors'):
        message = bounded_errors(payload['errors'])[0] if bounded_errors(payload['errors']) else 'Partial GitHub response'
        raise GitHubReadError('partial', message)
    return payload


def project_page(payload, config):
    data = payload.get('data', {})
    owner = data.get('user') or data.get('organization') or {}
    project = owner.get('projectV2')
    if not isinstance(project, dict):
        raise GitHubReadError('auth-error', 'Configured project is inaccessible or missing')
    if project.get('id') != config['project']['id'] or project.get('number') != config['project']['number']:
        raise GitHubReadError('config-invalid', 'GitHub project identity does not match configuration')
    fields_connection = project.get('fields') or {}
    items_connection = project.get('items') or {}
    if fields_connection.get('pageInfo', {}).get('hasNextPage'):
        raise GitHubReadError('partial', 'Project fields exceed the 100-field page limit')
    items = items_connection.get('nodes')
    page_info = items_connection.get('pageInfo')
    if not isinstance(items, list) or not isinstance(page_info, dict):
        raise GitHubReadError('partial', 'GitHub project items are missing')
    if len(items) > 100:
        raise GitHubReadError('partial', 'GitHub returned more than 100 items in one page')
    return project, fields_connection.get('nodes') or [], items, page_info


def iterations_from_fields(fields):
    iterations = []
    seen = set()
    for field in fields:
        configuration = field.get('configuration') or {}
        for iteration in [*(configuration.get('iterations') or []), *(configuration.get('completedIterations') or [])]:
            if iteration.get('id') not in seen:
                seen.add(iteration.get('id'))
                iterations.append(iteration)
    return iterations


def discover(config, transport):
    errors = validate_delivery_config(config)
    if errors:
        raise GitHubReadError('config-invalid', '; '.join(errors))
    token = read_token()
    document = ORGANIZATION_QUERY if config['project']['ownerType'] == 'organization' else PROJECT_QUERY
    payload = execute_query(document, {'owner': config['project']['owner'], 'number': config['project']['number']}, token, transport)
    project, fields, _, _ = project_page(payload, config)
    return {
        'project': {
            'id': project['id'], 'number': project['number'], 'title': project.get('title'),
            'url': project.get('url'), 'ownerType': config['project']['ownerType'], 'owner': config['project']['owner'],
        },
        'fields': fields,
        'iterations': iterations_from_fields(fields),
    }


def check(config, transport):
    discovered = discover(config, transport)
    return validate_delivery_config(config, {'fields': discovered['fields']})


def normalize_item(raw, config):
    content = raw.get('content')
    if content is not None:
        content = copy_content(content)
    raw_fields = {}
    values = raw.get('fieldValues') or {}
    if values.get('pageInfo', {}).get('hasNextPage'):
        raise GitHubReadError('partial', 'Item field values exceed the 50-value page limit')
    for value in values.get('nodes') or []:
        field = value.get('field') or {}
        field_id = field.get('id')
        if field_id == config['fields']['status']['id']:
            raw_fields['status'] = {'fieldId': field_id, 'optionId': value.get('optionId'), 'name': value.get('name')}
        elif config['fields'].get('iteration') and field_id == config['fields']['iteration']['id']:
            raw_fields['iteration'] = {
                'id': value.get('iterationId'), 'title': value.get('title'),
                'startDate': value.get('startDate'), 'duration': value.get('duration'),
            }
        elif config['fields'].get('priority') and field_id == config['fields']['priority']['id']:
            raw_fields['priority'] = {'name': value.get('name') or value.get('text')}
        elif config['fields'].get('estimate') and field_id == config['fields']['estimate']['id']:
            raw_fields['estimate'] = value.get('number')
    return {
        'id': raw.get('id'),
        'type': raw.get('type'),
        'isArchived': bool(raw.get('isArchived')),
        'hasSubIssues': bool(content and (content.get('subIssuesSummary') or {}).get('total', 0)),
        'labels': [label.get('name') for label in (content or {}).get('labels', {}).get('nodes', []) if isinstance(label, dict)],
        'content': content,
        'fields': raw_fields,
        'blockedBy': (content or {}).get('blockedBy', {}).get('nodes', []) if content else [],
    }


def copy_content(content):
    result = dict(content)
    repository = result.get('repository') or {}
    result['repository'] = repository.get('nameWithOwner')
    result['subIssuesSummary'] = result.get('subIssuesSummary')
    result['labels'] = result.get('labels')
    result['blockedBy'] = result.get('blockedBy')
    return result


def collect(config, transport):
    errors = validate_delivery_config(config)
    if errors:
        raise GitHubReadError('config-invalid', '; '.join(errors))
    token = read_token()
    document = ORGANIZATION_QUERY if config['project']['ownerType'] == 'organization' else PROJECT_QUERY
    after = None
    seen_cursors = set()
    all_items = []
    project = None
    fields = []
    for page in range(1, MAX_PAGES + 2):
        if page > MAX_PAGES:
            raise GitHubReadError('partial', f'GitHub project exceeds the {MAX_PAGES}-page limit')
        variables = {'owner': config['project']['owner'], 'number': config['project']['number']}
        if after is not None:
            variables['after'] = after
        payload = execute_query(document, variables, token, transport)
        current_project, current_fields, items, page_info = project_page(payload, config)
        if project is None:
            project = current_project
            fields = current_fields
        all_items.extend(items)
        if not page_info.get('hasNextPage'):
            break
        cursor = page_info.get('endCursor')
        if not cursor or cursor == after or cursor in seen_cursors:
            raise GitHubReadError('partial', 'GitHub pagination repeated or missed a cursor')
        seen_cursors.add(cursor)
        after = cursor
    payload = {
        'project': {
            'id': project['id'], 'number': project['number'], 'title': project.get('title'),
            'url': project.get('url'), 'ownerType': config['project']['ownerType'], 'owner': config['project']['owner'],
        },
        'iterations': iterations_from_fields(fields),
        'items': [normalize_item(item, config) for item in all_items],
        'errors': [],
        'complete': True,
    }
    observed_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    return normalize_project(payload, config, observed_at)
