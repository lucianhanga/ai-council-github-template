#!/usr/bin/env python3
import argparse
import base64
import copy
import contextlib
import datetime
import fcntl
import functools
import getpass
import hashlib
import http.client
import inspect
import json
import os
import pathlib
import re
import secrets
import selectors
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.adopt import safe_dest
from tools.council_delivery import validate_delivery_config
from tools.council_provision import git_output


APP_PERMISSIONS = {
    'metadata': 'read',
    'contents': 'write',
    'issues': 'write',
    'pull_requests': 'write',
    'checks': 'read',
    'actions': 'read',
    'organization_projects': 'write',
}
PAT_READ_PERMISSIONS = {'metadata': 'read', 'contents': 'read', 'issues': 'read', 'organization_projects': 'read'}
OPERATION_PERMISSIONS = {
    'issue-read': {'metadata': 'read', 'contents': 'read', 'issues': 'read'},
    'issue-write': {'metadata': 'read', 'contents': 'read', 'issues': 'write'},
    'delivery-read': {'metadata': 'read', 'contents': 'read', 'organization_projects': 'read'},
    'publication-read': {'metadata': 'read', 'contents': 'read', 'issues': 'read', 'organization_projects': 'read'},
    'publication-write': {'metadata': 'read', 'contents': 'read', 'issues': 'write', 'organization_projects': 'write'},
    'pr-read': {'metadata': 'read', 'contents': 'read', 'pull_requests': 'read', 'checks': 'read', 'actions': 'read'},
    'pr-write': {'metadata': 'read', 'contents': 'write', 'pull_requests': 'write', 'checks': 'read', 'actions': 'read'},
    'activation-write': {'metadata': 'read', 'contents': 'write', 'pull_requests': 'write'},
}
MUTATING_COMMANDS = {'register', 'adopt', 'install', 'rotate', 'revoke', 'reinstall', 'pat-accept', 'pat-revoke', 'project-pat-accept', 'project-pat-revoke'}
APP_PHASES = ('validated', 'app-registered', 'installation-verified', 'activation-pr-created', 'awaiting-human-merge', 'complete')
APP_STATUSES = {'ready', 'running', 'awaiting-human-merge', 'complete', 'failed', 'uncertain', 'conflict', 'revoked'}
MAX_APP_JOURNAL_BYTES = 64 * 1024
MAX_APP_TRANSITIONS = 100
FORBIDDEN_JOURNAL_FRAGMENTS = ('token', 'secret', 'password', 'privatekey', 'credential', 'authorization')
OPTIONS = {
    '--repository', '--app-name', '--app-id', '--app-slug', '--key-file', '--installation-id',
    '--path', '--replacement-key', '--role', '--expires-at', '--state', '--apply', '--status',
}


class AppError(ValueError):
    pass


class AppNotFound(AppError):
    pass


class AppArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise argparse.ArgumentError(None, message)


def repository(value):
    parts = value.split('/') if isinstance(value, str) else []
    if (len(parts) != 2
            or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?', parts[0])
            or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', parts[1])
            or any(part in ('.', '..') for part in parts)):
        raise argparse.ArgumentError(None, 'Repository must use owner/name')
    return value


def parser():
    result = AppArgumentParser(prog='ai-council github-app', exit_on_error=False, allow_abbrev=False)
    commands = result.add_subparsers(dest='action', required=True)
    for action in (
        'preview', 'register', 'adopt', 'install', 'doctor', 'activate', 'rotate',
        'revoke', 'reinstall', 'pat-preview', 'pat-accept', 'pat-revoke',
        'project-pat-preview', 'project-pat-accept', 'project-pat-revoke',
    ):
        command = commands.add_parser(action, exit_on_error=False, allow_abbrev=False)
        command.add_argument('--repository', required=True, type=repository)
        if action in MUTATING_COMMANDS:
            command.add_argument('--apply', action='store_true', required=True)
        if action in ('preview', 'register'):
            command.add_argument('--app-name', default='AI Council')
        if action == 'register':
            command.add_argument('--state', required=True)
        if action in ('adopt', 'install', 'reinstall'):
            command.add_argument('--app-id', required=True)
        if action == 'adopt':
            command.add_argument('--app-slug', required=True)
            command.add_argument('--key-file', required=True)
        if action in ('install', 'reinstall'):
            command.add_argument('--installation-id', required=True)
        if action == 'activate':
            command.add_argument('--path', required=True)
            command.add_argument('--apply', action='store_true')
            command.add_argument('--status', action='store_true')
        if action == 'rotate':
            command.add_argument('--replacement-key', required=True)
        if action in ('pat-accept', 'pat-revoke'):
            command.add_argument('--role', choices=('read', 'write'), required=True)
        if action == 'pat-accept':
            command.add_argument('--expires-at', required=True)
        if action.startswith('project-pat-'):
            command.add_argument('--path', required=True)
            command.add_argument('--role', choices=('project-read', 'project-write'), required=True)
        if action == 'project-pat-accept':
            command.add_argument('--expires-at', required=True)
    return result


def parse_command(argv):
    seen = set()
    for argument in argv:
        option = argument.split('=', 1)[0]
        if option in OPTIONS:
            if option in seen:
                raise argparse.ArgumentError(None, f'Duplicate GitHub App option: {option}')
            seen.add(option)
    arguments = parser().parse_args(argv)
    if arguments.action == 'activate' and arguments.apply == arguments.status:
        raise argparse.ArgumentError(None, 'Activation requires exactly one of --apply or --status')
    return arguments


def preview(arguments):
    return {
        'schema': 1,
        'action': 'preview',
        'repository': arguments.repository,
        'operations': ['register-or-adopt', 'verify-installation', 'activate-through-human-pr'],
        'state': secrets.token_hex(16),
        'manifest': {
            'name': arguments.app_name,
            'url': f'https://github.com/{arguments.repository}',
            'public': False,
            'default_events': [],
            'default_permissions': APP_PERMISSIONS,
            'hook_attributes': {'url': 'https://example.invalid/ai-council', 'active': False},
            'redirect_url': 'https://example.invalid/ai-council/redirect',
        },
        'mutation': 'not-attempted',
    }


def app_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]*', value):
        raise AppError('GitHub App ID is invalid')
    return value


def validate_app_directory(path):
    path = pathlib.Path(path)
    try:
        details = path.lstat()
    except OSError as error:
        raise AppError('GitHub App key directory is unavailable') from error
    if path.is_symlink() or not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o700:
        raise AppError('GitHub App key directory is unsafe')
    return path


def secure_app_directory(path):
    path = pathlib.Path(path)
    if path.is_symlink():
        raise AppError('GitHub App key directory must not be a symlink')
    try:
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
        details = path.lstat()
        if not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid():
            raise AppError('GitHub App key directory is unsafe')
        path.chmod(0o700)
    except OSError as error:
        raise AppError('GitHub App key directory cannot be secured') from error
    return path


def approved_key_root(root, create=False):
    home = pathlib.Path.home().absolute()
    root = pathlib.Path(root).absolute()
    try:
        relative = root.relative_to(home)
    except ValueError as error:
        raise AppError('GitHub App key root must be confined to the host home') from error
    if not relative.parts:
        raise AppError('GitHub App key root must be a dedicated host directory')
    flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        descriptor = os.open(home, flags)
        for component in relative.parts:
            try:
                child = os.open(component, flags, dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(component, 0o700, dir_fd=descriptor)
                child = os.open(component, flags, dir_fd=descriptor)
            details = os.fstat(child)
            if not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid():
                raise AppError('GitHub App key ancestry is unsafe')
            if component == relative.parts[-1] and stat.S_IMODE(details.st_mode) != 0o700:
                raise AppError('GitHub App key root permissions are unsafe')
            os.close(descriptor)
            descriptor = child
        return descriptor
    except OSError as error:
        raise AppError('GitHub App key ancestry is unavailable') from error


def private_key_path(root, app_identifier, create=False):
    identifier = app_id(app_identifier)
    root = pathlib.Path(root)
    ancestry = approved_key_root(root, create=create)
    os.close(ancestry)
    if create:
        directory = secure_app_directory(secure_app_directory(root) / identifier)
    else:
        directory = validate_app_directory(root) / identifier
        validate_app_directory(directory)
    path = directory / 'private-key.pem'
    if path.is_symlink():
        raise AppError('GitHub App private key must not be a symlink')
    return path


def store_private_key(root, app_identifier, key_bytes):
    if not isinstance(key_bytes, bytes) or len(key_bytes) > 16384:
        raise AppError('GitHub App private key is invalid')
    begins = (b'-----BEGIN PRIVATE KEY-----', b'-----BEGIN RSA PRIVATE KEY-----')
    if not any(key_bytes.startswith(begin) for begin in begins) or b'PRIVATE KEY-----' not in key_bytes[32:]:
        raise AppError('GitHub App private key is invalid')
    path = private_key_path(root, app_identifier, create=True)
    if path.exists():
        details = path.lstat()
        if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
            raise AppError('GitHub App private key is unsafe')
    temporary = path.with_suffix('.tmp')
    if temporary.exists() or temporary.is_symlink():
        raise AppError('GitHub App private key temporary path is invalid')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(descriptor, 'wb', closefd=True) as output:
            output.write(key_bytes)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    except OSError as error:
        raise AppError('GitHub App private key cannot be stored') from error
    finally:
        if temporary.exists():
            temporary.unlink()
    path.chmod(0o600)
    return path


def verified_private_key(root, app_identifier):
    path = private_key_path(root, app_identifier)
    try:
        details = path.lstat()
    except OSError as error:
        raise AppError('GitHub App private key is unavailable') from error
    if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
        raise AppError('GitHub App private key is unsafe')
    return path


def base64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b'=').decode('ascii')


def run_bounded(command, input_data=None, timeout=10, runner=None, pass_fds=()):
    environment = {
        'PATH': os.environ.get('PATH', os.defpath), 'LC_ALL': 'C',
        'HOME': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
    }
    if runner is not None:
        return runner(command, input=input_data, capture_output=True, timeout=timeout, env=environment, pass_fds=pass_fds)
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=environment, pass_fds=pass_fds,
    )
    selector = selectors.DefaultSelector()
    outputs = {process.stdout: bytearray(), process.stderr: bytearray()}
    limits = {process.stdout: 8192, process.stderr: 4096}
    deadline = time.monotonic() + timeout
    try:
        if input_data:
            process.stdin.write(input_data)
        process.stdin.close()
        for pipe in outputs:
            selector.register(pipe, selectors.EVENT_READ)
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('OpenSSL command timed out')
            for key, _ in selector.select(remaining):
                pipe = key.fileobj
                chunk = os.read(pipe.fileno(), 4096)
                if not chunk:
                    selector.unregister(pipe)
                    continue
                outputs[pipe].extend(chunk)
                if len(outputs[pipe]) > limits[pipe]:
                    raise AppError('OpenSSL output exceeds its bound')
        if process.wait(timeout=max(0.01, deadline - time.monotonic())) != 0:
            raise AppError('OpenSSL command failed')
        return subprocess.CompletedProcess(command, process.returncode, bytes(outputs[process.stdout]), bytes(outputs[process.stderr]))
    except Exception:
        process.kill()
        process.wait()
        raise
    finally:
        selector.close()
        for pipe in outputs:
            pipe.close()


def openssl_version():
    executable = shutil.which('openssl')
    if executable is None:
        raise AppError('OpenSSL is required for GitHub App signing')
    path = str(pathlib.Path(executable).resolve())
    result = run_bounded([path, 'version'])
    version = result.stdout.decode('utf-8', errors='strict').strip()
    if result.returncode or not re.fullmatch(r'(?:OpenSSL|LibreSSL) [A-Za-z0-9.]+(?: [^\r\n]{0,100})?', version):
        raise AppError('OpenSSL adapter version is unsupported')
    return path, version


def open_key_path(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        details = os.fstat(descriptor)
        if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
            raise AppError('GitHub App private key is unsafe')
        return descriptor
    except OSError as error:
        raise AppError('GitHub App private key is unavailable') from error


def open_key_descriptor(root, app_identifier):
    identifier = app_id(app_identifier)
    flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        root_descriptor = approved_key_root(root)
        root_details = os.fstat(root_descriptor)
        if not stat.S_ISDIR(root_details.st_mode) or root_details.st_uid != os.getuid() or stat.S_IMODE(root_details.st_mode) != 0o700:
            raise AppError('GitHub App key root is unsafe')
        directory_descriptor = os.open(identifier, flags, dir_fd=root_descriptor)
        directory_details = os.fstat(directory_descriptor)
        if not stat.S_ISDIR(directory_details.st_mode) or directory_details.st_uid != os.getuid() or stat.S_IMODE(directory_details.st_mode) != 0o700:
            raise AppError('GitHub App key directory is unsafe')
        descriptor = os.open('private-key.pem', os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0), dir_fd=directory_descriptor)
        details = os.fstat(descriptor)
        if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
            raise AppError('GitHub App private key is unsafe')
        return descriptor
    except OSError as error:
        raise AppError('GitHub App private key is unavailable') from error
    finally:
        for descriptor in (locals().get('directory_descriptor'), locals().get('root_descriptor')):
            if descriptor is not None:
                os.close(descriptor)


def sign_jwt(root, app_identifier, now=None, runner=None):
    descriptor = open_key_descriptor(root, app_identifier)
    try:
        return sign_jwt_path(None, app_identifier, now=now, runner=runner, key_descriptor=descriptor)
    finally:
        os.close(descriptor)


def sign_jwt_path(key, app_identifier, now=None, runner=None, key_descriptor=None):
    identifier = app_id(app_identifier)
    issued = clock_seconds(now)
    header = base64url(json.dumps({'alg': 'RS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    payload = base64url(json.dumps({'iat': issued - 60, 'exp': issued + 600, 'iss': identifier}, separators=(',', ':')).encode())
    signing_input = f'{header}.{payload}'.encode('ascii')
    descriptor = key_descriptor if key_descriptor is not None else open_key_path(key)
    try:
        executable, _ = openssl_version()
        command = [executable, 'dgst', '-sha256', '-sign', f'/dev/fd/{descriptor}']
        try:
            result = run_bounded(command, signing_input, timeout=10, runner=runner, pass_fds=(descriptor,))
        except (OSError, TimeoutError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
            raise AppError('GitHub App signing failed') from error
        if result.returncode or not result.stdout:
            raise AppError('GitHub App signing failed')
        return f'{header}.{payload}.{base64url(result.stdout)}'
    finally:
        if key_descriptor is None:
            os.close(descriptor)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def validate_app_identity(identity):
    required = {'appId', 'slug', 'owner', 'repository', 'repositoryId', 'repositoryNumericId'}
    if not isinstance(identity, dict) or set(identity) != required:
        raise AppError('GitHub App identity fields are invalid')
    app_id(identity['appId'])
    if (not isinstance(identity['slug'], str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,99}', identity['slug'])
            or not isinstance(identity['owner'], str) or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?', identity['owner'])
            or not isinstance(identity['repositoryId'], str) or not identity['repositoryId']
            or type(identity['repositoryNumericId']) is not int or identity['repositoryNumericId'] <= 0):
        raise AppError('GitHub App identity is invalid')
    try:
        repository(identity['repository'])
    except argparse.ArgumentError as error:
        raise AppError('GitHub App repository identity is invalid') from error
    if identity['repository'].split('/', 1)[0].lower() != identity['owner'].lower():
        raise AppError('GitHub App owner and repository differ')
    return identity


def app_journal_key(identity):
    validate_app_identity(identity)
    canonical = json.dumps({'appId': identity['appId'], 'repository': identity['repository'].lower()}, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(canonical).hexdigest()


def new_app_journal(identity):
    observed = utc_now()
    return {
        'schema': 1,
        'journalKey': app_journal_key(identity),
        'identity': dict(identity),
        'phase': 'validated',
        'status': 'ready',
        'accepted': {},
        'transitions': [],
        'error': None,
        'createdAt': observed,
        'updatedAt': observed,
    }


def validate_app_journal(journal):
    required = {'schema', 'journalKey', 'identity', 'phase', 'status', 'accepted', 'transitions', 'error', 'createdAt', 'updatedAt'}
    if not isinstance(journal, dict) or set(journal) != required or journal.get('schema') != 1:
        raise AppError('GitHub App journal schema is invalid')
    validate_app_identity(journal['identity'])
    if journal['journalKey'] != app_journal_key(journal['identity']):
        raise AppError('GitHub App journal identity is invalid')
    if journal['phase'] not in APP_PHASES or journal['status'] not in APP_STATUSES:
        raise AppError('GitHub App journal state is invalid')
    if (not isinstance(journal['accepted'], dict) or not isinstance(journal['transitions'], list)
            or len(journal['transitions']) > MAX_APP_TRANSITIONS):
        raise AppError('GitHub App journal collections are invalid')
    if journal['error'] is not None and (not isinstance(journal['error'], str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,80}', journal['error'])):
        raise AppError('GitHub App journal error must be a sanitized code')
    def inspect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str) or any(fragment in key.lower() for fragment in FORBIDDEN_JOURNAL_FRAGMENTS):
                    raise AppError('GitHub App journal contains a forbidden credential field')
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)
    inspect(journal)
    encoded = json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode() + b'\n'
    if len(encoded) > MAX_APP_JOURNAL_BYTES:
        raise AppError('GitHub App journal exceeds its size bound')
    return journal


def compact_app_journal(journal):
    latest = {}
    for transition in journal['transitions']:
        if not isinstance(transition, dict) or transition.get('phase') not in APP_PHASES:
            raise AppError('GitHub App journal transition is invalid')
        latest[transition['phase']] = transition
    journal['transitions'] = list(latest.values())[-MAX_APP_TRANSITIONS:]
    return journal


def app_journal_path(root, key):
    if not isinstance(key, str) or not re.fullmatch(r'[a-f0-9]{64}', key):
        raise AppError('GitHub App journal key is invalid')
    root = secure_app_directory(root)
    path = root / f'{key}.json'
    if path.is_symlink():
        raise AppError('GitHub App journal must not be a symlink')
    return path


def write_app_journal(root, journal):
    journal['updatedAt'] = utc_now()
    if len(journal['transitions']) > MAX_APP_TRANSITIONS:
        compact_app_journal(journal)
    if len(json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode()) + 1 > MAX_APP_JOURNAL_BYTES:
        compact_app_journal(journal)
    validate_app_journal(journal)
    path = app_journal_path(root, journal['journalKey'])
    if path.exists():
        details = path.lstat()
        if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
            raise AppError('GitHub App journal ownership or permissions are invalid')
    body = json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode() + b'\n'
    temporary = path.with_suffix('.tmp')
    if temporary.exists() or temporary.is_symlink():
        raise AppError('GitHub App journal temporary path is invalid')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(descriptor, 'wb', closefd=True) as output:
            output.write(body)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    except OSError as error:
        raise AppError('GitHub App journal cannot be written') from error
    finally:
        if temporary.exists():
            temporary.unlink()
    path.chmod(0o600)
    return journal


def load_app_journal(root, key):
    path = app_journal_path(root, key)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(descriptor, 'rb', closefd=True) as source:
            details = os.fstat(source.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
                raise AppError('GitHub App journal ownership or permissions are invalid')
            body = source.read(MAX_APP_JOURNAL_BYTES + 1)
    except OSError as error:
        raise AppError('GitHub App journal is unavailable') from error
    if len(body) > MAX_APP_JOURNAL_BYTES:
        raise AppError('GitHub App journal exceeds its size bound')
    try:
        journal = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AppError('GitHub App journal is malformed') from error
    return validate_app_journal(journal)


def advance_app_journal(journal, phase, accepted=None, at=None):
    if phase not in APP_PHASES:
        raise AppError('GitHub App phase is invalid')
    current = APP_PHASES.index(journal['phase'])
    target = APP_PHASES.index(phase)
    if target < current or target > current + 1:
        raise AppError('GitHub App phases must advance in order')
    for key, value in (accepted or {}).items():
        if key in journal['accepted'] and journal['accepted'][key] != value:
            raise AppError('Recovered GitHub App identity conflicts with the journal')
    journal['accepted'].update(accepted or {})
    journal['phase'] = phase
    journal['status'] = 'awaiting-human-merge' if phase == 'awaiting-human-merge' else 'complete' if phase == 'complete' else 'running'
    journal['error'] = None
    journal['transitions'].append({'at': at or utc_now(), 'phase': phase, 'status': journal['status']})
    journal['updatedAt'] = at or utc_now()
    return journal


@contextlib.contextmanager
def app_locks(root, app_identifier, repository_name):
    names = [
        f'app-{app_id(app_identifier)}' if app_identifier is not None else 'app-all',
        'repository-' + hashlib.sha256(repository_name.lower().encode()).hexdigest(),
    ]
    directory = secure_app_directory(secure_app_directory(root) / 'locks')
    descriptors = []
    try:
        for name in sorted(names):
            path = directory / f'{name}.lock'
            if path.is_symlink():
                raise AppError('GitHub App lock must not be a symlink')
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            details = os.fstat(descriptor)
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid():
                os.close(descriptor)
                raise AppError('GitHub App lock ownership or type is invalid')
            os.fchmod(descriptor, 0o600)
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            descriptors.append(descriptor)
        yield
    finally:
        for descriptor in reversed(descriptors):
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)


def api_request(method, path, payload=None, credential=None):
    if (method not in ('GET', 'POST', 'PATCH', 'DELETE') or not isinstance(path, str)
            or not path.startswith('/') or path.startswith('//') or any(character.isspace() for character in path)):
        raise AppError('GitHub App API route is invalid')
    headers = {
        'Accept': 'application/vnd.github+json',
        'Content-Type': 'application/json',
        'X-GitHub-Api-Version': '2026-03-10',
        'User-Agent': 'ai-council/1.0',
    }
    if credential:
        headers['Authorization'] = f'Bearer {credential}'
    connection = http.client.HTTPSConnection('api.github.com', timeout=30)
    try:
        body = json.dumps(payload, separators=(',', ':')).encode() if payload is not None else None
        if body is not None and len(body) > 65536:
            raise AppError('GitHub App request exceeds its bound')
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        response_body = response.read(1024 * 1024 + 1)
        if response.status == 429 or (response.status == 403 and (response.getheader('Retry-After') or response.getheader('X-RateLimit-Remaining') == '0')):
            raise AppError('GitHub App API is rate-limited')
        if response.status == 404:
            raise AppNotFound('GitHub App resource was not found')
        if response.status < 200 or response.status >= 300:
            raise AppError('GitHub App API request failed')
        if len(response_body) > 1024 * 1024:
            raise AppError('GitHub App response exceeds its bound')
    except (OSError, TimeoutError, http.client.HTTPException) as error:
        raise AppError('GitHub App API outcome is uncertain') from error
    finally:
        connection.close()
    if not response_body:
        return {}
    try:
        result = json.loads(response_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AppError('GitHub App API returned malformed JSON') from error
    if not isinstance(result, (dict, list)):
        raise AppError('GitHub App API response must be an object or list')
    return result


def call_api(transport, method, path, payload=None, credential=None):
    return (transport or api_request)(method, path, payload, credential)


def repository_identity(repository_name, transport=None, credential=None):
    remote = call_api(transport, 'GET', f'/repos/{repository_name}', credential=credential)
    if not isinstance(remote, dict):
        raise AppError('GitHub repository response is invalid')
    if (not isinstance(remote.get('node_id'), str) or not remote['node_id']
            or remote.get('full_name', '').lower() != repository_name.lower()):
        raise AppError('GitHub repository identity is invalid')
    if type(remote.get('id')) is not int or remote['id'] <= 0:
        raise AppError('GitHub repository numeric ID is invalid')
    return remote


def private_app_visibility(remote, allow_missing=False):
    if 'public' not in remote:
        return allow_missing
    return remote['public'] is False or remote['public'] is None


def verify_private_app_visibility(remote, transport):
    if not isinstance(remote, dict):
        raise AppError('GitHub App response is invalid')
    if not private_app_visibility(remote, allow_missing=True):
        raise AppError('GitHub App is not private')
    slug = remote.get('slug')
    if not isinstance(slug, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,99}', slug):
        raise AppError('GitHub App slug is invalid')
    try:
        call_api(transport, 'GET', f'/apps/{slug}')
    except AppNotFound:
        return
    raise AppError('GitHub App is not private')


def verified_app_identity(remote, repository_name, repository_data, expected_id=None, expected_slug=None, expected_name=None, allow_missing_public=False):
    if not isinstance(remote, dict) or type(remote.get('id')) is not int or remote['id'] <= 0:
        raise AppError('GitHub App identity is invalid')
    identifier = str(remote['id'])
    owner = (remote.get('owner') or {}).get('login')
    if (expected_id is not None and identifier != app_id(expected_id)
            or expected_slug is not None and remote.get('slug') != expected_slug
            or expected_name is not None and remote.get('name') != expected_name
            or not private_app_visibility(remote, allow_missing_public)
            or not isinstance(owner, str) or owner.lower() != repository_name.split('/', 1)[0].lower()
            or remote.get('permissions') != APP_PERMISSIONS):
        raise AppError('GitHub App identity or permissions conflict with the request')
    identity = {
        'appId': identifier,
        'slug': remote.get('slug'),
        'owner': owner,
        'repository': repository_name,
        'repositoryId': repository_data['node_id'],
        'repositoryNumericId': repository_data['id'],
    }
    return validate_app_identity(identity)


def default_key_root():
    return pathlib.Path.home() / '.config/ai-council/github-apps'


def default_journal_root():
    return pathlib.Path.home() / '.config/ai-council/github-app-journals'


def default_state_root():
    return pathlib.Path.home() / '.config/ai-council/github-app-pending'


def manifest_state_path(root, repository_name):
    return secure_app_directory(root) / f'{hashlib.sha256(repository_name.lower().encode()).hexdigest()}.json'


def store_manifest_preview_result(result, state_root=None, now=None):
    app_name = result['manifest']['name']
    state = result['state']
    if not isinstance(app_name, str) or not 1 <= len(app_name) <= 100 or any(ord(character) < 32 or ord(character) == 127 for character in app_name):
        raise AppError('GitHub App name is invalid')
    record = {
        'schema': 1, 'repository': result['repository'], 'appName': app_name,
        'state': state, 'createdAt': clock_seconds(now),
    }
    path = manifest_state_path(state_root or default_state_root(), result['repository'])
    body = json.dumps(record, separators=(',', ':')).encode()
    temporary = path.with_suffix('.tmp')
    if temporary.exists() or temporary.is_symlink():
        raise AppError('GitHub App preview state cannot be stored')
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
    return result


def load_manifest_preview(root, repository_name, app_name, state, now=None):
    path = manifest_state_path(root, repository_name)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(descriptor, 'rb', closefd=True) as source:
            details = os.fstat(source.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
                raise AppError('GitHub App preview state is unsafe')
            record = json.loads(source.read(4097))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AppError('GitHub App preview state is unavailable') from error
    if (set(record) != {'schema', 'repository', 'appName', 'state', 'createdAt'}
            or record['schema'] != 1 or record['repository'] != repository_name
            or record['appName'] != app_name or record['state'] != state
            or type(record['createdAt']) is not int
            or not 0 <= clock_seconds(now) - record['createdAt'] <= 3600):
        raise AppError('GitHub App registration does not match an active preview')
    return record


def clear_manifest_preview(root, repository_name):
    path = manifest_state_path(root, repository_name)
    if path.exists():
        path.unlink()


def record_app_registration(journal_root, identity):
    key = app_journal_key(identity)
    if app_journal_path(journal_root, key).exists():
        record = load_app_journal(journal_root, key)
        if record['identity'] != identity:
            raise AppError('Existing GitHub App journal identity differs')
        return record
    record = new_app_journal(identity)
    advance_app_journal(record, 'app-registered', {'app': {'id': identity['appId'], 'slug': identity['slug'], 'owner': identity['owner']}})
    return write_app_journal(journal_root, record)


def assert_onboarding_available(journal_root, repository_name, expected_id):
    root = secure_app_directory(journal_root)
    paths = list(root.glob('*.json'))
    if len(paths) > 100:
        raise AppError('GitHub App journal listing exceeds its bound')
    matches = 0
    for path in paths:
        record = load_app_journal(root, path.stem)
        if record['identity']['repository'].lower() == repository_name.lower():
            matches += 1
            if record['identity']['appId'] != app_id(expected_id):
                raise AppError('Repository already has a different GitHub App identity')
    if matches > 1:
        raise AppError('Repository GitHub App journals are ambiguous')


def stage_private_key(root, app_identifier, key_bytes):
    if not isinstance(key_bytes, bytes) or len(key_bytes) > 16384 or not key_bytes.startswith((b'-----BEGIN PRIVATE KEY-----', b'-----BEGIN RSA PRIVATE KEY-----')):
        raise AppError('GitHub App private key is invalid')
    ancestry = approved_key_root(root, create=True)
    os.close(ancestry)
    directory = secure_app_directory(secure_app_directory(root) / app_id(app_identifier))
    path = directory / 'proposed-private-key.pem'
    if path.exists() or path.is_symlink():
        raise AppError('GitHub App proposed key path is invalid')
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(descriptor, 'wb', closefd=True) as output:
        output.write(key_bytes)
        output.flush()
        os.fsync(output.fileno())
    path.chmod(0o600)
    return path


def onboard_app(remote, repository_name, key_bytes, key_root, journal_root, transport, expected_id=None, expected_slug=None, expected_name=None, now=None, repository_data=None):
    if not isinstance(remote, dict):
        raise AppError('GitHub App response is invalid')
    identifier = app_id(str(remote.get('id')))
    assert_onboarding_available(journal_root, repository_name, identifier)
    proposed = stage_private_key(key_root, identifier, key_bytes)
    try:
        credential = sign_jwt_path(proposed, identifier, now=now)
        current = call_api(transport, 'GET', '/app', credential=credential)
        # Validate the proposed credential before any repository or key replacement.
        if (current.get('id') != remote.get('id') or current.get('slug') != remote.get('slug')
                or current.get('name') != remote.get('name') or current.get('permissions') != APP_PERMISSIONS):
            raise AppError('Proposed GitHub App key does not authenticate the exact App')
        verify_private_app_visibility(current, transport)
        if repository_data is None:
            repository_data = repository_identity(repository_name, transport)
        identity = verified_app_identity(current, repository_name, repository_data, expected_id, expected_slug, expected_name, allow_missing_public=True)
        current_path = private_key_path(key_root, identifier, create=True)
        if current_path.exists():
            verified_private_key(key_root, identifier)
        os.replace(proposed, current_path)
        current_path.chmod(0o600)
        record = record_app_registration(journal_root, identity)
        return identity, record
    finally:
        if proposed.exists():
            proposed.unlink()


def register_app(repository_name, app_name, expected_state, code, key_root=None, journal_root=None, transport=None, state_root=None):
    if (not isinstance(expected_state, str) or not re.fullmatch(r'[a-f0-9]{32}', expected_state)
            or not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9]{1,256}', code)):
        raise AppError('GitHub App manifest state or code is invalid')
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    state_root = state_root or default_state_root()
    load_manifest_preview(state_root, repository_name, app_name, expected_state)
    remote = call_api(transport, 'POST', f'/app-manifests/{code}/conversions', {})
    if not isinstance(remote.get('pem'), str):
        raise AppError('GitHub App registration did not return a private key')
    identity, record = onboard_app(
        remote, repository_name, remote['pem'].encode(), key_root, journal_root, transport,
        expected_name=app_name,
    )
    clear_manifest_preview(state_root, repository_name)
    return {'schema': 1, 'action': 'registered', 'appId': identity['appId'], 'identity': identity, 'status': record['status']}


def read_key_input(path):
    path = pathlib.Path(path)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(descriptor, 'rb', closefd=True) as source:
            details = os.fstat(source.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
                raise AppError('GitHub App key input must be a current-user 0600 file')
            body = source.read(16385)
    except OSError as error:
        raise AppError('GitHub App key input is unavailable') from error
    if len(body) > 16384:
        raise AppError('GitHub App key input is too large')
    return body


def adopt_app(repository_name, expected_id, slug, key_source, key_root=None, journal_root=None, transport=None):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    key_bytes = read_key_input(key_source)
    credential = sign_jwt_path(key_source, expected_id)
    remote = call_api(transport, 'GET', '/app', credential=credential)
    identity, record = onboard_app(
        remote, repository_name, key_bytes, key_root, journal_root, transport,
        expected_id=expected_id, expected_slug=slug,
    )
    return {'schema': 1, 'action': 'adopted', 'appId': identity['appId'], 'identity': identity, 'status': record['status']}


def installation_id(value):
    if isinstance(value, bool) or not re.fullmatch(r'[1-9][0-9]*', str(value)):
        raise AppError('GitHub App installation ID is invalid')
    return int(str(value))


def find_app_journal(root, repository_name, expected_app_id=None):
    root = secure_app_directory(root)
    paths = list(root.glob('*.json'))
    if len(paths) > 100:
        raise AppError('GitHub App journal listing exceeds its bound')
    matches = []
    for path in paths:
        record = load_app_journal(root, path.stem)
        identity = record['identity']
        if identity['repository'].lower() == repository_name.lower() and (expected_app_id is None or identity['appId'] == app_id(expected_app_id)):
            matches.append(record)
    if len(matches) != 1:
        raise AppError('Exactly one matching GitHub App journal is required')
    return matches[0]


def clock_seconds(clock=None):
    return int(clock() if callable(clock) else clock if clock is not None else time.time())


def request_installation_token(identity, installation_identifier, permissions, jwt, transport=None, now=None, narrow=True):
    request = {'permissions': dict(permissions)}
    if narrow:
        request['repository_ids'] = [identity['repositoryNumericId']]
    response = call_api(transport, 'POST', f'/app/installations/{installation_id(installation_identifier)}/access_tokens', request, jwt)
    token = response.get('token')
    expires_at = response.get('expires_at')
    repositories = response.get('repositories')
    try:
        expiry = datetime.datetime.fromisoformat(expires_at.replace('Z', '+00:00')).timestamp()
    except (AttributeError, ValueError) as error:
        raise AppError('GitHub App token expiry is invalid') from error
    if repositories is not None and (
            not isinstance(repositories, list) or not repositories or len(repositories) > 100
            or any(not isinstance(repository, dict) for repository in repositories)
            or len({repository.get('node_id') for repository in repositories}) != len(repositories)):
        raise AppError('GitHub App token scope, repository, or expiry is invalid')
    def expected_repository(repository):
        return (
            repository.get('id') == identity['repositoryNumericId']
            and repository.get('node_id') == identity['repositoryId']
            and repository.get('full_name', '').lower() == identity['repository'].lower()
        )
    if (not isinstance(token, str) or not token.startswith('ghs_') or len(token) > 4096
            or expiry - clock_seconds(now) < 300
            or response.get('permissions') != permissions
            or narrow and (not isinstance(repositories, list) or len(repositories) != 1)
            or not narrow and response.get('repository_selection') != 'selected'
            or repositories is not None and not any(expected_repository(repository) for repository in repositories)):
        raise AppError('GitHub App token scope, repository, or expiry is invalid')
    result = {
        'value': token,
        'source': 'github-app',
        'repository': identity['repository'],
        'expiresAt': expires_at,
    }
    if not narrow and repositories is not None:
        result['repositoryEvidence'] = repositories
    return result


def verify_installation(identity, installation_identifier, key_root=None, journal_root=None, transport=None, now=None, allow_reinstall=False):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    expected_id = installation_id(installation_identifier)
    credential = sign_jwt(key_root, identity['appId'], now=now)
    installation = call_api(transport, 'GET', f'/app/installations/{expected_id}', credential=credential)
    verification_credential = request_installation_token(identity, expected_id, {
        'metadata': 'read', 'contents': 'read',
    }, credential, transport, now=now, narrow=False)
    repositories = call_api(transport, 'GET', '/installation/repositories', credential=verification_credential['value'])
    selected = repositories.get('repositories')
    expected_permissions = dict(APP_PERMISSIONS)
    if (installation.get('account') or {}).get('type') == 'User':
        expected_permissions.pop('organization_projects')
    if (installation.get('id') != expected_id
            or installation.get('app_id') != int(identity['appId'])
            or (installation.get('account') or {}).get('login') != identity['owner']
            or installation.get('repository_selection') != 'selected'
            or installation.get('permissions') != expected_permissions
            or repositories.get('repository_selection') != 'selected'
            or repositories.get('total_count') != 1
            or verification_credential.get('repositoryEvidence', selected) != selected
            or not isinstance(selected, list) or len(selected) != 1
            or selected[0].get('id') != identity['repositoryNumericId']
            or selected[0].get('node_id') != identity['repositoryId']
            or selected[0].get('full_name', '').lower() != identity['repository'].lower()):
        raise AppError('GitHub App installation identity, repository, or permissions are invalid')
    accepted = {
        'installation': {
            'id': expected_id,
            'appId': identity['appId'],
            'repositoryId': identity['repositoryId'],
            'permissions': dict(expected_permissions),
        },
    }
    record = load_app_journal(journal_root, app_journal_key(identity))
    if APP_PHASES.index(record['phase']) < APP_PHASES.index('installation-verified'):
        advance_app_journal(record, 'installation-verified', accepted)
    elif record['accepted'].get('installation') != accepted['installation']:
        if not allow_reinstall or record['status'] != 'revoked':
            raise AppError('Recovered GitHub App installation conflicts with the journal')
        record['accepted']['installation'] = accepted['installation']
    if allow_reinstall:
        record['status'] = 'running'
        record['error'] = None
    write_app_journal(journal_root, record)
    return {
        'schema': 1,
        'action': 'installation-verified',
        'appId': identity['appId'],
        'installationId': expected_id,
        'repository': identity['repository'],
        'permissions': dict(expected_permissions),
        'status': 'verified',
    }


def doctor_app(repository_name, key_root=None, journal_root=None, transport=None):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    record = find_app_journal(journal_root, repository_name)
    identity = record['identity']
    installation = record['accepted'].get('installation', {})
    verified = verify_installation(identity, installation.get('id'), key_root, journal_root, transport)
    return {
        'schema': 1,
        'action': 'doctor',
        'appId': identity['appId'],
        'installationId': verified['installationId'],
        'repository': identity['repository'],
        'keyReady': True,
        'status': 'verified',
    }


def store_replacement_key(root, app_identifier, key_bytes):
    current = verified_private_key(root, app_identifier)
    if not isinstance(key_bytes, bytes) or len(key_bytes) > 16384 or not key_bytes.startswith((b'-----BEGIN PRIVATE KEY-----', b'-----BEGIN RSA PRIVATE KEY-----')):
        raise AppError('GitHub App replacement key is invalid')
    path = current.parent / 'replacement-private-key.pem'
    if path.exists() or path.is_symlink():
        raise AppError('GitHub App replacement key path is invalid')
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(descriptor, 'wb', closefd=True) as output:
            output.write(key_bytes)
            output.flush()
            os.fsync(output.fileno())
    except OSError as error:
        raise AppError('GitHub App replacement key cannot be stored') from error
    path.chmod(0o600)
    return path


def rotate_key(repository_name, replacement_source, key_root=None, journal_root=None, transport=None, now=None):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    record = find_app_journal(journal_root, repository_name)
    identity = record['identity']
    verify_installation(identity, record['accepted']['installation']['id'], key_root, journal_root, transport, now=now)
    replacement = store_replacement_key(key_root, identity['appId'], read_key_input(replacement_source))
    try:
        credential = sign_jwt_path(replacement, identity['appId'], now=now)
        remote = call_api(transport, 'GET', '/app', credential=credential)
        verify_private_app_visibility(remote, transport)
        verified_app_identity(remote, identity['repository'], {
            'node_id': identity['repositoryId'], 'id': identity['repositoryNumericId'],
        }, identity['appId'], identity['slug'], allow_missing_public=True)
        current = verified_private_key(key_root, identity['appId'])
        os.replace(replacement, current)
        current.chmod(0o600)
        record['accepted']['rotation'] = {'status': 'replacement-verified'}
        write_app_journal(journal_root, record)
    finally:
        if replacement.exists():
            replacement.unlink()
    return {
        'schema': 1, 'action': 'rotate', 'appId': identity['appId'],
        'status': 'replacement-verified', 'revocation': 'required-explicit',
    }


def revoke_installation(repository_name, key_root=None, journal_root=None, transport=None, now=None):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    record = find_app_journal(journal_root, repository_name)
    if record['status'] == 'revoked':
        return {'schema': 1, 'action': 'revoke', 'installationId': record['accepted']['installation']['id'], 'status': 'revoked'}
    identity = record['identity']
    expected = record['accepted']['installation']['id']
    credential = sign_jwt(key_root, identity['appId'], now=now)
    try:
        call_api(transport, 'GET', f'/app/installations/{installation_id(expected)}', credential=credential)
    except AppNotFound:
        record['status'] = 'revoked'
        record['error'] = None
        write_app_journal(journal_root, record)
        return {'schema': 1, 'action': 'revoke', 'installationId': installation_id(expected), 'status': 'revoked'}
    verify_installation(identity, expected, key_root, journal_root, transport, now=now)
    try:
        call_api(transport, 'DELETE', f'/app/installations/{installation_id(expected)}', credential=credential)
    except AppError:
        pass
    try:
        call_api(transport, 'GET', f'/app/installations/{installation_id(expected)}', credential=credential)
    except AppNotFound:
        absent = True
    else:
        absent = False
    if not absent:
        raise AppError('GitHub App revocation outcome is uncertain')
    record['status'] = 'revoked'
    record['error'] = None
    write_app_journal(journal_root, record)
    return {'schema': 1, 'action': 'revoke', 'installationId': installation_id(expected), 'status': 'revoked'}


def reinstall_installation(repository_name, expected_app_id, installation_identifier, key_root=None, journal_root=None, transport=None, now=None):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    record = find_app_journal(journal_root, repository_name, expected_app_id)
    if record['status'] != 'revoked':
        raise AppError('GitHub App reinstall requires an explicitly revoked installation')
    return verify_installation(record['identity'], installation_identifier, key_root, journal_root, transport, now=now, allow_reinstall=True)


def pat_preview(repository_name):
    query = urllib.parse.urlencode({'name': f'AI Council {repository_name}', 'expiration': 30})
    return {
        'schema': 1,
        'action': 'pat-preview',
        'repository': repository_name,
        'creationUrl': f'https://github.com/settings/personal-access-tokens/new?{query}',
        'expirationDays': 30,
        'maximumExpirationDays': 90,
        'manualRepositorySelectionRequired': True,
        'acceptance': 'unsupported-without-positive-scope-verifier',
        'mutation': 'not-attempted',
    }


def store_host_credential(root, role, token):
    root = secure_app_directory(root)
    path = root / f'github-{role}-token'
    if path.is_symlink():
        raise AppError('PAT credential path must not be a symlink')
    temporary = path.with_suffix('.tmp')
    if temporary.exists() or temporary.is_symlink():
        raise AppError('PAT credential temporary path is invalid')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(descriptor, 'wb', closefd=True) as output:
            output.write(token.encode() + b'\n')
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    except OSError as error:
        raise AppError('PAT credential cannot be stored') from error
    finally:
        if temporary.exists():
            temporary.unlink()
    path.chmod(0o600)
    return path


def accept_pat(repository_name, role, expires_at, token, credential_root=None, journal_root=None, verifier=None, now=None):
    operation = 'delivery-read' if role == 'read' else 'publication-write' if role == 'write' else None
    if operation is None:
        raise AppError('PAT role is invalid')
    if not isinstance(token, str) or not token.startswith('github_pat_') or len(token) > 4096:
        raise AppError('PAT must be a bounded fine-grained credential')
    issued = int(now if now is not None else __import__('time').time())
    try:
        expiry = datetime.datetime.fromisoformat(expires_at.replace('Z', '+00:00')).timestamp()
    except (AttributeError, ValueError) as error:
        raise AppError('PAT expiry is invalid') from error
    if expiry <= issued or expiry - issued > 90 * 86400:
        raise AppError('PAT expiry must be in the future and no more than 90 days')
    if verifier is None:
        raise AppError('PAT repository, permission, and expiry scope cannot be verified by this host')
    record = find_app_journal(journal_root or default_journal_root(), repository_name)
    expected = PAT_READ_PERMISSIONS if role == 'read' else OPERATION_PERMISSIONS[operation]
    evidence = verifier(token, repository_name, role, expires_at)
    if (not isinstance(evidence, dict) or evidence.get('fineGrained') is not True
            or evidence.get('repositoryIds') != [record['identity']['repositoryNumericId']]
            or evidence.get('expiresAt') != expires_at or evidence.get('permissions') != expected):
        raise AppError('PAT repository, permission, or expiry scope is invalid')
    store_host_credential(credential_root or (pathlib.Path.home() / '.config/ai-council'), role, token)
    return {'schema': 1, 'action': 'pat-accepted', 'role': role, 'expiresAt': expires_at, 'status': 'accepted'}


def revoke_pat(role, credential_root=None, repository_name=None):
    if not isinstance(repository_name, str) or not repository_name:
        raise AppError('PAT revocation requires the exact repository')
    if role not in ('read', 'write'):
        raise AppError('PAT role is invalid')
    path = secure_app_directory(credential_root or (pathlib.Path.home() / '.config/ai-council')) / f'github-{role}-token'
    if path.is_symlink():
        raise AppError('PAT credential path must not be a symlink')
    if path.exists():
        details = path.lstat()
        if not stat.S_ISREG(details.st_mode) or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) != 0o600:
            raise AppError('PAT credential is unsafe')
        path.unlink()
    return {'schema': 1, 'action': 'pat-revoke', 'role': role, 'status': 'removed-local', 'remoteRevocation': 'required-explicit'}


def issue_credential(repository_name, operation, key_root=None, journal_root=None, transport=None, now=None, expected_app=None, expected_installation=None, repository_only=False):
    if operation not in OPERATION_PERMISSIONS:
        raise AppError('GitHub App operation is invalid')
    if repository_only and operation not in ('publication-read', 'publication-write'):
        raise AppError('GitHub App operation is invalid')
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    record = find_app_journal(journal_root, repository_name)
    if record['status'] == 'revoked':
        raise AppError('GitHub App installation is revoked')
    identity = record['identity']
    installation = record['accepted'].get('installation', {})
    if expected_app is not None and identity['appId'] != app_id(expected_app):
        raise AppError('Configured GitHub App identity does not match the journal')
    if expected_installation is not None and installation.get('id') != installation_id(expected_installation):
        raise AppError('Configured GitHub App installation does not match the journal')
    issued = clock_seconds(now)
    verify_installation(identity, installation.get('id'), key_root, journal_root, transport, now=now)
    permissions = dict(OPERATION_PERMISSIONS[operation])
    if repository_only:
        permissions.pop('organization_projects')
    jwt = sign_jwt(key_root, identity['appId'], now=issued)
    credential = request_installation_token(identity, installation['id'], permissions, jwt, transport, now=now)
    credential['operation'] = operation
    return credential


def configured_app_identity(config):
    configured = config.get('app') if isinstance(config, dict) else None
    if not isinstance(configured, dict):
        raise AppError('App-ready configuration lacks exact App identity')
    return app_id(configured.get('appId')), installation_id(configured.get('installationId'))


def activation_markers(journal_root, identity, installation_override=None):
    key = app_journal_key(identity)
    installation = installation_override
    if installation is None and journal_root is not None:
        installation = load_app_journal(journal_root, key)['accepted']['installation']['id']
    suffix = f'-{installation_id(installation)}' if installation is not None else ''
    return {
        'branch': f'chore/ai-council-app-{key[:12]}{suffix}',
        'title': f'Activate AI Council App [app:{key}]',
        'body': f'App activation request {key}',
    }


def activation_git(path, *arguments):
    try:
        return git_output(pathlib.Path(path), *arguments)
    except ValueError as error:
        raise AppError('Activation Git operation failed or conflicts with the clone') from error


def activation_git_bytes(path, *arguments):
    try:
        result = subprocess.run(['git', '-C', str(path), *arguments], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AppError('Activation Git read failed') from error
    if result.returncode:
        raise AppError('Activation Git content is unavailable')
    return result.stdout


def remote_activation_head(repository_name, branch, transport, credential=None):
    try:
        payload = call_api(transport, 'GET', f'/repos/{repository_name}/git/ref/heads/{branch}', credential=credential)
    except AppNotFound:
        return None
    head = payload.get('object', {}).get('sha')
    if not isinstance(head, str) or not re.fullmatch(r'[a-f0-9]{40}', head):
        raise AppError('Activation remote head is invalid')
    return head


def validate_activation_pr(record, pr, expected_head=None, allow_closed_unmerged=False):
    identity = record['identity']
    accepted = record['accepted'].get('activation', {})
    activation_installation = accepted.get('installationId') or record['accepted']['installation']['id']
    markers = activation_markers(None, identity, activation_installation)
    expected_number = accepted.get('number')
    if not isinstance(pr, dict):
        raise AppError('Activation PR is invalid')
    state = pr.get('state')
    if state == 'open':
        pr = dict(pr, state='OPEN')
    elif state == 'closed' and pr.get('merged_at') is not None:
        pr = dict(pr, state='MERGED')
    elif state == 'closed' and allow_closed_unmerged:
        pr = dict(pr, state='CLOSED')
    elif state not in ('OPEN', 'MERGED'):
        raise AppError('Activation PR is closed without a verified merge')
    number = pr.get('number')
    if (type(number) is not int or number < 1
            or expected_number is not None and number != expected_number
            or pr.get('html_url') != f'https://github.com/{identity["repository"]}/pull/{number}'
            or pr.get('title') != markers['title'] or pr.get('body') != markers['body']
            or pr.get('head', {}).get('ref') != markers['branch']
            or pr.get('base', {}).get('ref') != 'main'
            or pr.get('state') not in ('OPEN', 'MERGED', 'CLOSED')):
        raise AppError('Activation PR identity conflicts with the request')
    head = pr.get('head', {}).get('sha')
    if not isinstance(head, str) or not re.fullmatch(r'[a-f0-9]{40}', head):
        raise AppError('Activation PR head is invalid')
    if expected_head is not None and head != expected_head:
        raise AppError('Activation PR head changed')
    return pr


def find_activation_pr(record, transport, credential=None, allow_closed_unmerged=False):
    identity = record['identity']
    branch = activation_markers(None, identity, record['accepted']['installation']['id'])['branch']
    number = record['accepted'].get('activation', {}).get('number')
    if number is not None:
        pr = call_api(transport, 'GET', f'/repos/{identity["repository"]}/pulls/{installation_id(number)}', credential=credential)
        return validate_activation_pr(record, pr, record['accepted']['activation'].get('head'), allow_closed_unmerged=allow_closed_unmerged)
    query = urllib.parse.urlencode({'head': f'{identity["owner"]}:{branch}', 'base': 'main', 'state': 'all'})
    pulls = call_api(transport, 'GET', f'/repos/{identity["repository"]}/pulls?{query}', credential=credential)
    if not isinstance(pulls, list) or len(pulls) > 100:
        raise AppError('Activation PR listing is invalid')
    matches = [pr for pr in pulls if (
        pr.get('title') == activation_markers(None, identity, record['accepted']['installation']['id'])['title']
        and pr.get('body') == activation_markers(None, identity, record['accepted']['installation']['id'])['body']
        and pr.get('head', {}).get('ref') == branch
        and pr.get('base', {}).get('ref') == 'main'
    )]
    if len(matches) > 1:
        raise AppError('Activation PR marker is ambiguous')
    return validate_activation_pr(record, matches[0], allow_closed_unmerged=allow_closed_unmerged) if matches else None


def activation_result(record, pr):
    return {
        'schema': 1,
        'action': 'activate',
        'repository': record['identity']['repository'],
        'status': 'awaiting-human-merge',
        'pr': {
            'number': pr['number'], 'url': pr['html_url'], 'state': pr['state'],
            'headSha': pr['head']['sha'],
        },
    }


def merged_commit_graphql(repository_name, number, head, merged_at, transport, credential):
    owner, name = repository_name.split('/', 1)
    response = call_api(transport, 'POST', '/graphql', {
        'query': 'query CouncilActivationMerge($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { pullRequest(number: $number) { state mergedAt mergeCommit { oid } headRefOid baseRefName } } }',
        'variables': {'owner': owner, 'name': name, 'number': number},
    }, credential)
    if not isinstance(response, dict) or response.get('errors'):
        raise AppError('Activation merge commit is unavailable')
    pull = ((response.get('data') or {}).get('repository') or {}).get('pullRequest') or {}
    merge_commit = (pull.get('mergeCommit') or {}).get('oid')
    if (pull.get('state') != 'MERGED' or pull.get('mergedAt') != merged_at
            or pull.get('headRefOid') != head or pull.get('baseRefName') != 'main'
            or not isinstance(merge_commit, str) or not re.fullmatch(r'[a-f0-9]{40}', merge_commit)):
        raise AppError('Activation merge commit is unavailable')
    return merge_commit


def activation_status(repository_name, key_root=None, journal_root=None, transport=None):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    record = find_app_journal(journal_root, repository_name)
    if 'activation' not in record['accepted']:
        raise AppError('Activation has not created a migration PR')
    verify_installation(record['identity'], record['accepted']['installation']['id'], key_root, journal_root, transport)
    read_credential = issue_credential(repository_name, 'pr-read', key_root, journal_root, transport)
    pr = find_activation_pr(record, transport, credential=read_credential['value'])
    if pr is None or pr.get('state') == 'OPEN':
        raise AppError('Activation awaits human PR merge')
    merge_commit = pr.get('merge_commit_sha')
    if pr.get('merged_at') is not None and merge_commit is None:
        merge_commit = merged_commit_graphql(
            repository_name, pr['number'], pr['head']['sha'], pr['merged_at'], transport, read_credential['value'],
        )
    if pr.get('merged_at') is None or not isinstance(merge_commit, str) or not re.fullmatch(r'[a-f0-9]{40}', merge_commit):
        raise AppError('Activation merge commit is unavailable')
    if record['phase'] == 'activation-pr-created':
        advance_app_journal(record, 'awaiting-human-merge')
    if record['phase'] == 'awaiting-human-merge':
        advance_app_journal(record, 'complete', {'merge': {'oid': merge_commit}})
    write_app_journal(journal_root, record)
    return {
        'schema': 1, 'action': 'activate-status', 'repository': repository_name,
        'status': 'complete', 'mergeCommit': merge_commit,
    }


def write_activation_config(clone, record, base, existing_branch):
    identity = record['identity']
    path = safe_dest(clone, '.ai/council/project.json')
    relative = '.ai/council/project.json'
    try:
        base_body = activation_git_bytes(clone, 'show', f'{base}:{relative}')
        base_model = json.loads(base_body)
        current_body = path.read_bytes()
    except (OSError, json.JSONDecodeError) as error:
        raise AppError('Activation project configuration is unavailable') from error
    if not isinstance(base_model, dict) or not isinstance(base_model.get('delivery'), dict):
        raise AppError('Activation delivery configuration is invalid')
    base_delivery = base_model['delivery']
    previous = record['accepted'].get('previousActivation') or record['accepted'].get('activation')
    if (base_delivery.get('repository') != identity['repository']
            or base_delivery.get('authStatus') not in ('pending-app', 'app-ready')
            or validate_delivery_config(base_delivery)):
        raise AppError('Activation requires a valid unchanged repository configuration')
    if (base_delivery.get('authStatus') == 'pending-app' and previous is not None
            and previous.get('prState') != 'CLOSED'):
        raise AppError('Installation migration requires a human-closed unmerged previous PR')
    if base_delivery.get('authStatus') == 'app-ready':
        base_app = base_delivery.get('app')
        if (not isinstance(previous, dict) or not isinstance(base_app, dict)
                or base_app.get('appId') != identity['appId']
                or base_app.get('installationId') != previous.get('installationId')):
            raise AppError('Installation migration requires the exact previously accepted App identity')
    expected = copy.deepcopy(base_model)
    expected['delivery']['authStatus'] = 'app-ready'
    expected['delivery']['app'] = {
        'appId': identity['appId'], 'installationId': record['accepted']['installation']['id'],
    }
    body = json.dumps(expected, indent=2, ensure_ascii=True).encode() + b'\n'
    if existing_branch and activation_git(clone, 'rev-parse', 'HEAD') != base:
        if current_body != body:
            raise AppError('Existing activation branch contains an unexpected configuration change')
        return body
    if current_body != base_body:
        raise AppError('Activation base configuration contains unexpected changes')
    temporary = path.with_suffix('.tmp')
    if temporary.exists() or temporary.is_symlink():
        raise AppError('Activation configuration temporary path is invalid')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(descriptor, 'wb', closefd=True) as output:
            output.write(body)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return body


def push_activation_branch(clone, repository_name, branch, head, credential, transport):
    remote_url = f'https://github.com/{repository_name}.git'
    if activation_git(clone, 'remote', 'get-url', 'origin') != remote_url:
        raise AppError('Activation clone origin is not the canonical GitHub HTTPS remote')
    try:
        overrides = activation_git(clone, 'config', '--local', '--get-regexp', '^(url|http|credential)\\.')
    except AppError:
        overrides = ''
    if overrides.strip():
        raise AppError('Activation clone contains unsafe URL, HTTP, or credential overrides')
    credential_value = credential['value']
    remote_before = remote_activation_head(repository_name, branch, transport, credential=credential_value)
    if remote_before is not None and remote_before != head:
        raise AppError('Remote activation branch conflicts with the generated head')
    if remote_before is None:
        environment = {
            'PATH': os.environ.get('PATH', os.defpath), 'LC_ALL': 'C',
            'GH_TOKEN': credential_value, 'GH_HOST': 'github.com', 'GH_PROMPT_DISABLED': '1',
            'GIT_TERMINAL_PROMPT': '0', 'GIT_TRACE': '0', 'GIT_CURL_VERBOSE': '0',
            'GIT_TRACE_PERFORMANCE': '0', 'GIT_OPTIONAL_LOCKS': '0',
            'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
            'XDG_CONFIG_HOME': os.devnull, 'HOME': os.devnull,
        }
        try:
            with tempfile.TemporaryDirectory(prefix='ai-council-git-') as config_dir:
                environment['GH_CONFIG_DIR'] = config_dir
                result = subprocess.run([
                    'git', '-C', str(clone), '-c', f'core.hooksPath={os.devnull}',
                    '-c', 'credential.helper=',
                    '-c', 'credential.helper=!gh auth git-credential', '-c', 'credential.useHttpPath=true',
                    'push', remote_url, branch,
                ], capture_output=True, text=True, timeout=30, env=environment)
        except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
            if remote_activation_head(repository_name, branch, transport, credential=credential_value) != head:
                raise AppError('Activation push requires exact reconciliation') from error
        else:
            if result.returncode and remote_activation_head(repository_name, branch, transport, credential=credential_value) != head:
                raise AppError('Activation push requires exact reconciliation')
    if remote_activation_head(repository_name, branch, transport, credential=credential_value) != head:
        raise AppError('Activation remote head could not be verified')


def validate_previous_activation(pr):
    if pr is None:
        raise AppError('Previous activation PR is unavailable')
    if pr.get('state') == 'OPEN':
        raise AppError('Previous activation PR requires explicit human closure before reinstall activation')
    if pr.get('state') not in ('CLOSED', 'MERGED'):
        raise AppError('Previous activation PR state is invalid')
    return pr


def activate_app(repository_name, clone_path, key_root=None, journal_root=None, transport=None, now=None):
    key_root = key_root or default_key_root()
    journal_root = journal_root or default_journal_root()
    record = find_app_journal(journal_root, repository_name)
    identity = record['identity']
    current_installation = record['accepted']['installation']['id']
    verify_installation(identity, current_installation, key_root, journal_root, transport, now=now)
    if ('activation' in record['accepted']
            and record['accepted']['activation'].get('installationId') != current_installation):
        read_credential = issue_credential(repository_name, 'pr-read', key_root, journal_root, transport, now=now)
        previous_pr = find_activation_pr(record, transport, credential=read_credential['value'], allow_closed_unmerged=True)
        validate_previous_activation(previous_pr)
        record['accepted']['previousActivation'] = {
            **record['accepted'].pop('activation'), 'prState': previous_pr['state'],
        }
        record['phase'] = 'installation-verified'
        record['status'] = 'running'
        record['error'] = None
        write_app_journal(journal_root, record)
    if 'activation' in record['accepted']:
        read_credential = issue_credential(repository_name, 'pr-read', key_root, journal_root, transport, now=now)
        pr = find_activation_pr(record, transport, credential=read_credential['value'])
        if pr is None:
            raise AppError('Accepted activation PR is unavailable')
        if pr['state'] == 'MERGED':
            return activation_status(repository_name, key_root, journal_root, transport)
        return activation_result(record, pr)
    clone = pathlib.Path(clone_path)
    if clone.is_symlink() or not clone.is_dir() or (clone / '.git').is_symlink() or not (clone / '.git').exists():
        raise AppError('Activation clone is invalid')
    if activation_git(clone, 'status', '--porcelain'):
        raise AppError('Activation clone contains unrelated or uncommitted changes')
    branch = activation_markers(None, identity, record['accepted']['installation']['id'])['branch']
    current = activation_git(clone, 'branch', '--show-current')
    read_credential = issue_credential(repository_name, 'pr-read', key_root, journal_root, transport, now=now)
    base = remote_activation_head(repository_name, 'main', transport, credential=read_credential['value'])
    if base is None:
        raise AppError('Activation base branch is unavailable')
    existing_branch = current != 'main'
    if current == 'main':
        if activation_git(clone, 'rev-parse', 'HEAD') != base:
            raise AppError('Activation clone base differs from remote main')
        try:
            existing = activation_git(clone, 'rev-parse', '--verify', f'refs/heads/{branch}')
        except AppError:
            existing = None
        if existing is not None:
            raise AppError('Activation branch already exists outside its expected clone state')
        activation_git(clone, 'switch', '-c', branch)
    elif current != branch:
        raise AppError('Activation clone must be on main or its exact migration branch')
    else:
        branch_head = activation_git(clone, 'rev-parse', branch)
        if branch_head != base and activation_git(clone, 'rev-parse', f'{branch}^') != base:
            raise AppError('Activation branch must be clean at base or contain exactly one configuration commit')
    from tools import council_project_credentials
    from tools.council_delivery import load_delivery_config
    from tools.council_github import check as check_delivery
    from tools.council_github import https_transport as github_https_transport
    delivery = load_delivery_config(clone)
    project_checked = False
    if isinstance(delivery, dict) and (delivery.get('project') or {}).get('ownerType') == 'user' and (
            council_project_credentials.available('project-read') or council_project_credentials.available('project-write')):
        try:
            project_read = council_project_credentials.load('project-read', delivery)
            council_project_credentials.load('project-write', delivery)
            delivery_errors = check_delivery(delivery, github_https_transport, credential=project_read)
        except (council_project_credentials.ProjectCredentialError, ValueError) as error:
            raise AppError('Project credential precheck failed') from error
        if delivery_errors:
            raise AppError('Project delivery precheck failed')
        project_checked = True
    if not project_checked:
        for operation in ('delivery-read', 'publication-read', 'publication-write'):
            issue_credential(repository_name, operation, key_root, journal_root, transport, now=now)
    for operation in ('issue-read', 'issue-write', 'pr-read', 'pr-write'):
        issue_credential(repository_name, operation, key_root, journal_root, transport, now=now)
    activation_credential = issue_credential(repository_name, 'activation-write', key_root, journal_root, transport, now=now)
    write_activation_config(clone, record, base, existing_branch)
    if activation_git(clone, 'status', '--porcelain', '--', '.ai/council/project.json'):
        activation_git(clone, 'add', '.ai/council/project.json')
        activation_git(clone, '-c', 'user.name=AI Council Provisioner', '-c', 'user.email=ai-council@localhost', 'commit', '-m', 'Activate GitHub App broker')
    head = activation_git(clone, 'rev-parse', 'HEAD')
    if head == base or activation_git(clone, 'rev-parse', 'HEAD^') != base:
        raise AppError('Activation branch must contain exactly one configuration commit')
    if (activation_git(clone, 'rev-list', '--count', f'{base}..HEAD') != '1'
            or activation_git(clone, 'diff', '--name-only', f'{base}..HEAD') != '.ai/council/project.json'):
        raise AppError('Activation branch contains unrelated changes')
    expected_body = write_activation_config(clone, record, base, True)
    if activation_git_bytes(clone, 'show', 'HEAD:.ai/council/project.json') != expected_body:
        raise AppError('Activation commit content differs from the exact generated configuration')
    push_activation_branch(clone, repository_name, branch, head, activation_credential, transport)
    pr = find_activation_pr(record, transport, credential=activation_credential['value'])
    if pr is None:
        markers = activation_markers(None, identity, record['accepted']['installation']['id'])
        try:
            pr = call_api(transport, 'POST', f'/repos/{repository_name}/pulls', {
                'title': markers['title'], 'body': markers['body'], 'head': branch, 'base': 'main',
            }, activation_credential['value'])
        except AppError as error:
            pr = find_activation_pr(record, transport, credential=activation_credential['value'])
            if pr is None:
                raise AppError('Activation PR creation requires exact reconciliation') from error
    validate_activation_pr(record, pr, head)
    accepted = {'activation': {
        'number': pr['number'], 'url': pr['html_url'], 'branch': branch,
        'base': base, 'head': head, 'installationId': current_installation,
    }}
    if APP_PHASES.index(record['phase']) < APP_PHASES.index('activation-pr-created'):
        advance_app_journal(record, 'activation-pr-created', accepted)
        write_app_journal(journal_root, record)
    elif record['accepted'].get('activation') != accepted['activation']:
        raise AppError('Recovered activation PR conflicts with the journal')
    if record['phase'] == 'activation-pr-created':
        advance_app_journal(record, 'awaiting-human-merge')
    write_app_journal(journal_root, record)
    return activation_result(record, pr)


def with_app_locks(function):
    signature = inspect.signature(function)
    @functools.wraps(function)
    def locked(*args, **kwargs):
        bound = signature.bind_partial(*args, **kwargs)
        repository_name = bound.arguments.get('repository_name')
        if repository_name is None and isinstance(bound.arguments.get('identity'), dict):
            repository_name = bound.arguments['identity']['repository']
        if not isinstance(repository_name, str):
            raise AppError('GitHub App lock repository is invalid')
        journal_root = bound.arguments.get('journal_root') or default_journal_root()
        if getattr(APP_LOCK_STATE, 'depth', 0):
            APP_LOCK_STATE.depth += 1
            try:
                return function(*args, **kwargs)
            finally:
                APP_LOCK_STATE.depth -= 1
        with app_locks(journal_root, None, repository_name):
            APP_LOCK_STATE.depth = 1
            try:
                return function(*args, **kwargs)
            finally:
                APP_LOCK_STATE.depth = 0
    return locked


APP_LOCK_STATE = threading.local()
for operation_name in (
    'register_app', 'adopt_app', 'verify_installation', 'doctor_app', 'rotate_key',
    'revoke_installation', 'reinstall_installation', 'accept_pat', 'revoke_pat', 'issue_credential',
    'activate_app', 'activation_status',
):
    globals()[operation_name] = with_app_locks(globals()[operation_name])


def dispatch(arguments):
    if arguments.action == 'preview':
        return store_manifest_preview_result(preview(arguments))
    if arguments.action == 'register':
        code = getpass.getpass('Manifest conversion code: ')
        return register_app(arguments.repository, arguments.app_name, arguments.state, code)
    if arguments.action == 'adopt':
        return adopt_app(arguments.repository, arguments.app_id, arguments.app_slug, arguments.key_file)
    if arguments.action == 'install':
        record = find_app_journal(default_journal_root(), arguments.repository, arguments.app_id)
        return verify_installation(record['identity'], arguments.installation_id)
    if arguments.action == 'doctor':
        return doctor_app(arguments.repository)
    if arguments.action == 'activate':
        if arguments.status:
            return activation_status(arguments.repository)
        return activate_app(arguments.repository, arguments.path)
    if arguments.action == 'rotate':
        return rotate_key(arguments.repository, arguments.replacement_key)
    if arguments.action == 'revoke':
        return revoke_installation(arguments.repository)
    if arguments.action == 'reinstall':
        return reinstall_installation(arguments.repository, arguments.app_id, arguments.installation_id)
    if arguments.action == 'pat-preview':
        return pat_preview(arguments.repository)
    if arguments.action == 'pat-accept':
        token = getpass.getpass('Fine-grained PAT: ')
        return accept_pat(arguments.repository, arguments.role, arguments.expires_at, token)
    if arguments.action == 'pat-revoke':
        return revoke_pat(arguments.role, repository_name=arguments.repository)
    if arguments.action.startswith('project-pat-'):
        from tools import council_project_credentials
        from tools.council_delivery import load_delivery_config
        try:
            config = load_delivery_config(arguments.path)
            if not isinstance(config, dict):
                raise AppError('Project delivery configuration is required')
            if arguments.action == 'project-pat-preview':
                return council_project_credentials.preview(arguments.role)
            if arguments.action == 'project-pat-accept':
                token = getpass.getpass('Classic Project PAT: ')
                return council_project_credentials.accept(arguments.role, token, arguments.expires_at, config)
            return council_project_credentials.revoke(arguments.role)
        except council_project_credentials.ProjectCredentialError as error:
            raise AppError(str(error)) from error
    raise AppError(f'GitHub App {arguments.action} is not available before its owning implementation task')


def main(argv=None):
    try:
        arguments = parse_command(sys.argv[1:] if argv is None else argv)
        result = dispatch(arguments)
    except argparse.ArgumentError as error:
        print(f'Invalid GitHub App invocation: {error.message}', file=sys.stderr)
        return 2
    except AppError as error:
        print(f'GitHub App operation failed: {error}', file=sys.stderr)
        return 1
    except Exception:
        print('GitHub App operation failed: unexpected operation error', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
