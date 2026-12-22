#!/usr/bin/env python3
import argparse
import concurrent.futures
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import pathlib
import re
import shlex
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_automation import cao_request, launch_arguments, read_session_terminals
from tools.council_planning import (
    items_revision, load_plan, planning_lock, validate_plan, write_plan,
)
from tools.council_github import atomic_write
from tools.council_runs import http_terminal_transport, link_run, read_current_terminal
from tools.council_review import (
    MAX_INPUT_BYTES as MAX_REVIEW_INPUT_BYTES,
    assign_reviewer, load_review, load_reviews, record_reviewer, resolve_review, start_review, synthesize_review,
)
from tools.council_workflow import (
    artifact_digest, default_manifest, load_manifest, safe_path, validate_manifest, write_manifest,
)


MAX_STATE_BYTES = 64 * 1024
STAGES = ('discovery', 'architecture', 'review', 'synthesis', 'awaiting-approval', 'planning', 'complete')
STATUSES = ('ready', 'running', 'waiting-approval', 'complete', 'failed', 'uncertain')
STATE_FIELDS = {
    'schema', 'name', 'description', 'stage', 'status', 'artifacts', 'sessions', 'runs', 'providerRuns',
    'baseline', 'worktree', 'reviewId', 'error', 'replacements', 'createdAt', 'updatedAt',
}
PROVIDERS = {
    'discovery': ('developer', 'kimi_cli'), 'architecture': ('developer', 'kimi_cli'),
    'planning': ('developer', 'kimi_cli'), 'synthesis': ('developer', 'kimi_cli'),
    'claude': ('reviewer', 'claude_code'), 'codex': ('reviewer', 'codex'),
}


class BootstrapError(ValueError):
    pass


class BootstrapUncertain(BootstrapError):
    def __init__(self, message, session):
        super().__init__(message)
        self.session = session


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def bounded(value, label, maximum, minimum=1):
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
        raise BootstrapError(f'{label} must contain {minimum} to {maximum} characters')
    return value.strip()


def bootstrap_path(root):
    coordination = os.environ.get('COUNCIL_BOOTSTRAP_COORDINATION_ROOT')
    base = pathlib.Path(coordination).resolve() if coordination else root
    return safe_path(base, '.ai/council/runtime/bootstrap.json')


def new_state(name, description):
    observed = utc_now()
    return {
        'schema': 1, 'name': bounded(name, 'Application name', 100),
        'description': bounded(description, 'Application description', 4000),
        'stage': 'discovery', 'status': 'ready', 'artifacts': {}, 'sessions': {}, 'runs': {}, 'providerRuns': {},
        'baseline': '', 'worktree': '', 'reviewId': None, 'error': None, 'replacements': {}, 'createdAt': observed, 'updatedAt': observed,
    }


def validate_state(state):
    if not isinstance(state, dict) or set(state) != STATE_FIELDS or state.get('schema') != 1:
        raise BootstrapError('Bootstrap state schema is invalid')
    bounded(state['name'], 'Application name', 100)
    bounded(state['description'], 'Application description', 4000)
    if state['stage'] not in STAGES or state['status'] not in STATUSES:
        raise BootstrapError('Bootstrap stage or status is invalid')
    if not isinstance(state['baseline'], str) or (state['baseline'] and not re.fullmatch(r'[a-f0-9]{40,64}', state['baseline'])):
        raise BootstrapError('Bootstrap baseline is invalid')
    if not isinstance(state['worktree'], str) or len(state['worktree']) > 256 or (state['worktree'] and (state['worktree'].startswith('/') or '..' in pathlib.Path(state['worktree']).parts)):
        raise BootstrapError('Bootstrap worktree is invalid')
    for field in ('artifacts', 'sessions', 'runs', 'replacements'):
        if not isinstance(state[field], dict) or len(state[field]) > 20:
            raise BootstrapError('Bootstrap state maps are invalid')
        for key, value in state[field].items():
            key_limit = 256 if field == 'artifacts' else 100
            if not isinstance(key, str) or len(key) > key_limit or not isinstance(value, str) or len(value) > 256:
                raise BootstrapError('Bootstrap state identity is invalid')
    if not isinstance(state['providerRuns'], dict) or len(state['providerRuns']) > 20:
        raise BootstrapError('Bootstrap provider identities are invalid')
    for role, identity in state['providerRuns'].items():
        if role not in PROVIDERS or not isinstance(identity, dict) or set(identity) != {'terminalId', 'session', 'incarnation', 'provider', 'worktree'}:
            raise BootstrapError('Bootstrap provider identity is invalid')
        if not isinstance(identity['terminalId'], str) or not re.fullmatch(r'[a-f0-9]{8}', identity['terminalId']):
            raise BootstrapError('Bootstrap provider terminal is invalid')
        for field in ('session', 'incarnation', 'provider', 'worktree'):
            if not isinstance(identity[field], str) or not 1 <= len(identity[field]) <= 4096:
                raise BootstrapError('Bootstrap provider identity is invalid')
        if identity['provider'] != PROVIDERS[role][1] or not pathlib.Path(identity['worktree']).is_absolute():
            raise BootstrapError('Bootstrap provider identity is invalid')
    if state['reviewId'] is not None and (not isinstance(state['reviewId'], str) or not re.fullmatch(r'[a-f0-9]{64}', state['reviewId'])):
        raise BootstrapError('Bootstrap review identity is invalid')
    if state['error'] is not None and (not isinstance(state['error'], str) or len(state['error']) > 500):
        raise BootstrapError('Bootstrap diagnostic is invalid')
    for field in ('createdAt', 'updatedAt'):
        if not isinstance(state[field], str) or not state[field].endswith('Z'):
            raise BootstrapError('Bootstrap timestamp is invalid')
    return state


def write_state(root, state):
    validate_state(state)
    state['updatedAt'] = utc_now()
    body = json.dumps(state, separators=(',', ':'), sort_keys=True, ensure_ascii=True).encode() + b'\n'
    if len(body) > MAX_STATE_BYTES:
        raise BootstrapError('Bootstrap state exceeds its size bound')
    path = bootstrap_path(root)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    atomic_write(path, body)
    return state


def load_state(root):
    path = bootstrap_path(root)
    try:
        if path.is_symlink() or not path.is_file():
            raise BootstrapError('Bootstrap state is unavailable')
        with path.open('rb') as source:
            body = source.read(MAX_STATE_BYTES + 1)
        if len(body) > MAX_STATE_BYTES:
            raise BootstrapError('Bootstrap state exceeds its size bound')
        state = json.loads(body)
        if isinstance(state, dict) and state.get('schema') == 1:
            state.setdefault('baseline', '')
            state.setdefault('worktree', '')
            state.setdefault('providerRuns', {})
            state.setdefault('replacements', {})
        return validate_state(state)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BootstrapError('Bootstrap state is unavailable or malformed') from error


def public_state(state):
    return {key: value for key, value in state.items() if key != 'description'}


def cao_runner(arguments):
    try:
        if arguments[:2] == ['cao', 'launch']:
            path, payload = launch_arguments(arguments)
            return json.dumps(cao_request('POST', path, payload), separators=(',', ':'))
        if arguments[:3] == ['cao', 'session', 'list']:
            return json.dumps(cao_request('GET', '/sessions'), separators=(',', ':'))
        if arguments[:3] == ['cao', 'session', 'send']:
            session = arguments[3]
            terminal = arguments[arguments.index('--terminal') + 1]
            prompt = arguments[arguments.index('--terminal') + 2]
            query = urllib.parse.urlencode({'message': prompt, 'sender_id': 'dashboard'})
            return json.dumps(cao_request('POST', f'/terminals/{urllib.parse.quote(terminal, safe="")}/input?{query}'), separators=(',', ':'))
        raise ValueError('Unsupported CAO command')
    except (OSError, ValueError) as error:
        raise OSError('CAO launch failed') from error


def list_active_sessions(runner=None):
    runner = runner or cao_runner
    try:
        payload = json.loads(runner(['cao', 'session', 'list', '--json']))
    except (OSError, TypeError, json.JSONDecodeError) as error:
        raise BootstrapError('Active CAO sessions are unavailable') from error
    if not isinstance(payload, list) or len(payload) > 200:
        raise BootstrapError('Active CAO session list is invalid')
    sessions = set()
    for entry in payload:
        if not isinstance(entry, dict):
            raise BootstrapError('Active CAO session entry is invalid')
        session = entry.get('session')
        if not isinstance(session, str) or not re.fullmatch(r'[a-z0-9-]{1,128}', session):
            raise BootstrapError('Active CAO session identity is invalid')
        sessions.add(session)
    return sessions


def default_result_reader(terminal_id):
    try:
        payload = cao_request('GET', f'/terminals/{urllib.parse.quote(terminal_id, safe="")}/output?mode=full')
    except (OSError, ValueError) as error:
        raise BootstrapError('Provider result is unavailable') from error
    if not isinstance(payload, dict) or not isinstance(payload.get('output'), str):
        raise BootstrapError('Provider result is malformed')
    return {'success': True, 'output': payload['output']}


def run_provider(root, role, session, worktree, prompt, runner=None, terminal_lister=None,
                 terminal_reader=None, result_reader=None, poll_interval=2, maximum_polls=300, resume=False,
                 identity_recorder=None, read_result=True, allow_resume_send=True):
    if role not in PROVIDERS:
        raise BootstrapError('Provider role is invalid')
    bounded(session, 'Session name', 100)
    bounded(worktree, 'Worktree', 4096)
    bounded(prompt, 'Provider prompt', 16000)
    profile, provider = PROVIDERS[role]
    runner = runner or cao_runner
    terminal_lister = terminal_lister or read_session_terminals
    if terminal_reader is None:
        def terminal_reader(terminal_id):
            current = read_current_terminal(terminal_id, http_terminal_transport, cao_url=os.environ.get('CAO_API_URL', 'http://127.0.0.1:9889'))
            current['worktree'] = current.get('worktree') or current.get('working_directory') or worktree
            return current
    if role in ('claude', 'codex') and read_result:
        result_reader = result_reader or default_result_reader
    expected_session = session if session.startswith('cao-') else f'cao-{session}'
    def validate_current(current):
        if not isinstance(current, dict) or current.get('id') != terminal_id or current.get('provider') != provider:
            raise BootstrapError('Provider terminal identity does not match the requested role')
        current_session = current.get('sessionName') or current.get('session_name')
        current_worktree = current.get('worktree')
        if current_session != expected_session or not isinstance(current_worktree, str) or pathlib.Path(current_worktree).resolve() != pathlib.Path(worktree).resolve():
            raise BootstrapError('Provider session or worktree does not match the request')
        if not isinstance(current.get('session_incarnation_id'), str) or not current['session_incarnation_id'].strip():
            raise BootstrapError('Provider session incarnation is unavailable')
    observed_identity = None

    def record_current(current):
        nonlocal observed_identity
        validate_current(current)
        identity = {
            'terminalId': terminal_id, 'session': expected_session,
            'incarnation': current['session_incarnation_id'], 'provider': provider,
            'worktree': str(pathlib.Path(current['worktree']).resolve()),
        }
        if observed_identity is not None and identity != observed_identity:
            raise BootstrapError('Provider terminal identity changed during execution')
        if observed_identity is None and identity_recorder is not None:
            identity_recorder(identity)
        observed_identity = identity

    dispatch_observed = not resume
    previous_output_generation = None
    try:
        if resume:
            terminals = terminal_lister(expected_session)
            if not isinstance(terminals, list) or len(terminals) != 1 or not isinstance(terminals[0], dict):
                raise BootstrapError('Exact provider session is unavailable for resume')
            terminal_id = terminals[0].get('id')
            if not isinstance(terminal_id, str):
                raise BootstrapError('Provider terminal identity is invalid')
            previous = terminal_reader(terminal_id)
            record_current(previous)
            previous_output_generation = previous.get('output_generation')
            dispatch_observed = previous.get('status') == 'processing'
            if not dispatch_observed:
                if not allow_resume_send:
                    raise BootstrapError('Original provider turn is not processing; refusing to resend the prompt')
                runner(['cao', 'session', 'send', expected_session, '--terminal', terminal_id, prompt, '--async'])
        else:
            arguments = [
                'cao', 'launch', '--agents', profile, '--provider', provider,
                '--session-name', session, '--working-directory', worktree,
                '--headless', '--async', '--auto-approve',
            ]
            if role in ('claude', 'codex'):
                for grant in ('@builtin', 'fs_read', 'fs_list', 'fs_write', '@cao-mcp-server'):
                    arguments.extend(['--allowed-tools', grant])
            arguments.append(prompt)
            runner(arguments)
    except OSError as error:
        raise BootstrapUncertain('Provider launch outcome is uncertain', expected_session) from error
    if not resume:
        terminals = terminal_lister(expected_session)
    if not isinstance(terminals, list) or len(terminals) != 1 or not isinstance(terminals[0], dict):
        raise BootstrapError('Exactly one provider terminal is required')
    terminal_id = terminals[0].get('id')
    if not isinstance(terminal_id, str):
        raise BootstrapError('Provider terminal identity is invalid')
    current = None
    for attempt in range(maximum_polls):
        current = terminal_reader(terminal_id)
        record_current(current)
        status = current.get('status')
        terminal = status in ('completed', 'idle', 'failed', 'error')
        if not dispatch_observed:
            output_generation = current.get('output_generation')
            dispatch_observed = status == 'processing' or (
                terminal and isinstance(previous_output_generation, int)
                and isinstance(output_generation, int) and output_generation > previous_output_generation
            )
        if terminal and dispatch_observed:
            break
        if poll_interval:
            time.sleep(poll_interval)
    else:
        raise BootstrapUncertain('Provider polling timed out', expected_session)
    validate_current(current)
    if current.get('status') in ('failed', 'error'):
        raise BootstrapError('Provider reported a failed result')
    result = {'terminalId': terminal_id, 'session': expected_session,
              'incarnation': current.get('session_incarnation_id'), 'output': ''}
    if result_reader is not None and read_result:
        try:
            payload = result_reader(terminal_id)
        except BootstrapError as error:
            raise BootstrapUncertain('Provider result outcome is uncertain', expected_session) from error
        if not isinstance(payload, dict) or payload.get('success') is not True or not isinstance(payload.get('output'), str):
            raise BootstrapError('Provider did not return a usable structured result')
        result['output'] = payload['output'][:MAX_STATE_BYTES]
    return result


def extract_json(output):
    if not isinstance(output, str) or len(output) > MAX_STATE_BYTES:
        raise BootstrapError('Provider JSON result is unavailable or too large')
    decoder = json.JSONDecoder()
    found = []
    for index, character in enumerate(output):
        if character != '{':
            continue
        try:
            value, end = decoder.raw_decode(output[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            found.append(value)
    if not found:
        raise BootstrapError('Provider returned no valid JSON object')
    structured = [value for value in found if 'status' in value]
    return structured[-1] if structured else found[-1]


def git(root, *args):
    try:
        return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise BootstrapError('Git bootstrap operation failed') from error


def state_for_review(root, review):
    if bootstrap_path(root).exists():
        state = load_state(root)
    else:
        state = new_state(pathlib.Path(root).name, 'Resume existing product inception')
    state['reviewId'] = review['reviewId']
    state['artifacts'][review['artifact']] = review['artifactHash']
    return state


def complete_synthesis(root, review_id, runner=None, terminal_lister=None, terminal_reader=None,
                       result_reader=None, session='bootstrap-synthesis', reconcile=False,
                       active_session_lister=None, recovery_session=None, working_directory_reader=None):
    root = pathlib.Path(root).resolve()
    review = load_review(root, review_id)
    state = state_for_review(root, review)
    if review['synthesis']['status'] == 'complete':
        state['stage'] = 'awaiting-approval'
        state['status'] = 'waiting-approval'
        state['error'] = None
        return write_state(root, state)
    if any(reviewer['status'] != 'complete' for reviewer in review['reviewers']):
        raise BootstrapError('Both independent reviewers must complete before synthesis')
    output_path = safe_path(root, '.ai/council/runtime/review-input/synthesis.json')
    existing_session = state['sessions'].get('synthesis')
    if reconcile:
        if (state['stage'] != 'synthesis' or state['status'] not in ('failed', 'uncertain')
                or not existing_session or review['resolution'] is not None):
            raise BootstrapError('Only unresolved failed or uncertain synthesis can be reconciled')
        if output_path.is_symlink() or output_path.exists():
            raise BootstrapError('Existing synthesis output requires review before reconciliation')
        sessions = active_session_lister() if active_session_lister else list_active_sessions(runner)
        if existing_session in sessions:
            raise BootstrapError('The recorded synthesis session is still active')
        recovery_session = recovery_session or f'bootstrap-synthesis-recovery-{uuid.uuid4().hex[:12]}'
        recovery_session = bounded(recovery_session, 'Recovery session', 95)
        expected_recovery = recovery_session if recovery_session.startswith('cao-') else f'cao-{recovery_session}'
        if expected_recovery in sessions:
            raise BootstrapError('The replacement synthesis session is still active')
        session = recovery_session
        existing_session = None
    elif existing_session:
        session = existing_session
    if not state['baseline']:
        state['baseline'] = git(root, 'rev-parse', 'HEAD')
    worktree = ensure_review_worktree(root, 'synthesis', state['baseline'])
    prompt = (
        f"Synthesize the exact architecture review {review_id}. Read the review and both reviewer inputs "
        f"under {root / '.ai/council/runtime'}. Do not modify the architecture or review records. "
        "Write only the required JSON synthesis to "
        f"{output_path}. Use status complete and agreement, disagreement, unresolved lists. "
        "Every entry requires summary and one or two references with provider and findingId. "
        "Reference every Claude and Codex finding exactly once across all groups; disagreement entries "
        "must include both providers. Do not approve the architecture."
    )
    if existing_session:
        session = existing_session
    relative_output = '.ai/council/runtime/review-input/synthesis.json'
    provider_options = {
        'terminal_lister': terminal_lister, 'terminal_reader': terminal_reader,
        'working_directory_reader': working_directory_reader,
    }
    result = None
    expected_output = state['artifacts'].get(relative_output)
    if expected_output is not None:
        if stable_artifact_digest(root, output_path) != expected_output:
            raise BootstrapError('Recorded synthesis output identity does not match current content')
        result = recorded_provider_result(state, 'synthesis')
    elif adopt_late_artifact(
        root, state, 'synthesis', relative_output, output_path, provider_options,
        allow_late=bool(existing_session) and state['status'] in ('failed', 'uncertain')
        and (output_path.is_symlink() or output_path.exists()), worktree=worktree,
    ):
        result = recorded_provider_result(state, 'synthesis')

    state['sessions']['synthesis'] = session if session.startswith('cao-') else f'cao-{session}'
    state['stage'] = 'synthesis'
    state['status'] = 'running'
    state['error'] = None
    write_state(root, state)
    if result is None:
        result = run_provider(
            root, 'synthesis', session, str(worktree), prompt, runner=runner,
            terminal_lister=terminal_lister, terminal_reader=terminal_reader,
            result_reader=result_reader, resume=bool(existing_session),
            identity_recorder=provider_identity_recorder(root, state, 'synthesis'),
        )
    current = {
        'id': result['terminalId'], 'session_name': result['session'],
        'session_incarnation_id': result['incarnation'], 'provider': 'kimi_cli',
        'worktree': str(worktree), 'status': 'completed',
    }
    record = link_run(
        root, result['terminalId'], 'local/bootstrap#1', 'bootstrap-existing', 'reviewer',
        result['incarnation'], transport=lambda request, timeout, maximum: current,
    )
    if not output_path.exists():
        payload = extract_json(result['output'])
        output_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        atomic_write(output_path, json.dumps(payload, separators=(',', ':')).encode() + b'\n')
    observed_output = stable_artifact_digest(root, output_path)
    recorded_output = state['artifacts'].get(relative_output)
    if recorded_output is not None and observed_output != recorded_output:
        raise BootstrapError('Synthesis output changed during exact recovery')
    state['artifacts'][relative_output] = observed_output
    write_state(root, state)
    synthesize_review(root, review_id, record['runId'], relative_output)
    state['sessions']['synthesis'] = result['session']
    state['runs']['synthesis'] = record['runId']
    state['stage'] = 'awaiting-approval'
    state['status'] = 'waiting-approval'
    state['error'] = None
    return write_state(root, state)


def link_provider_result(root, result, provider, worktree):
    current = {
        'id': result['terminalId'], 'session_name': result['session'],
        'session_incarnation_id': result['incarnation'], 'provider': provider,
        'worktree': str(worktree), 'status': 'completed',
    }
    return link_run(
        root, result['terminalId'], 'local/bootstrap#1', 'bootstrap-product', 'reviewer',
        result['incarnation'], transport=lambda request, timeout, maximum: current,
    )


def ensure_review_worktree(root, name, baseline, allow_provider_artifacts=False):
    worktree = safe_path(root, f'.cao/worktrees/{name}')
    branch = f'bootstrap/{name}'
    if worktree.exists():
        if worktree.is_symlink() or git(worktree, 'branch', '--show-current') != branch or git(worktree, 'rev-parse', 'HEAD') != baseline:
            raise BootstrapError(f'{name} worktree does not match the exact review baseline')
    else:
        git(root, 'worktree', 'add', '-b', branch, str(worktree), baseline)
    status = git(worktree, 'status', '--porcelain', '--untracked-files=all')
    if status:
        lines = status.splitlines()
        allowed = re.compile(rf'\?\? \.ai/council/runtime/review-provider-input/[a-f0-9]{{64}}/{name}\.json')
        if not allow_provider_artifacts or any(not allowed.fullmatch(line) for line in lines):
            raise BootstrapError(f'{name} worktree has uncommitted changes')
    return worktree


def default_working_directory_reader(terminal_id):
    payload = cao_request('GET', f'/terminals/{urllib.parse.quote(terminal_id, safe="")}/working-directory')
    if not isinstance(payload, dict):
        raise BootstrapError('Provider working directory is unavailable')
    return payload


def provider_identity_recorder(root, state, role):
    def record(identity):
        state['providerRuns'][role] = identity
        state['sessions'][role] = identity['session']
        write_state(root, state)
    return record


def locked_provider_identity_recorder(root, role, lock):
    def record(identity):
        with lock:
            state = load_state(root)
            state['providerRuns'][role] = identity
            state['sessions'][role] = identity['session']
            write_state(root, state)
    return record


def stable_artifact_bytes(root, path, maximum=1024 * 1024):
    root_input = pathlib.Path(os.path.abspath(root))
    path = pathlib.Path(os.path.abspath(path)) if pathlib.Path(path).is_absolute() else root_input / pathlib.Path(path)
    root = root_input.resolve()
    try:
        parts = path.relative_to(root_input).parts
    except ValueError:
        parts = path.relative_to(root).parts
    directory = os.open(root, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        if not parts:
            raise BootstrapError('Artifact path is invalid')
        for part in parts[:-1]:
            next_directory = os.open(
                part, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_DIRECTORY', 0),
                dir_fd=directory,
            )
            os.close(directory)
            directory = next_directory
        descriptor = os.open(
            parts[-1], os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0),
            dir_fd=directory,
        )
        with os.fdopen(descriptor, 'rb', closefd=True) as source:
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode) or before.st_size > maximum:
                raise BootstrapError('Artifact is not a bounded regular file')
            content = source.read(maximum + 1)
            after = os.fstat(descriptor)
            current = os.stat(parts[-1], dir_fd=directory, follow_symlinks=False)
        fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
        if len(content) > maximum or any(getattr(before, field) != getattr(after, field) for field in fields):
            raise BootstrapError('Artifact changed while it was being read')
        if not stat.S_ISREG(current.st_mode) or any(getattr(after, field) != getattr(current, field) for field in fields):
            raise BootstrapError('Artifact path changed while it was being read')
        return content, hashlib.sha256(content).hexdigest()
    except OSError as error:
        raise BootstrapError('Artifact is unavailable or is not a bounded regular file') from error
    finally:
        os.close(directory)


def stable_artifact_digest(root, path):
    return stable_artifact_bytes(root, path)[1]


def reviewer_artifact_paths(root, review_id, role):
    if not isinstance(review_id, str) or not re.fullmatch(r'[a-f0-9]{64}', review_id) or role not in ('claude', 'codex'):
        raise BootstrapError('Reviewer artifact identity is invalid')
    source = f'.cao/worktrees/{role}/.ai/council/runtime/review-provider-input/{review_id}/{role}.json'
    canonical = f'.ai/council/runtime/review-input/{review_id}/{role}.json'
    return safe_path(root, source), safe_path(root, canonical), source, canonical


def stage_reviewer_artifact(root, review_id, role):
    source_path, canonical_path, source, canonical = reviewer_artifact_paths(root, review_id, role)
    content, digest = stable_artifact_bytes(root, source_path, maximum=MAX_REVIEW_INPUT_BYTES)
    canonical_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    atomic_write(canonical_path, content)
    return {'source': source, 'input': canonical, 'digest': digest}


def adopt_late_artifact(root, state, role, relative, path, provider_options, allow_late, worktree=None):
    expected = state['artifacts'].get(relative)
    existing_session = state['sessions'].get(role)
    if not allow_late or expected is not None or not existing_session:
        return False
    provider_worktree = pathlib.Path(worktree).resolve() if worktree is not None else pathlib.Path(root).resolve()
    if not path.exists():
        if state['replacements'].get(role) == existing_session:
            return False
        raise BootstrapError(f'{role} late artifact {relative} is missing')
    terminal_lister = provider_options.get('terminal_lister') or read_session_terminals
    terminal_reader = provider_options.get('terminal_reader') or (lambda identity: read_current_terminal(
        identity, http_terminal_transport, cao_url=os.environ.get('CAO_API_URL', 'http://127.0.0.1:9889'),
    ))
    working_directory_reader = provider_options.get('working_directory_reader') or default_working_directory_reader
    terminals = terminal_lister(existing_session)
    if not isinstance(terminals, list) or len(terminals) != 1 or not isinstance(terminals[0], dict):
        raise BootstrapError('Late artifact provider session is unavailable')
    terminal_id = terminals[0].get('id')
    if not isinstance(terminal_id, str) or not re.fullmatch(r'[a-f0-9]{8}', terminal_id):
        raise BootstrapError('Late artifact terminal identity is invalid')
    current = terminal_reader(terminal_id)
    incarnation = current.get('session_incarnation_id')
    session_name = current.get('sessionName') or current.get('session_name')
    working = working_directory_reader(terminal_id)
    recorded = state['providerRuns'].get(role)
    if not isinstance(recorded, dict):
        raise BootstrapError('Late artifact has no recorded original provider identity')
    if (
        current.get('id') != terminal_id
        or current.get('provider') != PROVIDERS[role][1]
        or current.get('status') not in ('completed', 'idle')
        or session_name != existing_session
        or not isinstance(incarnation, str) or not incarnation.strip()
        or not isinstance(working, dict) or not isinstance(working.get('working_directory'), str)
        or pathlib.Path(working['working_directory']).resolve() != provider_worktree
        or recorded.get('terminalId') != terminal_id
        or recorded.get('session') != session_name
        or recorded.get('incarnation') != incarnation
        or recorded.get('provider') != current.get('provider')
        or pathlib.Path(recorded.get('worktree', '')).resolve() != provider_worktree
    ):
        raise BootstrapError('Late artifact provider identity or working directory does not match')
    digest = stable_artifact_digest(root, path)
    state['artifacts'][relative] = digest
    state['replacements'].pop(role, None)
    state['status'] = 'running'
    state['error'] = None
    write_state(root, state)
    return True


def recorded_provider_result(state, role):
    identity = state['providerRuns'].get(role)
    if not isinstance(identity, dict):
        raise BootstrapError('Recorded provider identity is unavailable')
    return {
        'terminalId': identity['terminalId'], 'session': identity['session'],
        'incarnation': identity['incarnation'], 'output': '',
    }


def reviewer_original_run(root, state, role, worktree, provider_options, statuses):
    existing_session = state['sessions'].get(role)
    if not existing_session:
        raise BootstrapError('Reviewer original session is unavailable')
    terminal_lister = provider_options.get('terminal_lister') or read_session_terminals
    terminals = terminal_lister(existing_session)
    if not isinstance(terminals, list) or len(terminals) != 1 or not isinstance(terminals[0], dict):
        raise BootstrapError('Reviewer original session is unavailable or ambiguous')
    terminal_id = terminals[0].get('id')
    if not isinstance(terminal_id, str) or not re.fullmatch(r'[a-f0-9]{8}', terminal_id):
        raise BootstrapError('Reviewer original terminal identity is invalid')
    terminal_reader = provider_options.get('terminal_reader') or (lambda identity: read_current_terminal(
        identity, http_terminal_transport, cao_url=os.environ.get('CAO_API_URL', 'http://127.0.0.1:9889'),
    ))
    working_directory_reader = provider_options.get('working_directory_reader') or default_working_directory_reader
    current = terminal_reader(terminal_id)
    working = working_directory_reader(terminal_id)
    recorded = state['providerRuns'].get(role)
    session_name = current.get('sessionName') or current.get('session_name') if isinstance(current, dict) else None
    incarnation = current.get('session_incarnation_id') if isinstance(current, dict) else None
    if (
        not isinstance(recorded, dict) or not isinstance(current, dict)
        or current.get('id') != terminal_id or current.get('provider') != PROVIDERS[role][1]
        or current.get('status') not in statuses or session_name != existing_session
        or not isinstance(incarnation, str) or not incarnation.strip()
        or not isinstance(working, dict) or not isinstance(working.get('working_directory'), str)
        or pathlib.Path(working['working_directory']).resolve() != pathlib.Path(worktree).resolve()
        or recorded.get('terminalId') != terminal_id or recorded.get('session') != session_name
        or recorded.get('incarnation') != incarnation or recorded.get('provider') != current.get('provider')
        or pathlib.Path(recorded.get('worktree', '')).resolve() != pathlib.Path(worktree).resolve()
    ):
        raise BootstrapError('Reviewer original run identity or working directory does not match')
    return recorded_provider_result(state, role), current


def generate_artifact(root, state, role, session, relative, prompt, provider_options, allow_late=False, force_new=False):
    path = safe_path(root, relative)
    if adopt_late_artifact(root, state, role, relative, path, provider_options, allow_late):
        return path
    expected = state['artifacts'].get(relative)
    if path.exists() and expected == artifact_digest(path):
        if state['replacements'].pop(role, None) is not None:
            write_state(root, state)
        return path
    if path.exists() and not expected:
        raise BootstrapError(f'{relative} already exists; explicit resume is required')
    if path.exists() and expected and expected != artifact_digest(path):
        raise BootstrapError(f'{relative} changed after its recorded stage')
    existing_session = None if force_new else state['sessions'].get(role)
    if existing_session:
        session = existing_session
    state['sessions'][role] = session if session.startswith('cao-') else f'cao-{session}'
    write_state(root, state)
    result = run_provider(
        root, role, session, str(root), prompt, resume=bool(existing_session),
        identity_recorder=provider_identity_recorder(root, state, role), **provider_options,
    )
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise BootstrapError(f'{role} did not produce a bounded {relative}')
    state['artifacts'][relative] = artifact_digest(path)
    state['replacements'].pop(role, None)
    state['sessions'][role] = result['session']
    state['status'] = 'running'
    write_state(root, state)
    return path


def run_inception(root, name=None, description=None, runner=None, terminal_lister=None,
                  terminal_reader=None, result_reader=None, reconcile=False, working_directory_reader=None,
                  recovery_session=None, active_session_lister=None):
    root = pathlib.Path(root).resolve()
    if bootstrap_path(root).exists():
        state = load_state(root)
        if name is not None and (name != state['name'] or description != state['description']):
            raise BootstrapError('Existing bootstrap identity differs; use --resume')
    else:
        if name is None:
            reviews = load_reviews(root)['reviews']
            resumable = next((item for item in reviews if item['resolution'] is None and item['synthesis']['status'] != 'complete' and all(reviewer['status'] == 'complete' for reviewer in item['reviewers'])), None)
            if resumable:
                return complete_synthesis(
                    root, resumable['reviewId'], runner=runner, terminal_lister=terminal_lister,
                    terminal_reader=terminal_reader, result_reader=result_reader,
                )
            raise BootstrapError('Bootstrap state is unavailable; start with an application name and description')
        if git(root, 'diff', '--cached', '--name-only'):
            raise BootstrapError('The Git index contains unrelated staged changes')
        state = new_state(name, description)
        state['worktree'] = os.environ.get('COUNCIL_BOOTSTRAP_WORKTREE', '')
        write_state(root, state)
    force_new_discovery = False
    if reconcile:
        if state['stage'] == 'synthesis' and state['reviewId']:
            return complete_synthesis(
                root, state['reviewId'], runner=runner, terminal_lister=terminal_lister,
                terminal_reader=terminal_reader, result_reader=result_reader, reconcile=True,
            )
        if state['stage'] != 'discovery' or state['status'] not in ('failed', 'uncertain'):
            raise BootstrapError('Only failed or uncertain discovery or unresolved synthesis can be reconciled')
        recorded_session = state['sessions'].get('discovery')
        if not recorded_session:
            raise BootstrapError('Discovery reconciliation requires a recorded provider session')
        vision = safe_path(root, 'docs/product/vision.md')
        if vision.is_symlink() or vision.exists():
            raise BootstrapError('Existing discovery vision requires review before reconciliation')
        sessions = active_session_lister() if active_session_lister else list_active_sessions(runner)
        recovery_session = recovery_session or f'bootstrap-discovery-recovery-{uuid.uuid4().hex[:12]}'
        recovery_session = bounded(recovery_session, 'Recovery session', 95)
        expected_recorded = recorded_session if recorded_session.startswith('cao-') else f'cao-{recorded_session}'
        expected_recovery = recovery_session if recovery_session.startswith('cao-') else f'cao-{recovery_session}'
        if expected_recorded in sessions:
            raise BootstrapError('The recorded discovery session is still active')
        if expected_recovery in sessions:
            raise BootstrapError('The replacement discovery session is still active')
        state['sessions']['discovery'] = expected_recovery
        state['replacements']['discovery'] = expected_recovery
        write_state(root, state)
        force_new_discovery = True
    if state['stage'] == 'awaiting-approval' or state['stage'] == 'complete':
        return state
    if state['reviewId']:
        existing_review = load_review(root, state['reviewId'])
        if existing_review['resolution'] is None and all(reviewer['status'] == 'complete' for reviewer in existing_review['reviewers']):
            if existing_review['synthesis']['status'] == 'complete':
                state['stage'] = 'awaiting-approval'
                state['status'] = 'waiting-approval'
                return write_state(root, state)
            return complete_synthesis(
                root, existing_review['reviewId'], runner=runner, terminal_lister=terminal_lister,
                terminal_reader=terminal_reader, result_reader=result_reader,
            )
    late_recovery = not force_new_discovery and state['status'] in ('failed', 'uncertain')
    provider_options = {
        'runner': runner, 'terminal_lister': terminal_lister,
        'terminal_reader': terminal_reader, 'result_reader': result_reader,
    }
    state['status'] = 'running'
    state['error'] = None
    write_state(root, state)
    set_workflow_stage(root, 'D0', 'done', 'human', [])
    vision_prompt = (
        f"Create a concise product vision for {state['name']}: {state['description']}. "
        "Make reasonable small-MVP assumptions without asking interactive questions. "
        f"Write only docs/product/vision.md under {root}. Include purpose, MVP, persistence/user flow, "
        "accessibility/responsive behavior, non-goals, measurable acceptance criteria, and assumptions. "
        "Do not write application code or modify workflow state."
    )
    discovery_session = recovery_session if force_new_discovery else state['sessions'].get('discovery', 'bootstrap-discovery')
    generate_artifact(root, state, 'discovery', discovery_session, 'docs/product/vision.md', vision_prompt, provider_options, allow_late=late_recovery, force_new=force_new_discovery)
    set_workflow_stage(root, 'D1', 'in-progress', 'kimi', ['docs/product/vision.md'])
    state['stage'] = 'architecture'
    write_state(root, state)
    architecture_prompt = (
        f"Design the smallest architecture for {state['name']} using {root / 'docs/product/vision.md'}. "
        "Choose simple existing tools, explicit file/module boundaries, persistence, interactions, accessibility, "
        "walking-skeleton slices, and deterministic host/browser/Docker tests. Avoid dependencies and scope expansion. "
        f"Write only docs/architecture/blueprint.md under {root}. Do not write application code or approve the result."
    )
    blueprint = generate_artifact(root, state, 'architecture', 'bootstrap-architecture', 'docs/architecture/blueprint.md', architecture_prompt, provider_options, allow_late=late_recovery)
    set_workflow_stage(root, 'D2', 'in-progress', 'council', ['docs/architecture/blueprint.md'])
    if not state['reviewId']:
        baseline_paths = ('docs/product/vision.md', 'docs/architecture/blueprint.md')
        staged = set(git(root, 'diff', '--cached', '--name-only', '--').splitlines())
        if not staged.issubset(baseline_paths):
            raise BootstrapError('The Git index contains unrelated staged changes')
        git(root, 'add', '--', *baseline_paths)
        staged = set(git(root, 'diff', '--cached', '--name-only', '--').splitlines())
        if not staged.issubset(baseline_paths):
            raise BootstrapError('The Git index contains unrelated staged changes')
        diff = subprocess.run(['git', '-C', str(root), 'diff', '--cached', '--quiet', '--', *baseline_paths]).returncode
        if diff:
            git(root, '-c', 'user.name=AI Council Bootstrap', '-c', 'user.email=bootstrap@localhost', 'commit', '-m', f"Define {state['name']} vision and architecture", '--', *baseline_paths)
        review = start_review(root, 'docs/architecture/blueprint.md')
        state['reviewId'] = review['reviewId']
        state['baseline'] = git(root, 'rev-parse', 'HEAD')
        state['artifacts']['docs/architecture/blueprint.md'] = review['artifactHash']
        state['stage'] = 'review'
        write_state(root, state)
    review = load_review(root, state['reviewId'])
    if review['artifactHash'] != artifact_digest(blueprint):
        raise BootstrapError('Architecture changed after review started')
    completed = []
    failures = []
    pending = []
    recovery_options = dict(provider_options, working_directory_reader=working_directory_reader)
    for role, provider in (('claude', 'claude_code'), ('codex', 'codex')):
        reviewer = next(item for item in review['reviewers'] if item['provider'] == provider)
        if reviewer['status'] != 'complete':
            resume = bool(state['sessions'].get(role))
            state['sessions'][role] = f'cao-bootstrap-{role}'
            write_state(root, state)
            worktree = ensure_review_worktree(root, role, state['baseline'], allow_provider_artifacts=True)
            source_path = reviewer_artifact_paths(root, review['reviewId'], role)[0]
            artifact_present = source_path.is_symlink() or source_path.exists()
            if resume:
                result, current = reviewer_original_run(
                    root, state, role, worktree, recovery_options,
                    ('processing', 'completed', 'idle', 'failed', 'error'),
                )
                if current['status'] in ('completed', 'idle') and artifact_present:
                    completed.append((role, provider, worktree, result))
                    continue
                if current['status'] != 'processing':
                    raise BootstrapError('Completed reviewer has no usable native artifact; refusing to resend the review')
            elif artifact_present:
                raise BootstrapError('Reviewer artifact already exists before the original review launch')
            pending.append((role, provider, worktree, resume))
    identity_lock = threading.Lock()
    def launch_reviewer(entry):
        role, provider, worktree, resume = entry
        source_path, _, source, _ = reviewer_artifact_paths(root, review['reviewId'], role)
        prompt = (
            f"Independently review {worktree / 'docs/architecture/blueprint.md'} against the product vision. "
            f"Write only findings JSON to {source_path}. Do not modify any other project or review files. "
            "Use status complete and findings. Each finding requires "
            "a short kebab-case id, severity critical/high/medium/low/info, concrete evidence, and location "
            "docs/architecture/blueprint.md:LINE. Use an empty findings array if none. Do not approve or write code."
        )
        options = dict(provider_options)
        options['read_result'] = False
        options['allow_resume_send'] = False
        options['identity_recorder'] = locked_provider_identity_recorder(root, role, identity_lock)
        result = run_provider(root, role, f'bootstrap-{role}', str(worktree), prompt, resume=resume, **options)
        return role, provider, worktree, result
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(launch_reviewer, entry) for entry in pending]
        for future in concurrent.futures.as_completed(futures):
            try:
                completed.append(future.result())
            except (BootstrapError, OSError, ValueError) as error:
                failures.append(error)
    state = load_state(root)
    for role, provider, worktree, result in completed:
        try:
            record = link_provider_result(root, result, provider, worktree)
            assign_reviewer(root, review['reviewId'], provider, record['runId'])
            staged = stage_reviewer_artifact(root, review['reviewId'], role)
            record_reviewer(root, review['reviewId'], provider, staged['input'], expected_digest=staged['digest'])
            state['artifacts'][staged['source']] = staged['digest']
            state['sessions'][role] = result['session']
            state['runs'][role] = record['runId']
            write_state(root, state)
            review = load_review(root, review['reviewId'])
        except (BootstrapError, OSError, ValueError) as error:
            failures.append(error)
    if failures:
        raise failures[0]
    return complete_synthesis(
        root, review['reviewId'], runner=runner, terminal_lister=terminal_lister,
        terminal_reader=terminal_reader, result_reader=result_reader,
    )


def workflow_state(root):
    path = safe_path(root, '.ai/council/workflow.json')
    return load_manifest(root) if path.exists() else default_manifest(root)


def save_workflow(root, data):
    errors = validate_manifest(root, data)
    if errors:
        raise BootstrapError('Bootstrap workflow evidence is invalid')
    write_manifest(root, data)


def set_workflow_stage(root, stage_id, status, owner, artifacts=None):
    data = workflow_state(root)
    data['project']['change'] = 'bootstrap-product'
    stage = next(item for item in data['stages'] if item['id'] == stage_id)
    stage.update(status=status, owner=owner)
    if artifacts is not None:
        stage['artifacts'] = artifacts
        if artifacts:
            stage['revision'] = artifact_digest(safe_path(root, artifacts[0]))
    save_workflow(root, data)


def approve_workflow_architecture(root, approver, approve_vision=False):
    data = workflow_state(root)
    data['project']['change'] = 'bootstrap-product'
    existing_vision = next(item for item in data['gates'] if item['id'] == 'G1')
    if existing_vision['status'] != 'approved' and not approve_vision:
        raise BootstrapError('Explicit vision approval is required alongside architecture approval')
    for gate_id, artifact in (('G1', 'docs/product/vision.md'), ('G2', 'docs/architecture/blueprint.md')):
        revision = artifact_digest(safe_path(root, artifact))
        gate = next(item for item in data['gates'] if item['id'] == gate_id)
        gate.update(status='approved', artifact=artifact, revision=revision, decision='approved', approver=approver, decidedAt=utc_now())
        source, target = ('D1', 'D2') if gate_id == 'G1' else ('D2', 'D3')
        handoff = next((item for item in data['handoffs'] if item['from'] == source and item['to'] == target), None)
        if handoff is None:
            handoff = {'from': source, 'to': target, 'reason': 'Human-approved bootstrap architecture'}
            data['handoffs'].append(handoff)
        handoff.update(artifact=artifact, revision=revision)
    for stage_id in ('D0', 'D1', 'D2'):
        stage = next(item for item in data['stages'] if item['id'] == stage_id)
        stage['status'] = 'done'
    next(item for item in data['stages'] if item['id'] == 'D3')['status'] = 'ready'
    save_workflow(root, data)


def approve_architecture(root, review_id, approver, rationale, approve_vision=False):
    root = pathlib.Path(root).resolve()
    state = load_state(root)
    if state['reviewId'] != review_id or state['stage'] != 'awaiting-approval':
        raise BootstrapError('Architecture is not awaiting exact human approval')
    review = load_review(root, review_id)
    if review['synthesis']['status'] != 'complete':
        raise BootstrapError('Complete synthesis is required before approval')
    workflow = workflow_state(root)
    vision_gate = next(item for item in workflow['gates'] if item['id'] == 'G1')
    if vision_gate['status'] != 'approved' and not approve_vision:
        raise BootstrapError('Pass --approve-vision to approve both exact vision and architecture')
    if vision_gate['status'] == 'approved' and vision_gate['revision'] != artifact_digest(safe_path(root, 'docs/product/vision.md')):
        raise BootstrapError('Vision changed after G1 approval')
    resolve_review(root, review_id, 'approved', approver, rationale)
    approve_workflow_architecture(root, approver, approve_vision)
    state['stage'] = 'planning'
    state['status'] = 'ready'
    state['error'] = None
    return write_state(root, state)


def write_openspec_artifacts(root, state, payload):
    slug = re.sub(r'[^a-z0-9]+', '-', state['name'].lower()).strip('-') or 'application'
    change = safe_path(root, f'openspec/changes/bootstrap-{slug}')
    files = {
        '.openspec.yaml': f"schema: spec-driven\ncreated: {datetime.datetime.now(datetime.timezone.utc).date().isoformat()}\n",
        'proposal.md': f"# Proposal\n\n## Why\n\n{state['description']}\n\n## What Changes\n\nDeliver the approved walking skeleton through a bounded editable backlog.\n\n## Capabilities\n\n### New Capabilities\n\n- `product-increment`: approved {state['name']} walking-skeleton behavior.\n\n### Modified Capabilities\n\nNone.\n\n## Impact\n\nApplication files and focused tests only; no council infrastructure changes.\n",
        'design.md': f"# Design\n\n## Context\n\nFollow docs/architecture/blueprint.md at the approved review {state['reviewId']}.\n\n## Goals / Non-Goals\n\nDeliver only the approved plan items and tests; exclude all documented non-goals.\n\n## Decisions\n\nUse the approved architecture without automatic plan approval or publication.\n",
        'tasks.md': '# Tasks\n\n## 1. Walking skeleton\n\n' + ''.join(f"- [ ] 1.{index} Implement {item['key']} {item['title']} and verify its focused acceptance tests\n" for index, item in enumerate(payload['items'], 1)),
        'specs/product-increment/spec.md': '# Spec Delta\n\n## Purpose\n\nDefines the approved local walking-skeleton behaviors without expanding scope.\n\n## ADDED Requirements\n\n' + ''.join(f"### Requirement: {item['title']}\n\nThe product SHALL deliver {item['key']} within the approved architecture.\n\n#### Scenario: Accept {item['key']}\n\n- **WHEN** the operator exercises {item['title']}\n- **THEN** {item['description'] or item['title']}\n\n" for item in payload['items']),
    }
    for relative, content in files.items():
        path = safe_path(change, relative)
        encoded = content.encode()
        if path.exists() and (path.is_symlink() or not path.is_file() or path.read_bytes() != encoded):
            raise BootstrapError(f'OpenSpec artifact already differs: bootstrap-{slug}/{relative}')
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            atomic_write(path, encoded)
    return change


def generate_plan(root, runner=None, terminal_lister=None, terminal_reader=None, result_reader=None, openspec_validator=None, working_directory_reader=None):
    root = pathlib.Path(root).resolve()
    state = load_state(root)
    if state['stage'] == 'complete':
        return state
    if state['stage'] != 'planning':
        raise BootstrapError('Exact human architecture approval is required before planning')
    review = load_review(root, state['reviewId'])
    if review['synthesis']['status'] != 'complete' or not review['resolution'] or review['resolution']['decision'] != 'approved':
        raise BootstrapError('Current exact human architecture approval is required')
    if review['artifactHash'] != artifact_digest(safe_path(root, review['artifact'])):
        raise BootstrapError('Architecture changed after human approval')
    with planning_lock(root):
        current = load_plan(root)
        if current['items'] or current['milestones']:
            raise BootstrapError('An existing nonempty plan must be reconciled before bootstrap planning')
    output = safe_path(root, '.ai/council/runtime/bootstrap-plan.json')
    prompt = (
        f"Convert {state['name']}'s approved vision and architecture into a bounded backlog. "
        f"Write JSON only to {output} with milestones and items. Milestones use key,title,description,dueOn,state open. "
        "Items use key,title,description,kind epic/feature/task,priority,parent,dependsOn,milestone. "
        "Use stable keys, one epic, small vertical features/tasks, valid references, no cycles, and no application code."
    )
    existing_session = state['sessions'].get('planning')
    state['sessions']['planning'] = existing_session or 'cao-bootstrap-planning'
    write_state(root, state)
    relative_output = '.ai/council/runtime/bootstrap-plan.json'
    expected_output = state['artifacts'].get(relative_output)
    provider_options = {
        'terminal_lister': terminal_lister, 'terminal_reader': terminal_reader,
        'working_directory_reader': working_directory_reader,
    }
    if expected_output is not None:
        if stable_artifact_digest(root, output) != expected_output:
            raise BootstrapError('Recorded planning output identity does not match current content')
    elif not adopt_late_artifact(
        root, state, 'planning', relative_output, output, provider_options,
        allow_late=bool(existing_session) and state['status'] in ('failed', 'uncertain')
        and (output.is_symlink() or output.exists()),
    ):
        run_provider(
            root, 'planning', 'bootstrap-planning', str(root), prompt, runner=runner,
            terminal_lister=terminal_lister, terminal_reader=terminal_reader,
            result_reader=result_reader, resume=bool(existing_session),
            identity_recorder=provider_identity_recorder(root, state, 'planning'),
        )
        state['artifacts'][relative_output] = stable_artifact_digest(root, output)
        write_state(root, state)
    try:
        with output.open('rb') as source:
            body = source.read(MAX_STATE_BYTES + 1)
        if len(body) > MAX_STATE_BYTES:
            raise BootstrapError('Generated plan exceeds its size bound')
        payload = json.loads(body)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BootstrapError('Generated plan is unavailable or malformed') from error
    if not isinstance(payload, dict) or set(payload) != {'milestones', 'items'}:
        raise BootstrapError('Generated plan fields are invalid')
    observed = utc_now()
    candidate = {
        'schema': 1, 'items': payload['items'], 'milestones': payload['milestones'],
        'revision': items_revision(payload['items'], payload['milestones']),
        'createdAt': observed, 'updatedAt': observed, 'approval': None,
    }
    validate_plan(candidate)
    with planning_lock(root):
        current = load_plan(root)
        if current['items'] or current['milestones']:
            raise BootstrapError('An existing nonempty plan must be reconciled before bootstrap planning')
    change = write_openspec_artifacts(root, state, payload)
    if openspec_validator is None:
        def openspec_validator(path):
            try:
                subprocess.run(['openspec', 'validate', path.name, '--strict'], cwd=root, check=True, capture_output=True, text=True, timeout=60)
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                raise BootstrapError('Generated OpenSpec change failed strict validation') from error
    openspec_validator(change)
    with planning_lock(root):
        current = load_plan(root)
        if current['items'] or current['milestones']:
            raise BootstrapError('Plan changed during bootstrap generation')
        write_plan(root, candidate)
    set_workflow_stage(root, 'D3', 'done', 'kimi', ['docs/architecture/blueprint.md'])
    set_workflow_stage(root, 'D4', 'ready', 'council', [])
    state['stage'] = 'complete'
    state['status'] = 'complete'
    state['error'] = None
    return write_state(root, state)


@contextlib.contextmanager
def bootstrap_lock(root):
    path = bootstrap_path(root).parent / 'bootstrap.lock'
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


def compose_bootstrap(root, internal_root, arguments):
    root = pathlib.Path(root).resolve()
    project = 'aicouncil-' + hashlib.sha256(str(root).encode()).hexdigest()[:12]
    compose = root / 'infra/ai-council/compose.yaml'
    relative = internal_root.relative_to('/workspace').as_posix()
    worktree = '' if relative == '.' else relative
    inner = (
        'export CAO_AUTH_LOCAL_TOKEN="$(< "$HOME/.cao-token")"; '
        'export COUNCIL_BOOTSTRAP_COORDINATION_ROOT=/workspace; '
        f'export COUNCIL_BOOTSTRAP_WORKTREE={shlex.quote(worktree)}; '
        + shlex.join(['python3', 'tools/council_bootstrap.py', '--root', str(internal_root), *arguments])
    )
    command = ['docker', 'compose', '--project-name', project, '--file', str(compose), 'exec', 'council', 'bash', '-lc', inner]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=3600)
        return json.loads(result.stdout)
    except subprocess.CalledProcessError as error:
        detail = next((line[7:] for line in reversed(error.stderr.splitlines()) if line.startswith('ERROR: ')), 'Bootstrap container execution failed')
        session = next((line[8:] for line in reversed(error.stderr.splitlines()) if line.startswith('SESSION=')), None)
        if session and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}', session):
            raise BootstrapUncertain(detail[:500], session) from error
        raise BootstrapError(detail[:500]) from error
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        raise BootstrapError('Bootstrap container execution failed or returned an invalid result') from error


def host_bootstrap(root, arguments):
    root = pathlib.Path(root).resolve()
    command = arguments[0] if arguments else 'status'
    internal_root = pathlib.PurePosixPath('/workspace')
    if command == 'run':
        slug = re.sub(r'[^a-z0-9]+', '-', arguments[arguments.index('--name') + 1].lower()).strip('-')
        if not slug:
            raise BootstrapError('Application name must contain a letter or digit')
        if git(root, 'branch', '--show-current') == 'main':
            worktree = safe_path(root, f'.cao/worktrees/bootstrap-{slug}')
            if not worktree.exists():
                git(root, 'worktree', 'add', '-b', f'bootstrap/{slug}', str(worktree), 'HEAD')
            elif git(worktree, 'branch', '--show-current') != f'bootstrap/{slug}' or git(worktree, 'status', '--porcelain'):
                raise BootstrapError('Existing bootstrap worktree is not clean and exact')
            internal_root = pathlib.PurePosixPath('/workspace') / worktree.relative_to(root).as_posix()
    elif bootstrap_path(root).exists():
        state = load_state(root)
        if state['worktree']:
            internal_root = pathlib.PurePosixPath('/workspace') / state['worktree']
    return compose_bootstrap(root, internal_root, arguments)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    subparsers = parser.add_subparsers(dest='command', required=True)
    host = subparsers.add_parser('host')
    host.add_argument('arguments', nargs=argparse.REMAINDER)
    run = subparsers.add_parser('run')
    run.add_argument('--name', required=True)
    run.add_argument('--description', required=True)
    resume = subparsers.add_parser('resume')
    resume.add_argument('--reconcile', action='store_true')
    approve = subparsers.add_parser('approve')
    approve.add_argument('--review', required=True)
    approve.add_argument('--approver', required=True)
    approve.add_argument('--rationale', required=True)
    approve.add_argument('--approve-vision', action='store_true')
    subparsers.add_parser('status')
    args = parser.parse_args(argv)
    try:
        if args.command == 'host':
            result = host_bootstrap(args.root, args.arguments)
        elif args.command == 'status':
            result = public_state(load_state(args.root))
        else:
            with bootstrap_lock(args.root):
                if args.command == 'run':
                    result = public_state(run_inception(args.root, args.name, args.description))
                elif args.command == 'resume':
                    result = public_state(run_inception(args.root, reconcile=args.reconcile))
                else:
                    approve_architecture(args.root, args.review, args.approver, args.rationale, args.approve_vision)
                    result = public_state(generate_plan(args.root))
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (BootstrapError, OSError, ValueError) as error:
        try:
            state = load_state(args.root)
            state['status'] = 'uncertain' if isinstance(error, BootstrapUncertain) else 'failed'
            state['error'] = str(error)[:500]
            write_state(args.root, state)
        except (BootstrapError, OSError, ValueError):
            pass
        print(f'ERROR: {str(error)[:500]}', file=sys.stderr)
        if isinstance(error, BootstrapUncertain):
            print(f'SESSION={error.session}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
