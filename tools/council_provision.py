#!/usr/bin/env python3
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import pathlib
import re
import secrets
import stat
import subprocess
import sys
import time
import urllib.parse


PHASES = (
    'validated', 'repository-created', 'repository-protected', 'project-created',
    'project-configured', 'cloned', 'setup-pr-created', 'awaiting-human-merge', 'complete',
)
STATUSES = {'ready', 'running', 'awaiting-human-merge', 'complete', 'failed', 'uncertain', 'conflict'}
MAX_JOURNAL_BYTES = 64 * 1024
MAX_TRANSITIONS = 100
MAX_COMMAND_OUTPUT = 64 * 1024
DEFAULT_TEST_COMMAND = 'python3 -m unittest discover -s tests -v && bash -n ai-council .ai/scripts/quality-gate.sh && python3 -m json.tool .devcontainer/devcontainer.json >/dev/null'
FORBIDDEN_JOURNAL_KEYS = {'token', 'secret', 'password', 'privateKey', 'credential', 'authorization'}
OWNER = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z')
REPOSITORY = re.compile(r'[A-Za-z0-9_.-]{1,100}\Z')
HEX40 = re.compile(r'[a-f0-9]{40}\Z')
HEX64 = re.compile(r'[a-f0-9]{64}\Z')
NONCE = re.compile(r'[a-f0-9]{32}\Z')


class ProvisionError(ValueError):
    pass


class ProvisionUncertain(ProvisionError):
    pass


class ProvisionRateLimited(ProvisionError):
    pass


class ProvisionNotFound(ProvisionError):
    pass


class ProvisionNotReady(ProvisionError):
    pass


class ProvisionArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise argparse.ArgumentError(None, message)


def canonical_request(request):
    normalized = dict(request)
    for field in ('owner', 'name', 'repository', 'template'):
        if isinstance(normalized.get(field), str):
            normalized[field] = normalized[field].lower()
    return json.dumps(normalized, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()


def request_key(request):
    return hashlib.sha256(canonical_request(request)).hexdigest()


def validate_request(request):
    if not isinstance(request, dict) or set(request) != {'owner', 'name', 'repository', 'template', 'visibility', 'path', 'projectTitle'}:
        raise ProvisionError('Provisioning request fields are invalid')
    owner = request['owner']
    name = request['name']
    if not isinstance(owner, str) or not OWNER.fullmatch(owner):
        raise ProvisionError('GitHub owner is invalid')
    if not isinstance(name, str) or not REPOSITORY.fullmatch(name) or name in ('.', '..'):
        raise ProvisionError('Repository name is invalid')
    if request['repository'] != f'{owner}/{name}':
        raise ProvisionError('Repository identity does not match owner and name')
    if not isinstance(request['template'], str):
        raise ProvisionError('Template identity is invalid')
    template_parts = request['template'].split('/')
    if len(template_parts) != 2 or not OWNER.fullmatch(template_parts[0]) or not REPOSITORY.fullmatch(template_parts[1]) or template_parts[1] in ('.', '..'):
        raise ProvisionError('Template must use owner/repository')
    if request['visibility'] not in ('private', 'public'):
        raise ProvisionError('Repository visibility is invalid')
    for field, maximum in (('projectTitle', 160), ('path', 4096)):
        value = request[field]
        if not isinstance(value, str) or not value or len(value) > maximum or any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ProvisionError(f'{field} is invalid')
    absolute = pathlib.Path(os.path.abspath(os.path.expanduser(request['path'])))
    canonical_parent = pathlib.Path(os.path.realpath(str(absolute.parent)))
    request['path'] = str(canonical_parent / absolute.name)
    return request


def validate_clone_destination(path):
    path = pathlib.Path(path)
    if path.is_symlink():
        raise ProvisionError('Clone path must not be a symlink')
    if path.exists() and not path.is_dir():
        raise ProvisionError('Clone path is not a directory')
    if path.exists() and any(path.iterdir()):
        raise ProvisionError('Clone path is occupied or unrelated')


def parse_request(argv):
    arguments = sys.argv[1:] if argv is None else argv
    seen = set()
    options = {'--apply', '--status', '--reconcile', '--owner', '--name', '--template', '--path', '--project-title', '--public', '--private'}
    for argument in arguments:
        option = argument.split('=', 1)[0]
        if option in options:
            if option in seen:
                raise argparse.ArgumentError(None, f'Duplicate provisioning option: {option}')
            seen.add(option)
    parser = ProvisionArgumentParser(prog='ai-council provision', exit_on_error=False, allow_abbrev=False)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--apply', action='store_true')
    actions.add_argument('--status', action='store_true')
    actions.add_argument('--reconcile', action='store_true')
    parser.add_argument('--owner', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--template', required=True)
    parser.add_argument('--path', required=True)
    parser.add_argument('--project-title', default=None)
    visibility = parser.add_mutually_exclusive_group()
    visibility.add_argument('--public', action='store_true')
    visibility.add_argument('--private', action='store_true')
    args = parser.parse_args(arguments)
    request = {
        'owner': args.owner,
        'name': args.name,
        'repository': f'{args.owner}/{args.name}',
        'template': args.template,
        'visibility': 'public' if args.public else 'private',
        'path': args.path,
        'projectTitle': args.project_title or f'{args.name} Development',
    }
    validate_request(request)
    action = 'apply' if args.apply else 'reconcile' if args.reconcile else 'status' if args.status else 'preview'
    return action, request


def preview(request):
    validate_request(request)
    operations = [
        {'action': 'create-repository', 'repository': request['repository'], 'template': request['template'], 'visibility': request['visibility']},
        {'action': 'protect-default-branch', 'repository': request['repository'], 'requiredCheck': 'quality-gate'},
        {'action': 'create-project', 'owner': request['owner'], 'title': request['projectTitle']},
        {'action': 'configure-project', 'fields': ['Status', 'Iteration', 'Priority', 'Estimate']},
        {'action': 'clone-repository', 'path': request['path']},
        {'action': 'create-setup-pr', 'repository': request['repository'], 'humanMergeRequired': True},
    ]
    return {'schema': 1, 'action': 'preview', 'requestKey': request_key(request), 'request': dict(request), 'operations': operations, 'publication': 'not-attempted'}


def new_identity(request):
    nonce = secrets.token_hex(16)
    return {
        'requestKey': request_key(request),
        'nonce': nonce,
        'requestId': hashlib.sha256(canonical_request(request) + nonce.encode()).hexdigest(),
    }


def identity_for_request(request, journal_root):
    validate_request(request)
    path = journal_path(journal_root, request_key(request))
    if path.exists():
        journal = load_journal(journal_root, request_key(request))
        if canonical_request(journal['request']) != canonical_request(request):
            raise ProvisionError('Existing provisioning request differs')
        return {key: journal[key] for key in ('requestKey', 'nonce', 'requestId')}
    return new_identity(request)


def resource_markers(identity):
    request_id = identity['requestId']
    if not HEX64.fullmatch(request_id) or not HEX64.fullmatch(identity['requestKey']) or not NONCE.fullmatch(identity['nonce']):
        raise ProvisionError('Provisioning identity is invalid')
    return {
        'repositoryDescription': f'AI Council managed repository [request:{request_id}]',
        'rulesetName': f'AI Council protected main [request:{request_id}]',
        'projectTitle': f" [ai-council:{request_id}]",
        'setupBranch': f'chore/ai-council-provisioning-{request_id[:12]}',
        'prTitle': f'Configure AI Council delivery [request:{request_id}]',
    }


def secure_directory(path):
    path = pathlib.Path(path)
    if path.is_symlink():
        raise ProvisionError('Provisioning directory must not be a symlink')
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    details = path.lstat()
    if not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid():
        raise ProvisionError('Provisioning directory ownership or type is invalid')
    path.chmod(0o700)
    return path


def journal_path(root, key):
    if not isinstance(key, str) or not HEX64.fullmatch(key):
        raise ProvisionError('Provisioning request key is invalid')
    root = secure_directory(root)
    path = root / f'{key}.json'
    if path.is_symlink():
        raise ProvisionError('Provisioning journal must not be a symlink')
    return path


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def new_journal(identity, request):
    observed = utc_now()
    return {
        'schema': 1,
        'requestKey': identity['requestKey'], 'requestId': identity['requestId'], 'nonce': identity['nonce'],
        'request': dict(request), 'phase': 'validated', 'status': 'ready',
        'template': None,
        'accepted': {}, 'markerAbsence': [], 'transitions': [], 'error': None,
        'createdAt': observed, 'updatedAt': observed,
    }


def validate_journal(journal):
    required = {'schema', 'requestKey', 'requestId', 'nonce', 'request', 'phase', 'status', 'template', 'accepted', 'markerAbsence', 'transitions', 'error', 'createdAt', 'updatedAt'}
    if not isinstance(journal, dict) or set(journal) != required or journal.get('schema') != 1:
        raise ProvisionError('Provisioning journal schema is invalid')
    if not HEX64.fullmatch(journal['requestKey']) or not HEX64.fullmatch(journal['requestId']) or not NONCE.fullmatch(journal['nonce']):
        raise ProvisionError('Provisioning journal identity is invalid')
    if journal['phase'] not in PHASES or journal['status'] not in STATUSES:
        raise ProvisionError('Provisioning journal state is invalid')
    if not isinstance(journal['accepted'], dict) or not isinstance(journal['markerAbsence'], list) or not isinstance(journal['transitions'], list):
        raise ProvisionError('Provisioning journal collections are invalid')
    if len(journal['transitions']) > MAX_TRANSITIONS:
        raise ProvisionError('Provisioning journal transition bound exceeded')
    def inspect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str) or key in FORBIDDEN_JOURNAL_KEYS:
                    raise ProvisionError('Provisioning journal contains a forbidden credential field')
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)
    inspect(journal)
    encoded = json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode() + b'\n'
    if len(encoded) > MAX_JOURNAL_BYTES:
        raise ProvisionError('Provisioning journal exceeds its size bound')
    return journal


def compact_journal(journal):
    latest = {}
    for transition in journal['transitions']:
        latest[transition['phase']] = transition
    journal['transitions'] = list(latest.values())[-MAX_TRANSITIONS:]
    return journal


def write_journal(root, journal):
    journal['updatedAt'] = utc_now()
    if len(journal['transitions']) > MAX_TRANSITIONS:
        compact_journal(journal)
    if len(json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode()) + 1 > MAX_JOURNAL_BYTES:
        compact_journal(journal)
    validate_journal(journal)
    path = journal_path(root, journal['requestKey'])
    if path.exists() and (path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) != 0o600):
        raise ProvisionError('Provisioning journal ownership or permissions are invalid')
    body = json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode() + b'\n'
    temporary = path.with_suffix('.tmp')
    if temporary.exists() or temporary.is_symlink():
        raise ProvisionError('Provisioning journal temporary path is invalid')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(descriptor, 'wb', closefd=True) as output:
            output.write(body)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    path.chmod(0o600)
    return journal


def load_journal(root, key):
    path = journal_path(root, key)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(descriptor, 'rb', closefd=True) as source:
            details = os.fstat(source.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
                raise ProvisionError('Provisioning journal ownership or permissions are invalid')
            body = source.read(MAX_JOURNAL_BYTES + 1)
    except OSError as error:
        raise ProvisionError('Provisioning journal is unavailable') from error
    if len(body) > MAX_JOURNAL_BYTES:
        raise ProvisionError('Provisioning journal exceeds its size bound')
    try:
        journal = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProvisionError('Provisioning journal is malformed') from error
    return validate_journal(journal)


def advance_journal(journal, phase, accepted=None, at=None):
    if phase not in PHASES:
        raise ProvisionError('Provisioning phase is invalid')
    current = PHASES.index(journal['phase'])
    target = PHASES.index(phase)
    if target < current or target > current + 1:
        raise ProvisionError('Provisioning phases must advance in order')
    journal['phase'] = phase
    journal['status'] = 'awaiting-human-merge' if phase == 'awaiting-human-merge' else 'complete' if phase == 'complete' else 'running'
    journal['error'] = None
    if accepted:
        journal['accepted'].update(accepted)
    journal['transitions'].append({'at': at or utc_now(), 'phase': phase, 'status': journal['status']})
    journal['updatedAt'] = at or utc_now()
    return journal


def adopt_marker(journal, resource, request_id, present):
    if resource not in journal['markerAbsence'] or not present:
        raise ProvisionError('Provisioning marker adoption is not provable')
    if request_id != journal['requestId']:
        raise ProvisionError('Provisioning marker does not match the original request')
    journal['markerAbsence'].remove(resource)
    return journal


@contextlib.contextmanager
def target_locks(root, identity, request):
    names = [
        f"request-{identity['requestKey']}",
        'repository-' + hashlib.sha256(request['repository'].lower().encode()).hexdigest(),
        'path-' + hashlib.sha256(request['path'].encode()).hexdigest(),
    ]
    root = secure_directory(root)
    directory = secure_directory(root / 'locks')
    descriptors = []
    try:
        for name in sorted(set(names)):
            path = directory / f'{name}.lock'
            if path.is_symlink():
                raise ProvisionError('Provisioning lock must not be a symlink')
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            details = os.fstat(descriptor)
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid():
                os.close(descriptor)
                raise ProvisionError('Provisioning lock ownership or type is invalid')
            os.fchmod(descriptor, 0o600)
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            descriptors.append(descriptor)
        yield
    finally:
        for descriptor in reversed(descriptors):
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)


def git_environment():
    return {
        'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'never', 'GH_PROMPT_DISABLED': '1',
        'GIT_TRACE': '0', 'GIT_CURL_VERBOSE': '0', 'GIT_TRACE_PERFORMANCE': '0',
        'GH_HOST': 'github.com', 'GIT_OPTIONAL_LOCKS': '0',
        'GIT_CONFIG_COUNT': '3',
        'GIT_CONFIG_KEY_0': 'credential.helper', 'GIT_CONFIG_VALUE_0': '',
        'GIT_CONFIG_KEY_1': 'credential.helper', 'GIT_CONFIG_VALUE_1': '!gh auth git-credential',
        'GIT_CONFIG_KEY_2': 'credential.useHttpPath', 'GIT_CONFIG_VALUE_2': 'true',
    }


def bounded_nodes(connection):
    nodes = connection.get('nodes', []) if isinstance(connection, dict) else []
    page = connection.get('pageInfo', {}) if isinstance(connection, dict) else {}
    if not isinstance(nodes, list) or len(nodes) >= 100 or page.get('hasNextPage') is True:
        raise ProvisionError('Remote listing is incomplete or exceeds its bounded page')
    return nodes


class GitHubHost:
    def __init__(self, runner=None):
        self.runner = runner

    def run(self, arguments, input_data=None, git=False):
        if not isinstance(arguments, list) or not arguments or any(not isinstance(value, str) for value in arguments):
            raise ProvisionError('Host command is invalid')
        environment = git_environment() if git else {'GH_PROMPT_DISABLED': '1', 'GIT_TERMINAL_PROMPT': '0', 'GH_HOST': 'github.com'}
        try:
            if self.runner is None:
                result = subprocess.run(arguments, input=input_data, capture_output=True, text=True, timeout=30, env=dict(os.environ, **environment))
            else:
                result = self.runner(arguments, input_data, 30, environment)
        except subprocess.TimeoutExpired as error:
            raise ProvisionUncertain('GitHub operation timed out') from error
        except subprocess.CalledProcessError as error:
            result = error
        except OSError as error:
            raise ProvisionError('Host command is unavailable') from error
        stdout = result.stdout or ''
        stderr = result.stderr or ''
        if len(stdout) > MAX_COMMAND_OUTPUT or len(stderr) > MAX_COMMAND_OUTPUT:
            raise ProvisionError('Host command output exceeds its bound')
        if result.returncode:
            diagnostic = stdout + stderr
            if '429' in diagnostic or 'Retry-After' in diagnostic or 'rate limit' in diagnostic.lower():
                raise ProvisionRateLimited('GitHub rate limit requires later reconciliation')
            if re.search(r'\bHTTP\s+409\b', diagnostic, re.IGNORECASE):
                raise ProvisionNotReady('GitHub repository generation is not ready')
            if '404' in diagnostic:
                raise ProvisionNotFound('GitHub resource was not found')
            raise ProvisionError('GitHub operation failed')
        return stdout

    def call(self, arguments, input_data=None):
        body = self.run(arguments, input_data=input_data)
        if not body.strip():
            return {}
        try:
            return json.loads(body)
        except json.JSONDecodeError as error:
            raise ProvisionError('GitHub returned malformed JSON') from error

    def auth_scopes(self):
        body = self.run(['gh', 'api', '-i', '/user'])
        for line in body.splitlines():
            if line.lower().startswith('x-oauth-scopes:'):
                return {value.strip() for value in line.split(':', 1)[1].split(',') if value.strip()}
        return set()

    def owner_view(self, owner):
        owner_data = self.call(['gh', 'api', f'users/{urllib.parse.quote(owner, safe="")}'])
        current = self.call(['gh', 'api', '/user']) if owner_data.get('type') == 'User' else {}
        if owner_data.get('type') == 'User' and (
                current.get('node_id') != owner_data.get('node_id')
                or current.get('login', '').lower() != owner_data.get('login', '').lower()):
            raise ProvisionError('Requested owner must match the authenticated GitHub user')
        return {**owner_data, 'plan': current.get('plan', {})}

    def remote_head(self, repository, branch):
        payload = self.call(['gh', 'api', f'repos/{repository}/git/ref/heads/{urllib.parse.quote(branch, safe="")}'])
        head = payload.get('object', {}).get('sha')
        if not isinstance(head, str) or not HEX40.fullmatch(head):
            raise ProvisionError('Remote branch head is invalid')
        return head

    def remote_tree(self, repository, head):
        payload = self.call(['gh', 'api', f'repos/{repository}/git/commits/{head}'])
        tree = payload.get('tree', {}).get('sha')
        if not isinstance(tree, str) or not HEX40.fullmatch(tree):
            raise ProvisionError('Remote commit tree is invalid')
        return tree

    def repository_view(self, repository):
        try:
            payload = self.call(['gh', 'api', f'repos/{repository}'])
        except ProvisionNotFound:
            return None
        if not isinstance(payload, dict):
            raise ProvisionError('Repository response is invalid')
        branch = payload.get('default_branch')
        if isinstance(branch, str) and branch:
            payload['head'] = self.remote_head(repository, branch)
            payload['tree'] = self.remote_tree(repository, payload['head'])
        return payload

    def template_view(self, template):
        payload = self.repository_view(template)
        if not payload:
            raise ProvisionError('Template repository is unavailable')
        return payload

    def find_repository(self, request, identity):
        repository = self.repository_view(request['repository'])
        if repository is None:
            return None
        expected = resource_markers(identity)['repositoryDescription']
        if (repository.get('full_name', '').lower() != request['repository'].lower()
                or repository.get('description') != expected
                or not isinstance(repository.get('node_id'), str)
                or repository.get('default_branch') != 'main'
                or not HEX40.fullmatch(repository.get('head', ''))
                or not HEX40.fullmatch(repository.get('tree', ''))):
            raise ProvisionError('Existing repository identity conflicts with the request')
        return repository

    def create_repository(self, request, identity):
        markers = resource_markers(identity)
        arguments = ['gh', 'repo', 'create', request['repository'], f"--{request['visibility']}", '--template', request['template'], '--description', markers['repositoryDescription']]
        self.run(arguments)
        for attempt in range(10):
            try:
                repository = self.repository_view(request['repository'])
            except ProvisionNotFound as error:
                raise ProvisionUncertain('Created repository requires exact reconciliation') from error
            except ProvisionNotReady:
                if attempt < 9:
                    time.sleep(1)
                continue
            if repository is None:
                raise ProvisionUncertain('Created repository requires exact reconciliation')
            if (repository.get('description') == markers['repositoryDescription']
                    and HEX40.fullmatch(repository.get('head', '')) and HEX40.fullmatch(repository.get('tree', ''))):
                return repository
            raise ProvisionUncertain('Created repository requires exact reconciliation')
        raise ProvisionUncertain('Created repository requires exact reconciliation')

    def protect_repository(self, repository, identity, template):
        branch = repository.get('default_branch')
        if not isinstance(branch, str) or not branch:
            raise ProvisionError('Repository default branch is unavailable')
        if repository.get('tree') != template['tree']:
            raise ProvisionError('Generated repository does not match the preflight template tree')
        payload = ruleset_payload(branch, identity)
        self.call(['gh', 'api', '--method', 'POST', f'repos/{repository["full_name"]}/rulesets', '--input', '-'], json.dumps(payload))
        found = self.find_ruleset(repository, identity)
        if found is None:
            raise ProvisionUncertain('Created ruleset requires exact reconciliation')
        return found

    def find_ruleset(self, repository, identity):
        repository_name = repository['full_name']
        rulesets = self.call(['gh', 'api', f'repos/{repository_name}/rulesets'])
        if not isinstance(rulesets, list) or len(rulesets) >= 100:
            raise ProvisionError('Ruleset listing is incomplete or exceeds its bounded page')
        marker = resource_markers(identity)['rulesetName']
        matches = [item for item in rulesets if item.get('name') == marker]
        if len(matches) > 1:
            raise ProvisionError('Ruleset marker is ambiguous')
        if not matches:
            return None
        identifier = matches[0].get('id')
        if not isinstance(identifier, (str, int)) or isinstance(identifier, bool):
            raise ProvisionError('Ruleset identity is invalid')
        found = self.call(['gh', 'api', f'repos/{repository_name}/rulesets/{identifier}'])
        if not ruleset_matches(found, repository['default_branch'], identity):
            raise ProvisionError('Existing ruleset does not match the protected baseline')
        return found

    def graphql(self, query, variables):
        response = self.call(['gh', 'api', 'graphql', '--input', '-'], json.dumps({'query': query, 'variables': variables}, separators=(',', ':')))
        if response.get('errors') or not isinstance(response.get('data'), dict):
            raise ProvisionError('GitHub GraphQL operation failed')
        return response['data']

    def create_project(self, request, identity):
        owner = self.owner_view(request['owner'])
        query = 'mutation($ownerId:ID!,$title:String!){createProjectV2(input:{ownerId:$ownerId,title:$title}){projectV2{id number title url}}}'
        data = self.graphql(query, {'ownerId': owner['node_id'], 'title': request['projectTitle'] + resource_markers(identity)['projectTitle']})
        project = data.get('createProjectV2', {}).get('projectV2')
        expected_title = request['projectTitle'] + resource_markers(identity)['projectTitle']
        if (not isinstance(project, dict) or not isinstance(project.get('id'), str)
                or not isinstance(project.get('number'), int) or project.get('title') != expected_title):
            raise ProvisionUncertain('Created Project requires exact reconciliation')
        found = self.find_project(request, identity)
        if found is None or found.get('id') != project['id'] or found.get('number') != project['number']:
            raise ProvisionUncertain('Created Project requires exact reconciliation')
        return project

    def find_project(self, request, identity):
        owner = self.owner_view(request['owner'])
        query = 'query($login:String!){user(login:$login){projectsV2(first:100){nodes{id number title} pageInfo{hasNextPage endCursor}}}}' if owner['type'] == 'User' else 'query($login:String!){organization(login:$login){projectsV2(first:100){nodes{id number title} pageInfo{hasNextPage endCursor}}}}'
        data = self.graphql(query, {'login': request['owner']})
        owner_result = data.get('user', data.get('organization'))
        if not isinstance(owner_result, dict):
            raise ProvisionError('Project owner listing is unavailable')
        nodes = bounded_nodes(owner_result.get('projectsV2', {}))
        marker = request['projectTitle'] + resource_markers(identity)['projectTitle']
        matches = [project for project in nodes if project.get('title') == marker]
        if len(matches) > 1:
            raise ProvisionError('Project marker is ambiguous')
        return matches[0] if matches else None

    def project_state(self, project):
        query = 'query($projectId:ID!,$repositoryId:ID!){node(id:$projectId){... on ProjectV2{fields(first:100){nodes{... on ProjectV2Field{id name dataType} ... on ProjectV2SingleSelectField{id name dataType options{id name}} ... on ProjectV2IterationField{id name dataType configuration{duration}}} pageInfo{hasNextPage endCursor}}}} repository:node(id:$repositoryId){... on Repository{projectsV2(first:100){nodes{id} pageInfo{hasNextPage endCursor}}}}}'
        data = self.graphql(query, {'projectId': project['id'], 'repositoryId': project['repositoryId']})
        if not isinstance(data.get('node'), dict) or not isinstance(data.get('repository'), dict):
            raise ProvisionError('Project or repository response is unavailable')
        fields = bounded_nodes(data['node'].get('fields', {}))
        linked_projects = bounded_nodes(data['repository'].get('projectsV2', {}))
        linked = project['id'] in {
            item.get('id') for item in linked_projects
            if isinstance(item, dict)
        }
        if not isinstance(fields, list) or any(not isinstance(field, dict) for field in fields):
            raise ProvisionError('Project field response is invalid')
        return {'fields': fields, 'linked': linked}

    def configure_project(self, project, identity, progress=None):
        progress = progress or (lambda event, resource, value=None: None)
        create = 'mutation($projectId:ID!,$name:String!,$dataType:ProjectV2CustomFieldType!,$singleSelectOptions:[ProjectV2SingleSelectFieldOptionInput!],$iterationConfiguration:ProjectV2IterationFieldConfigurationInput){createProjectV2Field(input:{projectId:$projectId,name:$name,dataType:$dataType,singleSelectOptions:$singleSelectOptions,iterationConfiguration:$iterationConfiguration}){projectV2Field{... on ProjectV2Field{id name dataType}}}}'
        update = 'mutation($fieldId:ID!,$singleSelectOptions:[ProjectV2SingleSelectFieldOptionInput!]){updateProjectV2Field(input:{fieldId:$fieldId,singleSelectOptions:$singleSelectOptions}){projectV2Field{... on ProjectV2SingleSelectField{id name dataType options{id name}}}}}'
        state = self.project_state(project)
        for definition in project_definitions():
            name, data_type, options, iteration = definition
            fields = fields_by_name(state['fields'])
            field = fields.get(name)
            if field is None:
                progress('absence', f'project-field:{name}')
                self.graphql(create, {
                    'projectId': project['id'], 'name': name, 'dataType': data_type,
                    'singleSelectOptions': options, 'iterationConfiguration': iteration,
                })
                state = self.project_state(project)
                field = fields_by_name(state['fields']).get(name)
                if field is None:
                    raise ProvisionUncertain(f'Project field {name} requires exact reconciliation')
            missing = validate_project_field(field, definition)
            if missing:
                progress('absence', f'project-options:{name}')
                existing = {option.get('name'): option for option in field.get('options', [])}
                definitions = {option['name']: option for option in options}
                all_options = [definitions[option_name] for option_name in list(existing) + missing]
                self.graphql(update, {'fieldId': field['id'], 'singleSelectOptions': all_options})
                state = self.project_state(project)
                field = fields_by_name(state['fields']).get(name)
                if field is None or validate_project_field(field, definition):
                    raise ProvisionUncertain(f'Project options {name} require exact reconciliation')
            progress('accepted', f'project-field:{name}', field)
        if not state['linked']:
            progress('absence', 'project-link')
            link = 'mutation($projectId:ID!,$repositoryId:ID!){linkProjectV2ToRepository(input:{projectId:$projectId,repositoryId:$repositoryId}){repository{id}}}'
            self.graphql(link, {'projectId': project['id'], 'repositoryId': project['repositoryId']})
            state = self.project_state(project)
            if not state['linked']:
                raise ProvisionUncertain('Project link requires exact reconciliation')
        progress('accepted', 'project-link', True)
        return {'project': project, 'fields': state['fields'], 'linked': True}

    def find_setup_head(self, identity, clone):
        branch = resource_markers(identity)['setupBranch']
        return git_output(clone['path'], 'rev-parse', '--verify', f'refs/heads/{branch}')

    def find_pull_request(self, request, identity):
        markers = resource_markers(identity)
        fields = 'number,url,title,body,headRefName,baseRefName,headRefOid,state,mergedAt,mergeCommit'
        pulls = self.call([
            'gh', 'pr', 'list', '--repo', request['repository'], '--head', markers['setupBranch'],
            '--base', 'main', '--state', 'all', '--limit', '100', '--json', fields,
        ])
        if not isinstance(pulls, list) or len(pulls) >= 100:
            raise ProvisionError('Setup PR listing is incomplete or exceeds its bounded page')
        matches = [pr for pr in pulls if pr.get('title') == markers['prTitle'] and pr.get('body') == f'Provisioning request {identity["requestId"]}']
        if len(matches) > 1:
            raise ProvisionError('Setup PR marker is ambiguous')
        if not matches:
            return None
        pr = matches[0]
        expected_url = f'https://github.com/{request["repository"]}/pull/{pr.get("number")}'
        if (not isinstance(pr.get('number'), int) or pr.get('url') != expected_url
                or pr.get('headRefName') != markers['setupBranch'] or pr.get('baseRefName') != 'main'
                or not HEX40.fullmatch(pr.get('headRefOid', '')) or pr.get('state') not in ('OPEN', 'MERGED')):
            raise ProvisionError('Setup PR identity conflicts with the request')
        return pr

    def find_clone(self, request, expected_head):
        path = pathlib.Path(request['path'])
        if path.is_symlink():
            raise ProvisionError('Clone path must not be a symlink')
        if not path.exists():
            return None
        if not path.is_dir():
            raise ProvisionError('Clone path is not a directory')
        if not (path / '.git').exists():
            if any(path.iterdir()):
                raise ProvisionError('Clone path is occupied or unrelated')
            return None
        if (path / '.git').is_symlink():
            raise ProvisionError('Clone Git directory must not be a symlink')
        remote = git_output(path, 'remote', 'get-url', 'origin')
        branch = git_output(path, 'branch', '--show-current')
        head = git_output(path, 'rev-parse', 'HEAD')
        expected_remote = f'https://github.com/{request["repository"]}.git'
        if remote != expected_remote or branch != 'main' or head != expected_head:
            raise ProvisionError('Existing clone identity conflicts with the request')
        if git_output(path, 'status', '--porcelain'):
            raise ProvisionError('Existing clone has unrelated or uncommitted changes')
        return {'path': str(path), 'head': head, 'remote': remote, 'defaultBranch': branch}

    def clone_repository(self, request, identity):
        path = pathlib.Path(request['path'])
        if path.is_symlink():
            raise ProvisionError('Clone path must not be a symlink')
        if path.exists() and any(path.iterdir()):
            raise ProvisionError('Clone path is occupied or unrelated')
        self.run(['gh', 'repo', 'clone', request['repository'], str(path), '--', '--quiet'], git=True)
        if not (path / '.git').exists():
            raise ProvisionUncertain('Clone requires exact local reconciliation')
        expected_remote = f'https://github.com/{request["repository"]}.git'
        remote = git_output(path, 'remote', 'get-url', 'origin')
        branch = git_output(path, 'branch', '--show-current')
        head = git_output(path, 'rev-parse', 'HEAD')
        if remote != expected_remote or branch != 'main' or not HEX40.fullmatch(head):
            raise ProvisionUncertain('Clone identity requires exact reconciliation')
        return {'path': str(path), 'head': head, 'remote': remote, 'defaultBranch': branch}

    def setup_pull_request(self, request, identity, clone):
        path = pathlib.Path(clone['path'])
        branch = resource_markers(identity)['setupBranch']
        current = git_output(path, 'branch', '--show-current')
        try:
            existing_head = git_output(path, 'rev-parse', '--verify', f'refs/heads/{branch}')
        except ProvisionError:
            existing_head = None
        if existing_head is None:
            if current != clone.get('defaultBranch', 'main') or git_output(path, 'rev-parse', 'HEAD') != clone['head']:
                raise ProvisionError('Clone base conflicts with the setup branch')
            git_output(path, 'switch', '-c', branch)
        else:
            if (git_output(path, 'rev-parse', f'{branch}^') != clone['head']
                    or git_output(path, 'status', '--porcelain')):
                raise ProvisionError('Existing setup branch or clone changes conflict with provisioning')
            if current != branch:
                git_output(path, 'switch', branch)
        if git_output(path, 'status', '--porcelain', '--', '.ai/council/project.json'):
            if existing_head is not None:
                raise ProvisionError('Existing setup branch has unaccepted configuration changes')
            git_output(path, 'add', '.ai/council/project.json')
            git_output(path, '-c', 'user.name=AI Council Provisioner', '-c', 'user.email=ai-council@localhost', 'commit', '-m', 'Configure AI Council delivery')
        head = git_output(path, 'rev-parse', 'HEAD')
        if head == clone['head'] or git_output(path, 'rev-parse', 'HEAD^') != clone['head']:
            raise ProvisionError('Setup branch must contain exactly one generated configuration commit')
        try:
            remote_before = self.remote_head(request['repository'], branch)
        except ProvisionNotFound:
            remote_before = None
        if remote_before is None:
            try:
                self.run(['git', '-C', str(path), '-c', 'credential.helper=', '-c', 'credential.helper=!gh auth git-credential', '-c', 'credential.useHttpPath=true', 'push', '-u', 'origin', branch], git=True)
            except ProvisionError as push_error:
                remote = self.remote_head(request['repository'], branch)
                if remote != head:
                    raise ProvisionUncertain('Setup push requires exact reconciliation') from push_error
        elif remote_before != head:
            raise ProvisionError('Remote setup branch conflicts with the generated head')
        remote = self.remote_head(request['repository'], branch)
        if remote != head:
            raise ProvisionUncertain('Setup push requires exact reconciliation')
        markers = resource_markers(identity)
        try:
            created = self.run(['gh', 'pr', 'create', '--repo', request['repository'], '--base', 'main', '--head', branch, '--title', markers['prTitle'], '--body', f'Provisioning request {identity["requestId"]}']).strip()
        except ProvisionRateLimited:
            raise
        except ProvisionError as error:
            raise ProvisionUncertain('Setup PR creation requires exact reconciliation') from error
        if not re.fullmatch(rf'https://github\.com/{re.escape(request["repository"])}/pull/[0-9]+', created):
            raise ProvisionError('Setup PR returned an unexpected identity')
        current = self.call(['gh', 'pr', 'view', created, '--json', 'number,url,headRefName,baseRefName,headRefOid,state'])
        if (not isinstance(current.get('number'), int) or current.get('url') != created
                or current.get('headRefName') != branch or current.get('baseRefName') != 'main'
                or current.get('headRefOid') != head or current.get('state') != 'OPEN'):
            raise ProvisionUncertain('Setup PR requires exact reconciliation')
        return current


def git_output(path, *arguments):
    try:
        result = subprocess.run(['git', '-C', str(path), *arguments], check=True, capture_output=True, text=True, timeout=30, env=dict(os.environ, GIT_OPTIONAL_LOCKS='0'))
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as error:
        raise ProvisionError('Local Git operation failed or conflicts with provisioning') from error
    return result.stdout.strip()


def preflight(host, request, identity=None):
    validate_request(request)
    validate_clone_destination(request['path'])
    scopes = host.auth_scopes()
    required = {'project'}
    if request['visibility'] == 'private':
        required.add('repo')
    if not required.issubset(scopes):
        raise ProvisionError('Host GitHub authentication lacks required repository or Project scope')
    owner = host.owner_view(request['owner'])
    if owner.get('type') != 'User':
        raise ProvisionError('M1 supports user owners only; organization provisioning is disabled')
    template = host.template_view(request['template'])
    if template.get('is_template') is not True or not isinstance(template.get('node_id'), str) or not template.get('node_id'):
        raise ProvisionError('Source repository is not an exact GitHub template')
    if not isinstance(template.get('head'), str) or not HEX40.fullmatch(template['head']):
        raise ProvisionError('Template head is unavailable')
    if not isinstance(template.get('tree'), str) or not HEX40.fullmatch(template['tree']):
        raise ProvisionError('Template tree is unavailable')
    plan = owner.get('plan', {}).get('name', '')
    if request['visibility'] == 'private' and plan.lower() not in ('pro', 'team', 'enterprise', 'enterprise cloud'):
        raise ProvisionError('Private repository rulesets require a supported GitHub plan')
    existing = host.repository_view(request['repository'])
    if existing is not None:
        raise ProvisionError('Target repository already exists')
    if identity is not None and host.find_project(request, identity) is not None:
        raise ProvisionError('Project marker existed before provisioning')
    return {'owner': owner, 'template': template}


def ruleset_payload(branch, identity):
    return {
        'name': resource_markers(identity)['rulesetName'], 'target': 'branch', 'enforcement': 'active',
        'conditions': {'ref_name': {'include': [f'refs/heads/{branch}'], 'exclude': []}},
        'rules': [
            {'type': 'pull_request', 'parameters': {
                'allowed_merge_methods': ['merge', 'squash', 'rebase'],
                'dismiss_stale_reviews_on_push': True,
                'require_code_owner_review': False,
                'require_extra_approval_for_unattributed_changes': True,
                'require_last_push_approval': False,
                'required_approving_review_count': 0,
                'required_review_thread_resolution': True,
                'required_reviewers': [],
            }},
            {'type': 'required_status_checks', 'parameters': {
                'required_status_checks': [{'context': 'quality-gate'}],
                'strict_required_status_checks_policy': True,
                'do_not_enforce_on_create': False,
            }},
            {'type': 'non_fast_forward'}, {'type': 'deletion'},
        ],
    }


def project_definitions():
    today = datetime.date.today().isoformat()
    return [
        ('Status', 'SINGLE_SELECT', [
            {'name': 'Todo', 'color': 'GRAY', 'description': 'Work not started'},
            {'name': 'In Progress', 'color': 'BLUE', 'description': 'Work in progress'},
            {'name': 'Review', 'color': 'PURPLE', 'description': 'Ready for review'},
            {'name': 'Blocked', 'color': 'RED', 'description': 'Blocked by another item or decision'},
            {'name': 'Done', 'color': 'GREEN', 'description': 'Work completed'},
        ], None),
        ('Iteration', 'ITERATION', None, {'startDate': today, 'duration': 14, 'iterations': [{'startDate': today, 'duration': 14, 'title': 'Iteration 1'}]}),
        ('Priority', 'SINGLE_SELECT', [
            {'name': 'High', 'color': 'RED', 'description': 'High priority'},
            {'name': 'Medium', 'color': 'YELLOW', 'description': 'Medium priority'},
            {'name': 'Low', 'color': 'GRAY', 'description': 'Low priority'},
        ], None),
        ('Estimate', 'NUMBER', None, None),
    ]


def fields_by_name(fields):
    result = {}
    for field in fields:
        name = field.get('name')
        if not isinstance(name, str) or not name or name in result:
            raise ProvisionError('Project field identity is invalid or ambiguous')
        result[name] = field
    return result


def validate_project_field(field, definition):
    name, data_type, options, iteration = definition
    if not isinstance(field.get('id'), str) or not field['id'] or field.get('dataType') != data_type:
        raise ProvisionError(f'Project field {name} has a conflicting identity or type')
    if options is not None:
        actual = {}
        for option in field.get('options', []):
            option_name = option.get('name')
            if not isinstance(option.get('id'), str) or not option['id'] or option_name in actual:
                raise ProvisionError(f'Project field {name} has invalid or ambiguous options')
            actual[option_name] = option
        return [option['name'] for option in options if option['name'] not in actual]
    if data_type == 'ITERATION' and field.get('configuration', {}).get('duration') != iteration['duration']:
        raise ProvisionError('Project Iteration field does not use the required 14-day cadence')
    return []


def ruleset_matches(found, branch, identity):
    expected = ruleset_payload(branch, identity)
    if (any(found.get(key) != expected[key] for key in ('name', 'target', 'enforcement', 'conditions'))
            or found.get('bypass_actors', [])):
        return False
    rules = found.get('rules', [])
    if not isinstance(rules, list) or any(not isinstance(rule, dict) for rule in rules):
        return False
    by_type = {}
    for rule in rules:
        if rule.get('type') in by_type:
            return False
        by_type[rule.get('type')] = rule
    if set(by_type) != {'pull_request', 'required_status_checks', 'non_fast_forward', 'deletion'}:
        return False
    pull = by_type['pull_request'].get('parameters', {})
    if (pull.get('required_approving_review_count') != 0
            or pull.get('required_review_thread_resolution') is not True):
        return False
    checks = by_type['required_status_checks'].get('parameters', {}).get('required_status_checks', [])
    return (
        len(checks) == 1 and checks[0].get('context') == 'quality-gate'
        and by_type['non_fast_forward'].get('parameters', {}) in ({}, None)
        and by_type['deletion'].get('parameters', {}) in ({}, None)
    )


def delivery_config(request, project, fields):
    by_name = {field.get('name'): field for field in fields if isinstance(field, dict)}
    required = ('Status', 'Iteration', 'Priority', 'Estimate')
    if any(name not in by_name for name in required):
        raise ProvisionError('Project fields are incomplete')
    status = by_name['Status']
    options = status.get('options', [])
    option_ids = {option.get('name'): option.get('id') for option in options if isinstance(option, dict)}
    expected = ['Todo', 'In Progress', 'Review', 'Blocked', 'Done']
    if any(not option_ids.get(name) for name in expected):
        raise ProvisionError('Project Status options are incomplete')
    categories = {
        'todo': [option_ids['Todo']], 'inProgress': [option_ids['In Progress']],
        'review': [option_ids['Review']], 'blocked': [option_ids['Blocked']], 'done': [option_ids['Done']],
    }
    return {
        'version': 1, 'repository': request['repository'], 'authStatus': 'pending-app',
        'project': {'ownerType': 'user', 'owner': request['owner'], 'number': project['number'], 'id': project['id']},
        'fields': {
            'status': {'id': status['id'], 'categories': categories},
            'iteration': {'id': by_name['Iteration']['id']},
            'priority': {'id': by_name['Priority']['id']},
            'estimate': {'id': by_name['Estimate']['id']},
        },
        'selectedIterationId': None,
        'eligibility': {'includePullRequests': False, 'includeDrafts': False, 'excludeParents': True, 'excludeLabels': []},
        'calendar': {'timezone': 'UTC', 'workdays': [1, 2, 3, 4, 5], 'holidays': []},
        'refresh': {'staleAfterSeconds': 900, 'maxItems': 2000},
    }


def write_delivery_config(clone, delivery):
    path = pathlib.Path(clone['path'])
    current = path
    for part in ('.ai', 'council', 'project.json'):
        current = current / part
        if current.is_symlink():
            raise ProvisionError('Project configuration must not follow symlinks')
    config_path = current
    existing = {'schema': 1, 'profile': 'python', 'test_command': DEFAULT_TEST_COMMAND}
    if config_path.exists():
        try:
            descriptor = os.open(config_path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
            with os.fdopen(descriptor, 'rb', closefd=True) as source:
                if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                    raise ProvisionError('Project configuration must be a regular file')
                body = source.read(1024 * 1024 + 1)
        except OSError as error:
            raise ProvisionError('Project configuration is unavailable') from error
        if len(body) > 1024 * 1024:
            raise ProvisionError('Project configuration is too large')
        try:
            existing = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ProvisionError('Project configuration is malformed') from error
        if not isinstance(existing, dict):
            raise ProvisionError('Project configuration must be an object')
    config_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    current = path
    for part in ('.ai', 'council', 'project.json'):
        current = current / part
        if current.is_symlink():
            raise ProvisionError('Project configuration must not follow symlinks')
    existing['delivery'] = delivery
    temporary = config_path.with_suffix('.tmp')
    if temporary.exists() or temporary.is_symlink():
        raise ProvisionError('Project configuration temporary path is invalid')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', closefd=True) as output:
            json.dump(existing, output, indent=2, ensure_ascii=True)
            output.write('\n')
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, config_path)
    finally:
        if temporary.exists():
            temporary.unlink()
    config_path.chmod(0o600)
    return config_path


def selected_fields(value, *names):
    if not isinstance(value, dict):
        raise ProvisionError('Accepted resource must be an object')
    return {name: value[name] for name in names if name in value}


def accepted_repository(repository):
    return selected_fields(repository, 'node_id', 'full_name', 'default_branch', 'head', 'tree', 'description')


def accepted_project(project):
    return selected_fields(project, 'id', 'number', 'title', 'url', 'repositoryId')


def accepted_pr(pr):
    return selected_fields(pr, 'number', 'url', 'title', 'body', 'headRefName', 'baseRefName', 'headRefOid', 'state', 'mergedAt', 'mergeCommit', 'headSha', 'base')


def sanitize_project_field(field):
    result = selected_fields(field, 'id', 'name', 'dataType')
    if 'options' in field:
        result['options'] = [selected_fields(option, 'id', 'name') for option in field['options']]
    if 'configuration' in field:
        result['configuration'] = selected_fields(field['configuration'], 'duration')
    return result


def sanitize_project_config(configured):
    required = {definition[0] for definition in project_definitions()}
    fields = [sanitize_project_field(field) for field in configured['fields'] if field.get('name') in required]
    return {'project': accepted_project(configured['project']), 'fields': fields, 'linked': configured.get('linked') is True}


def record_project_progress(journal, identity, event, resource, value=None, journal_root=None):
    if event == 'absence':
        if resource not in journal['markerAbsence']:
            journal['markerAbsence'].append(resource)
    elif event == 'accepted':
        resources = [resource]
        if resource.startswith('project-field:'):
            resources.append('project-options:' + resource.split(':', 1)[1])
        for accepted_resource in resources:
            if accepted_resource in journal['markerAbsence']:
                adopt_marker(journal, accepted_resource, identity['requestId'], True)
        parts = journal['accepted'].setdefault('projectParts', {'fields': {}, 'linked': False})
        if resource.startswith('project-field:'):
            name = resource.split(':', 1)[1]
            previous = parts['fields'].get(name)
            if previous is not None and previous.get('id') != value.get('id'):
                raise ProvisionError(f'Project field {name} was recreated or changed unexpectedly')
            parts['fields'][name] = sanitize_project_field(value)
        elif resource == 'project-link' and value is True:
            parts['linked'] = True
    else:
        raise ProvisionError('Project journal event is invalid')
    if journal_root is not None:
        write_journal(journal_root, journal)
    return journal


def reconcile_project_configuration(host, request, identity, journal):
    project = journal['accepted'].get('project')
    if project is None or 'projectConfig' in journal['accepted']:
        return journal
    if not any(resource.startswith('project-') for resource in journal['markerAbsence']):
        return journal
    state = host.project_state(project)
    fields = fields_by_name(state['fields'])
    for resource in list(journal['markerAbsence']):
        if resource.startswith(('project-field:', 'project-options:')):
            name = resource.split(':', 1)[1]
            definition = next(item for item in project_definitions() if item[0] == name)
            field = fields.get(name)
            if field is not None and not validate_project_field(field, definition):
                record_project_progress(journal, identity, 'accepted', f'project-field:{name}', field)
        elif resource == 'project-link' and state['linked']:
            record_project_progress(journal, identity, 'accepted', resource, True)
    complete_fields = []
    for definition in project_definitions():
        field = fields.get(definition[0])
        if field is None or validate_project_field(field, definition):
            return journal
        complete_fields.append(field)
    if not state['linked']:
        return journal
    configured = {'project': project, 'fields': complete_fields, 'linked': True}
    delivery = delivery_config(request, project, configured['fields'])
    advance_journal(journal, 'project-configured', {'projectConfig': configured, 'delivery': delivery})
    return journal


def backfill_tree_ids(host, request, journal):
    template = journal.get('template')
    if isinstance(template, dict) and HEX40.fullmatch(template.get('head', '')):
        if template.get('tree') is None:
            template['tree'] = host.remote_tree(request['template'], template['head'])
        if not HEX40.fullmatch(template.get('tree', '')):
            raise ProvisionError('Journaled template tree is invalid')
    repository = journal['accepted'].get('repository')
    if isinstance(repository, dict) and HEX40.fullmatch(repository.get('head', '')):
        if repository.get('tree') is None:
            repository['tree'] = host.remote_tree(request['repository'], repository['head'])
        if not HEX40.fullmatch(repository.get('tree', '')):
            raise ProvisionError('Journaled repository tree is invalid')
    if isinstance(template, dict) and isinstance(repository, dict) and template.get('tree') != repository.get('tree'):
        raise ProvisionError('Accepted repository tree differs from the reviewed template tree')
    return journal


def reconcile_resources(host, request, identity, journal):
    journal = backfill_tree_ids(host, request, journal)
    markers = resource_markers(identity)
    if 'repository' in journal['markerAbsence'] and 'repository' not in journal['accepted']:
        found = host.find_repository(request, identity)
        if found is not None:
            if found.get('tree') != journal['template']['tree']:
                raise ProvisionError('Recovered repository tree differs from the reviewed template tree')
            adopt_marker(journal, 'repository', identity['requestId'], True)
            advance_journal(journal, 'repository-created', {'repository': accepted_repository(found)})
    if 'ruleset' in journal['markerAbsence'] and 'repository' in journal['accepted'] and 'ruleset' not in journal['accepted']:
        found = host.find_ruleset(journal['accepted']['repository'], identity)
        if found is not None:
            adopt_marker(journal, 'ruleset', identity['requestId'], True)
            advance_journal(journal, 'repository-protected', {'ruleset': selected_fields(found, 'id', 'name')})
    if 'project' in journal['markerAbsence'] and 'project' not in journal['accepted']:
        found = host.find_project(request, identity)
        if found is not None:
            adopt_marker(journal, 'project', identity['requestId'], True)
            found['repositoryId'] = journal['accepted']['repository']['node_id']
            advance_journal(journal, 'project-created', {'project': accepted_project(found)})
    journal = reconcile_project_configuration(host, request, identity, journal)
    if 'clone' in journal['markerAbsence'] and 'clone' not in journal['accepted'] and 'projectConfig' in journal['accepted']:
        found = host.find_clone(request, journal['accepted']['repository']['head'])
        if found is not None:
            adopt_marker(journal, 'clone', identity['requestId'], True)
            advance_journal(journal, 'cloned', {'clone': selected_fields(found, 'path', 'head', 'remote', 'defaultBranch')})
    if 'setup-pr' in journal['markerAbsence'] and 'pr' not in journal['accepted']:
        found = host.find_pull_request(request, identity)
        if found is not None:
            clone = journal['accepted'].get('clone')
            if clone is None or found.get('headRefOid') != host.find_setup_head(identity, clone):
                raise ProvisionError('Setup PR head does not match the generated local setup commit')
            adopt_marker(journal, 'setup-pr', identity['requestId'], True)
            advance_journal(journal, 'setup-pr-created', {'pr': accepted_pr(found)})
            advance_journal(journal, 'awaiting-human-merge')
    return journal


def refresh_setup_status(host, request, identity, journal):
    accepted = journal['accepted'].get('pr')
    if accepted is None or journal['phase'] not in ('setup-pr-created', 'awaiting-human-merge', 'complete'):
        return journal
    current = host.find_pull_request(request, identity)
    if (current is None or current.get('number') != accepted.get('number') or current.get('url') != accepted.get('url')
            or current.get('headRefOid') != accepted.get('headRefOid')):
        raise ProvisionError('Setup PR no longer matches the accepted identity')
    journal['accepted']['pr'] = accepted_pr(current)
    if current.get('state') == 'MERGED':
        merge = current.get('mergeCommit', {})
        if not isinstance(merge, dict) or not HEX40.fullmatch(merge.get('oid', '')):
            raise ProvisionError('Merged setup PR has no exact merge commit')
        if journal['phase'] == 'setup-pr-created':
            advance_journal(journal, 'awaiting-human-merge')
        if journal['phase'] == 'awaiting-human-merge':
            advance_journal(journal, 'complete', {'merge': {'oid': merge['oid']}})
    elif current.get('state') != 'OPEN':
        raise ProvisionError('Setup PR is closed without a verified merge')
    return journal


def provision(request, action='preview', host=None, journal_root=None):
    validate_request(request)
    if action == 'preview':
        return preview(request)
    if action not in ('apply', 'status', 'reconcile'):
        raise ProvisionError('Provisioning action is invalid')
    host = host or GitHubHost()
    journal_root = journal_root or pathlib.Path.home() / '.config/ai-council/provisioning'
    lock_identity = {'requestKey': request_key(request)}
    with target_locks(journal_root, lock_identity, request):
        identity = identity_for_request(request, journal_root)
        path = journal_path(journal_root, identity['requestKey'])
        journal = load_journal(journal_root, identity['requestKey']) if path.exists() else new_journal(identity, request)
        if action in ('status', 'reconcile'):
            journal = reconcile_resources(host, request, identity, journal)
            journal = refresh_setup_status(host, request, identity, journal)
            return write_journal(journal_root, journal)
        try:
            if journal['phase'] == 'awaiting-human-merge' or journal['phase'] == 'complete':
                return journal
            journal = reconcile_resources(host, request, identity, journal)
            journal = refresh_setup_status(host, request, identity, journal)
            if journal['phase'] in ('awaiting-human-merge', 'complete'):
                return write_journal(journal_root, journal)
            if journal['phase'] == 'validated' and 'repository' not in journal['accepted']:
                evidence = preflight(host, request, identity)
                journal['template'] = {
                    'node_id': evidence['template']['node_id'], 'head': evidence['template']['head'], 'tree': evidence['template']['tree'],
                }
                journal['markerAbsence'] = ['repository', 'ruleset', 'project', 'clone', 'setup-pr']
                write_journal(journal_root, journal)
            if 'repository' not in journal['accepted']:
                repository = host.create_repository(request, identity)
                if repository.get('tree') != journal['template']['tree']:
                    raise ProvisionError('Generated repository does not match the preflight template tree')
                advance_journal(journal, 'repository-created', {'repository': accepted_repository(repository)})
                write_journal(journal_root, journal)
            repository = journal['accepted'].get('repository')
            if repository is None:
                journal = reconcile_resources(host, request, identity, journal)
                repository = journal['accepted'].get('repository')
            if repository is None:
                raise ProvisionUncertain('Repository creation requires reconciliation')
            if repository.get('tree') != journal['template']['tree']:
                raise ProvisionError('Generated repository does not match the preflight template tree')
            if 'ruleset' not in journal['accepted']:
                ruleset = host.protect_repository(repository, identity, journal['template'])
                advance_journal(journal, 'repository-protected', {'ruleset': selected_fields(ruleset, 'id', 'name')})
                write_journal(journal_root, journal)
            if 'project' not in journal['accepted']:
                project = host.create_project(request, identity)
                project['repositoryId'] = repository['node_id']
                advance_journal(journal, 'project-created', {'project': accepted_project(project)})
                write_journal(journal_root, journal)
            if 'projectConfig' not in journal['accepted']:
                def progress(event, resource, value=None):
                    return record_project_progress(journal, identity, event, resource, value, journal_root)
                configured = host.configure_project(journal['accepted']['project'], identity, progress)
                delivery = delivery_config(request, configured['project'], configured['fields'])
                advance_journal(journal, 'project-configured', {'projectConfig': sanitize_project_config(configured), 'delivery': delivery})
                write_journal(journal_root, journal)
            if 'clone' not in journal['accepted']:
                clone = host.clone_repository(request, identity)
                advance_journal(journal, 'cloned', {'clone': selected_fields(clone, 'path', 'head', 'remote', 'defaultBranch')})
                write_journal(journal_root, journal)
            write_delivery_config(journal['accepted']['clone'], journal['accepted']['delivery'])
            if 'pr' not in journal['accepted']:
                pr = host.setup_pull_request(request, identity, journal['accepted']['clone'])
                advance_journal(journal, 'setup-pr-created', {'pr': accepted_pr(pr)})
                write_journal(journal_root, journal)
            advance_journal(journal, 'awaiting-human-merge')
            return write_journal(journal_root, journal)
        except ProvisionUncertain as error:
            journal['status'] = 'uncertain'
            journal['error'] = str(error)[:200]
            write_journal(journal_root, journal)
            raise
        except ProvisionError as error:
            journal['status'] = 'failed'
            journal['error'] = str(error)[:200]
            write_journal(journal_root, journal)
            raise


def main(argv=None):
    try:
        action, request = parse_request(argv)
        result = provision(request, action)
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    except (ProvisionError, OSError, ValueError, argparse.ArgumentError) as error:
        print(f'Provisioning failed: {str(error)[:200]}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
