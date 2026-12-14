import datetime
import http.client
import json
import os
import pathlib
import stat
import urllib.parse

from tools.council_github import atomic_write


ROLES = {'project-read': 'read:project', 'project-write': 'project'}
MAX_TOKEN_BYTES = 4096


class ProjectCredentialError(ValueError):
    pass


def role_scope(role):
    if role not in ROLES:
        raise ProjectCredentialError('Project credential role is invalid')
    return ROLES[role]


def default_root():
    return pathlib.Path.home() / '.config/ai-council'


def secure_directory(path):
    path = pathlib.Path(path)
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ProjectCredentialError('Project credential directory is unsafe')
    details = path.stat()
    if details.st_uid != os.getuid():
        raise ProjectCredentialError('Project credential directory owner is invalid')
    path.chmod(0o700)
    return path


def credential_paths(root, role):
    role_scope(role)
    root = secure_directory(root or default_root())
    return root / f'github-{role}-token', root / f'github-{role}-token.json'


def preview(role):
    scope = role_scope(role)
    query = urllib.parse.urlencode({
        'description': f'AI Council {role}',
        'scopes': scope,
        'expiration': 30,
    })
    return {
        'schema': 1,
        'action': 'project-pat-preview',
        'role': role,
        'scope': scope,
        'expirationDays': 30,
        'maximumExpirationDays': 90,
        'creationUrl': f'https://github.com/settings/tokens/new?{query}',
        'acceptance': 'classic-user-project-only',
        'repositoryAuthority': 'not-granted',
        'mutation': 'not-attempted',
    }


def expiry_timestamp(value):
    if not isinstance(value, str):
        raise ProjectCredentialError('Project credential expiration is invalid')
    try:
        parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as error:
        raise ProjectCredentialError('Project credential expiration is invalid') from error
    if parsed.tzinfo is None:
        raise ProjectCredentialError('Project credential expiration must be timezone-aware')
    return parsed.timestamp()


def validate_expiry(value, now):
    timestamp = expiry_timestamp(value)
    remaining = timestamp - now
    if remaining < 86400 or remaining > 90 * 86400:
        raise ProjectCredentialError('Project credential expiration must be between 1 and 90 days')
    return timestamp


def validate_config(config):
    if not isinstance(config, dict) or not isinstance(config.get('repository'), str):
        raise ProjectCredentialError('Project configuration is invalid')
    project = config.get('project')
    if (not isinstance(project, dict) or project.get('ownerType') != 'user'
            or not isinstance(project.get('owner'), str) or not project['owner']
            or type(project.get('number')) is not int or project['number'] < 1
            or not isinstance(project.get('id'), str) or not project['id']):
        raise ProjectCredentialError('Only an exact user-owned Project is supported')
    return project


def http_transport(method, path, payload, credential):
    if method not in ('GET', 'POST') or path not in ('/user', '/graphql'):
        raise ProjectCredentialError('Project credential API route is invalid')
    connection = http.client.HTTPSConnection('api.github.com', timeout=15)
    try:
        body = json.dumps(payload, separators=(',', ':')) if payload is not None else None
        connection.request(method, path, body=body, headers={
            'Authorization': f'Bearer {credential}',
            'Accept': 'application/vnd.github+json',
            'Content-Type': 'application/json',
            'X-GitHub-Api-Version': '2026-03-10',
            'User-Agent': 'ai-council/1.0',
        })
        response = connection.getresponse()
        raw = response.read(1024 * 1024 + 1)
        headers = dict(response.getheaders())
        if response.status in (401, 403):
            raise ProjectCredentialError('Project credential was rejected')
        if response.status == 429:
            raise ProjectCredentialError('Project credential API is rate-limited')
        if response.status < 200 or response.status >= 300:
            raise ProjectCredentialError('Project credential API request failed')
        if len(raw) > 1024 * 1024:
            raise ProjectCredentialError('Project credential API response exceeds its bound')
        try:
            payload = json.loads(raw or b'{}')
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ProjectCredentialError('Project credential API response is malformed') from error
        if not isinstance(payload, dict):
            raise ProjectCredentialError('Project credential API response is invalid')
        return {'payload': payload, 'headers': headers}
    except (OSError, TimeoutError, http.client.HTTPException) as error:
        raise ProjectCredentialError('Project credential API outcome is uncertain') from error
    finally:
        connection.close()


def response_payload(transport, method, path, payload, credential):
    try:
        result = (transport or http_transport)(method, path, payload, credential)
    except ProjectCredentialError:
        raise
    except Exception as error:
        raise ProjectCredentialError('Project credential API outcome is uncertain') from error
    if not isinstance(result, dict) or not isinstance(result.get('payload'), dict) or not isinstance(result.get('headers'), dict):
        raise ProjectCredentialError('Project credential transport response is invalid')
    headers = {str(key).lower(): value for key, value in result['headers'].items()}
    return result['payload'], headers


def exact_scope(headers, expected):
    raw = headers.get('x-oauth-scopes')
    if not isinstance(raw, str):
        raise ProjectCredentialError('Project credential scope evidence is missing')
    scopes = {scope.strip() for scope in raw.split(',') if scope.strip()}
    if scopes != {expected}:
        raise ProjectCredentialError('Project credential scope is missing or excessive')


def verify(role, token, config, transport=None):
    scope = role_scope(role)
    project = validate_config(config)
    user, user_headers = response_payload(transport, 'GET', '/user', None, token)
    exact_scope(user_headers, scope)
    if user.get('login') != project['owner']:
        raise ProjectCredentialError('Project credential user differs from the Project owner')
    query = '''query CouncilProjectCredential($owner: String!, $number: Int!) {
      user(login: $owner) { login projectV2(number: $number) { id number title } }
    }'''
    response, headers = response_payload(transport, 'POST', '/graphql', {
        'query': query,
        'variables': {'owner': project['owner'], 'number': project['number']},
    }, token)
    exact_scope(headers, scope)
    if response.get('errors'):
        raise ProjectCredentialError('Project credential GraphQL verification failed')
    owner = (response.get('data') or {}).get('user') or {}
    if owner.get('login') != project['owner']:
        raise ProjectCredentialError('Project owner identity differs')
    remote = owner.get('projectV2')
    if not isinstance(remote, dict) or remote.get('id') != project['id'] or remote.get('number') != project['number']:
        raise ProjectCredentialError('Project credential cannot access the exact Project')
    return {'scope': scope, 'projectId': project['id'], 'owner': project['owner']}


def graphql(role, document, variables, credential, transport=None):
    payload, headers = response_payload(transport, 'POST', '/graphql', {
        'query': document,
        'variables': variables,
    }, credential)
    exact_scope(headers, role_scope(role))
    if payload.get('errors'):
        raise ProjectCredentialError('Project GraphQL operation failed')
    return payload


def validate_token(token):
    if not isinstance(token, str) or not token.startswith('ghp_') or not 10 <= len(token) <= 255:
        raise ProjectCredentialError('Project credential must be a classic PAT')
    return token


def read_secret(path):
    try:
        details = path.lstat()
        if path.is_symlink() or not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
            raise ProjectCredentialError('Project credential file is unsafe')
        with path.open('rb') as source:
            body = source.read(MAX_TOKEN_BYTES + 1)
        if len(body) > MAX_TOKEN_BYTES:
            raise ProjectCredentialError('Project credential file is too large')
        return validate_token(body.decode().strip())
    except (OSError, UnicodeDecodeError) as error:
        raise ProjectCredentialError('Project credential file is unavailable') from error


def accept(role, token, expires_at, config, root=None, transport=None, now=None):
    scope = role_scope(role)
    token = validate_token(token)
    now = int(now if now is not None else datetime.datetime.now(datetime.timezone.utc).timestamp())
    validate_expiry(expires_at, now)
    project = validate_config(config)
    token_path, metadata_path = credential_paths(root, role)
    other_role = 'project-write' if role == 'project-read' else 'project-read'
    other_path, _ = credential_paths(root, other_role)
    if other_path.exists() and read_secret(other_path) == token:
        raise ProjectCredentialError('Project read and write credentials must be distinct')
    evidence = verify(role, token, config, transport)
    atomic_write(token_path, token.encode() + b'\n')
    metadata = {
        'schema': 1,
        'role': role,
        'scope': scope,
        'repository': config['repository'],
        'projectId': project['id'],
        'owner': evidence['owner'],
        'expiresAt': expires_at,
        'acceptedAt': datetime.datetime.fromtimestamp(now, datetime.timezone.utc).isoformat().replace('+00:00', 'Z'),
    }
    atomic_write(metadata_path, json.dumps(metadata, sort_keys=True, separators=(',', ':')).encode() + b'\n')
    return {'schema': 1, 'action': 'project-pat-accepted', 'role': role, 'scope': scope, 'expiresAt': expires_at, 'status': 'accepted'}


def load(role, config, root=None, transport=None, now=None):
    scope = role_scope(role)
    now = int(now if now is not None else datetime.datetime.now(datetime.timezone.utc).timestamp())
    project = validate_config(config)
    token_path, metadata_path = credential_paths(root, role)
    token = read_secret(token_path)
    try:
        details = metadata_path.lstat()
        if metadata_path.is_symlink() or not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
            raise ProjectCredentialError('Project credential metadata is unsafe')
        metadata = json.loads(metadata_path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProjectCredentialError('Project credential metadata is unavailable') from error
    required = {'schema', 'role', 'scope', 'repository', 'projectId', 'owner', 'expiresAt', 'acceptedAt'}
    if (not isinstance(metadata, dict) or set(metadata) != required or metadata['schema'] != 1
            or metadata['role'] != role or metadata['scope'] != scope
            or metadata['repository'] != config['repository'] or metadata['projectId'] != project['id']
            or metadata['owner'] != project['owner']):
        raise ProjectCredentialError('Project credential metadata identity is invalid')
    if expiry_timestamp(metadata['expiresAt']) - now < 300:
        raise ProjectCredentialError('Project credential is expired or near expiry')
    verify(role, token, config, transport)
    return {
        'value': token,
        'source': 'project-pat',
        'role': role,
        'scope': scope,
        'repository': config['repository'],
        'projectId': project['id'],
        'expiresAt': metadata['expiresAt'],
    }


def available(role, root=None):
    role_scope(role)
    token_path, _ = credential_paths(root, role)
    return token_path.exists() or token_path.is_symlink()


def revoke(role, root=None):
    token_path, metadata_path = credential_paths(root, role)
    for path in (token_path, metadata_path):
        if path.is_symlink():
            raise ProjectCredentialError('Project credential path must not be a symlink')
        if path.exists():
            details = path.lstat()
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
                raise ProjectCredentialError('Project credential file is unsafe')
            path.unlink()
    return {'schema': 1, 'action': 'project-pat-revoke', 'role': role, 'status': 'removed-local', 'remoteRevocation': 'required-explicit'}
