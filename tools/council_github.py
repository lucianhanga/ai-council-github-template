import argparse
import http.client
import json
import os
import pathlib
import re
import stat
import sys
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools import council_github_app
from tools.council_delivery import bounded_errors, load_delivery_config, normalize_project, validate_delivery_config
from tools.council_workflow import safe_path


API_URL = 'https://api.github.com/graphql'
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_PAGES = 25
REQUEST_TIMEOUT = 15

PROJECT_QUERY = '''
query CouncilDelivery($owner: String!, $number: Int!, $after: String, $repositoryOwner: String!, $repositoryName: String!) {
  repository(owner: $repositoryOwner, name: $repositoryName) { nameWithOwner isPrivate }
  user(login: $owner) {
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
      items(first: 100, after: $after, archivedStates: [ARCHIVED, NOT_ARCHIVED]) {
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
              labels(first: 50) { pageInfo { hasNextPage } nodes { name } }
              blockedBy(first: 5) { pageInfo { hasNextPage } nodes { number url state } }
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
    source = token.get('source') if isinstance(token, dict) else 'pat'
    value = token.get('value') if isinstance(token, dict) else token
    request = urllib.request.Request(API_URL, data=json.dumps({'query': document, 'variables': variables}).encode(), method='POST', headers={
        'Authorization': f'Bearer {value}',
        'Accept': 'application/vnd.github+json',
        'Content-Type': 'application/json',
        'X-GitHub-Api-Version': '2026-03-10',
        'User-Agent': 'ai-council/1.0',
    })
    try:
        result = transport(request, REQUEST_TIMEOUT, MAX_RESPONSE_BYTES)
    except GitHubReadError:
        raise
    except (OSError, TimeoutError, http.client.HTTPException):
        raise GitHubReadError('error', 'GitHub request failed or timed out')
    headers = {str(key).lower(): value for key, value in result.headers.items()}
    scopes = {scope.strip() for scope in headers.get('x-oauth-scopes', '').split(',') if scope.strip()}
    if result.status == 401:
        raise GitHubReadError('auth-error', 'GitHub credential was rejected')
    if source == 'project-pat' and scopes != {'read:project'}:
        raise GitHubReadError('auth-error', 'Project credential must provide exactly read:project scope')
    if source != 'github-app' and source != 'project-pat' and ('read:project' not in scopes or 'project' in scopes):
        raise GitHubReadError('auth-error', 'GitHub token must provide read:project without project-write scope')
    if len(result.body) > MAX_RESPONSE_BYTES:
        raise GitHubReadError('error', 'GitHub response exceeds the 1 MiB limit')
    if result.status == 429 or (result.status == 403 and (headers.get('x-ratelimit-remaining') == '0' or headers.get('retry-after'))):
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
    repository = payload.get('data', {}).get('repository')
    if source != 'github-app' and isinstance(repository, dict) and repository.get('isPrivate') and 'repo' not in scopes:
        raise GitHubReadError('auth-error', 'Private repository content requires the repo read scope')
    return payload


def project_page(payload, config):
    data = payload.get('data', {})
    repository = data.get('repository')
    if not isinstance(repository, dict) or repository.get('nameWithOwner') != config['repository']:
        raise GitHubReadError('auth-error', 'Configured repository is inaccessible or missing')
    if type(repository.get('isPrivate')) is not bool:
        raise GitHubReadError('partial', 'GitHub repository visibility is missing')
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


def operation_credential(config):
    from tools import council_project_credentials
    if (config.get('project') or {}).get('ownerType') == 'user' and council_project_credentials.available('project-read'):
        try:
            return council_project_credentials.load('project-read', config)
        except council_project_credentials.ProjectCredentialError as error:
            raise GitHubReadError('auth-error', 'Project credential is unavailable or invalid') from error
    if config.get('authStatus') != 'app-ready':
        return {'value': read_token(), 'source': 'pat'}
    try:
        expected_app, expected_installation = council_github_app.configured_app_identity(config)
        return council_github_app.issue_credential(
            config['repository'], 'delivery-read',
            expected_app=expected_app, expected_installation=expected_installation,
        )
    except council_github_app.AppError as error:
        raise GitHubReadError('auth-error', 'GitHub App credential is unavailable') from error


def discover(config, transport, credential=None):
    errors = validate_delivery_config(config)
    if errors:
        raise GitHubReadError('config-invalid', '; '.join(errors))
    token = credential if credential is not None else operation_credential(config)
    document = ORGANIZATION_QUERY if config['project']['ownerType'] == 'organization' else PROJECT_QUERY
    repository_owner, repository_name = config['repository'].split('/', 1)
    variables = {
        'owner': config['project']['owner'], 'number': config['project']['number'],
        'repositoryOwner': repository_owner, 'repositoryName': repository_name,
    }
    payload = execute_query(document, variables, token, transport)
    project, fields, _, _ = project_page(payload, config)
    return {
        'project': {
            'id': project['id'], 'number': project['number'], 'title': project.get('title'),
            'url': project.get('url'), 'ownerType': config['project']['ownerType'], 'owner': config['project']['owner'],
        },
        'fields': fields,
        'iterations': iterations_from_fields(fields),
    }


def check(config, transport, credential=None):
    discovered = discover(config, transport, credential=credential)
    return validate_delivery_config(config, {'fields': discovered['fields']})


def normalize_item(raw, config):
    content = raw.get('content')
    if content is not None:
        content = copy_content(content)
    raw_fields = {}
    values = raw.get('fieldValues') or {}
    if values.get('pageInfo', {}).get('hasNextPage'):
        raise GitHubReadError('partial', 'Item field values exceed the 50-value page limit')
    for connection, limit in (('labels', 50), ('blockedBy', 5)):
        if ((content or {}).get(connection) or {}).get('pageInfo', {}).get('hasNextPage'):
            raise GitHubReadError('partial', f'Issue {connection} exceed the {limit}-entry page limit')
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
        'labels': [label.get('name') for label in ((content or {}).get('labels') or {}).get('nodes', []) if isinstance(label, dict)],
        'content': content,
        'fields': raw_fields,
        'blockedBy': ((content or {}).get('blockedBy') or {}).get('nodes', []) if content else [],
    }


def copy_content(content):
    result = dict(content)
    repository = result.get('repository') or {}
    result['repository'] = repository.get('nameWithOwner')
    result['subIssuesSummary'] = result.get('subIssuesSummary')
    result['labels'] = result.get('labels')
    result['blockedBy'] = result.get('blockedBy')
    return result


def collect(config, transport, credential=None):
    errors = validate_delivery_config(config)
    if errors:
        raise GitHubReadError('config-invalid', '; '.join(errors))
    token = credential if credential is not None else operation_credential(config)
    document = ORGANIZATION_QUERY if config['project']['ownerType'] == 'organization' else PROJECT_QUERY
    after = None
    seen_cursors = set()
    all_items = []
    project = None
    fields = []
    for page in range(1, MAX_PAGES + 2):
        if page > MAX_PAGES:
            raise GitHubReadError('partial', f'GitHub project exceeds the {MAX_PAGES}-page limit')
        repository_owner, repository_name = config['repository'].split('/', 1)
        variables = {
            'owner': config['project']['owner'], 'number': config['project']['number'],
            'repositoryOwner': repository_owner, 'repositoryName': repository_name,
        }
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


def runtime_path(root, name):
    relative = name if name.startswith('github/') else f'github/{name}'
    return safe_path(root, f'.ai/council/runtime/{relative}')


def atomic_write(path, body):
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError('Runtime JSON exceeds the 1 MiB limit')
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    temporary = tempfile.NamedTemporaryFile('wb', dir=path.parent, delete=False)
    try:
        temporary.write(body)
        temporary.flush()
        os.fsync(temporary.fileno())
        temporary.close()
        os.chmod(temporary.name, 0o600)
        os.replace(temporary.name, path)
        path.chmod(0o600)
    finally:
        if not temporary.closed:
            temporary.close()
        if os.path.exists(temporary.name):
            os.unlink(temporary.name)


def write_runtime_json(root, name, data):
    root = pathlib.Path(root).resolve()
    path = runtime_path(root, name)
    ignore = safe_path(root, '.ai/council/runtime/.gitignore')
    atomic_write(ignore, b'*\n')
    ignore.parent.chmod(0o700)
    atomic_write(path, json.dumps(data, separators=(',', ':'), sort_keys=True).encode() + b'\n')


def read_runtime_json(root, name):
    path = runtime_path(root, name)
    try:
        with path.open('rb') as source:
            body = source.read(MAX_RESPONSE_BYTES + 1)
    except FileNotFoundError:
        return None
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError('Runtime JSON exceeds the 1 MiB limit')
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError('Runtime JSON must be an object')
    return data


def sync(root, transport=None):
    root = pathlib.Path(root).resolve()
    config = load_delivery_config(root)
    if config is None:
        raise GitHubReadError('config-invalid', 'Add a delivery section to .ai/council/project.json before sync')
    try:
        snapshot = collect(config, transport or https_transport)
    except GitHubReadError as error:
        observed_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        attempt = {
            'schema': 1,
            'state': error.code,
            'observedAt': observed_at,
            'errors': bounded_errors([str(error)]),
        }
        if error.retry_after is not None:
            attempt['retryAfter'] = error.retry_after
        write_runtime_json(root, 'last-attempt.json', attempt)
        return attempt
    except ValueError as error:
        observed_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        attempt = {'schema': 1, 'state': 'error', 'observedAt': observed_at, 'errors': bounded_errors([str(error)])}
        write_runtime_json(root, 'last-attempt.json', attempt)
        return attempt
    try:
        write_runtime_json(root, 'snapshot.json', snapshot)
    except ValueError as error:
        observed_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        attempt = {'schema': 1, 'state': 'error', 'observedAt': observed_at, 'errors': bounded_errors([str(error)])}
        write_runtime_json(root, 'last-attempt.json', attempt)
        return attempt
    try:
        from tools.council_history import capture_snapshot
        capture_snapshot(root, snapshot)
    except (OSError, ValueError) as error:
        observed_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        attempt = {'schema': 1, 'state': 'history-error', 'observedAt': observed_at, 'errors': bounded_errors([f'History capture failed: {error}'])}
        write_runtime_json(root, 'last-attempt.json', attempt)
        return attempt
    write_runtime_json(root, 'last-attempt.json', {
        'schema': 1,
        'state': 'fresh',
        'observedAt': snapshot['observedAt'],
        'errors': [],
    })
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    subparsers = parser.add_subparsers(dest='command', required=True)
    for command in ('discover', 'check', 'sync'):
        subparsers.add_parser(command)
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    try:
        config = load_delivery_config(root)
        if config is None:
            raise GitHubReadError('config-invalid', 'Add a delivery section to .ai/council/project.json first')
        if args.command == 'discover':
            print(json.dumps(discover(config, https_transport), indent=2))
            return 0
        if args.command == 'check':
            errors = check(config, https_transport)
            print(json.dumps({'errors': errors}, indent=2))
            return 1 if errors else 0
        result = sync(root, https_transport)
        state = 'fresh' if result.get('complete') else result.get('state', 'error')
        print(json.dumps({
            'state': state,
            'observedAt': result.get('observedAt'),
            'items': len(result.get('items', [])),
            'errors': result.get('errors', []),
        }, indent=2))
        return 0 if state == 'fresh' else 1
    except (GitHubReadError, ValueError, OSError) as error:
        message = bounded_errors([str(error)])[0]
        print(f'ERROR: {message}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
