#!/usr/bin/env python3
"""Derive exact-run health, duration, and observed parallelism statistics."""
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import http.client
import json
import os
import pathlib
import re
import sys
from collections import Counter

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_github import atomic_write
from tools.council_runs import load_records, read_cao_token
from tools.council_workflow import safe_path


MAX_OBSERVATIONS = 500
MAX_RECORD_BYTES = 64 * 1024
MAX_TOTAL_BYTES = 1024 * 1024
MAX_GAP_SECONDS = 300
OBSERVATION_ID = re.compile(r'^[a-f0-9]{64}$')
OBSERVATION_FIELDS = {'schema', 'observationId', 'repository', 'observedAt', 'runs'}
ACTIVE_STATES = {'processing', 'idle', 'waiting_user_answer', 'unknown'}


class StatisticsError(ValueError):
    pass


def parse_time(value):
    if not isinstance(value, str):
        raise StatisticsError('Timestamp must be a string')
    try:
        parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise StatisticsError('Timestamp must be ISO-8601')
    if parsed.tzinfo is None:
        raise StatisticsError('Timestamp must be timezone-aware')
    return parsed.astimezone(datetime.timezone.utc)


def iso(value):
    return value.astimezone(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def current_terminal(run, terminals):
    for terminal in terminals:
        if (
            terminal.get('id') == run['terminalId']
            and (terminal.get('sessionName') or terminal.get('session_name')) == run['sessionName']
            and terminal.get('session_incarnation_id') == run['incarnation']
        ):
            return terminal
    return None


def derive_statistics(root, terminals, now):
    model = load_records(root)
    runs = model['runs']
    errors = list(model['errors'])
    cutoff = iso(parse_time(now))
    if terminals is None:
        current = None
        health = None
        providers = None
        roles = None
        errors.append('CAO current state is unavailable')
    else:
        current = 0
        health = Counter()
        providers = Counter()
        roles = Counter()
    durations = []
    censored = 0
    completed = []
    for run in runs:
        terminal = current_terminal(run, terminals) if terminals is not None else None
        if terminals is not None and terminal is not None:
            current += 1
            status = terminal.get('status') if isinstance(terminal.get('status'), str) else 'unknown'
            health[status or 'unknown'] += 1
            providers[run['provider'] or 'Unknown'] += 1
            roles[run['role'] or 'Unknown'] += 1
        try:
            first = parse_time(run['firstSeenAt'])
            last = parse_time(run['lastSeenAt'])
        except StatisticsError:
            errors.append(f"{run['runId']}: invalid duration coverage")
            continue
        active = terminal is not None and terminal.get('status') in ACTIVE_STATES
        end = parse_time(cutoff) if active else last
        seconds = (end - first).total_seconds()
        if seconds < 0:
            errors.append(f"{run['runId']}: negative duration coverage")
            continue
        durations.append(seconds)
        if active:
            censored += 1
        elif terminal is not None and terminal.get('status') == 'completed':
            completed.append(seconds)
    return {
        'schema': 1,
        'current': current,
        'past': len(runs) if current is None else len(runs) - current,
        'providers': dict(sorted(providers.items())) if providers is not None else None,
        'roles': dict(sorted(roles.items())) if roles is not None else None,
        'health': dict(sorted(health.items())) if health is not None else None,
        'durations': {
            'averageObservedSeconds': round(sum(durations) / len(durations), 3) if durations else None,
            'averageCompletedSeconds': round(sum(completed) / len(completed), 3) if completed else None,
            'covered': len(durations), 'censored': censored,
            'cutoff': cutoff, 'provisional': True,
        },
        'errors': errors[:8],
    }


def observation_path(root, observation_id):
    if not OBSERVATION_ID.fullmatch(observation_id):
        raise StatisticsError('Invalid run observation ID')
    return safe_path(root, f'.ai/council/runtime/run-observations/{observation_id}.json')


@contextlib.contextmanager
def observation_lock(root):
    path = safe_path(root, '.ai/council/runtime/run-observations.lock')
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


def observation_from_terminals(root, terminals, now):
    if terminals is None:
        raise StatisticsError('CAO current state is unavailable; no observation was written')
    if not isinstance(terminals, list):
        raise StatisticsError('Current terminals must be a list')
    observed_at = iso(parse_time(now))
    records = load_records(root)['runs']
    current = []
    for run in records:
        terminal = current_terminal(run, terminals)
        if terminal is not None:
            status = terminal.get('status')
            current.append({'runId': run['runId'], 'status': status if isinstance(status, str) and status else 'unknown'})
    current.sort(key=lambda item: item['runId'])
    canonical = json.dumps(current, separators=(',', ':'), sort_keys=True).encode()
    observation_id = hashlib.sha256(json.dumps([str(root), observed_at], separators=(',', ':')).encode() + canonical).hexdigest()
    return {
        'schema': 1, 'observationId': observation_id, 'repository': str(root),
        'observedAt': observed_at, 'runs': current,
    }


def validate_observation(record, root=None):
    if not isinstance(record, dict) or set(record) != OBSERVATION_FIELDS or type(record['schema']) is not int or record['schema'] != 1:
        raise StatisticsError('Run observation schema is invalid')
    if not isinstance(record['repository'], str) or not record['repository']:
        raise StatisticsError('Run observation repository is invalid')
    if not isinstance(record['runs'], list) or len(record['runs']) > 200:
        raise StatisticsError('Run observation exceeds its collection bound')
    run_ids = set()
    for item in record['runs']:
        if not isinstance(item, dict) or set(item) != {'runId', 'status'} or not isinstance(item['runId'], str) or not OBSERVATION_ID.fullmatch(item['runId']) or not isinstance(item['status'], str) or not item['status']:
            raise StatisticsError('Run observation entry is invalid')
        if item['runId'] in run_ids:
            raise StatisticsError('Run observation contains duplicate run IDs')
        run_ids.add(item['runId'])
    observed_at = iso(parse_time(record['observedAt']))
    if observed_at != record['observedAt']:
        raise StatisticsError('Run observation timestamp must be canonical UTC')
    canonical = json.dumps(record['runs'], separators=(',', ':'), sort_keys=True).encode()
    expected = hashlib.sha256(json.dumps([record['repository'], observed_at], separators=(',', ':')).encode() + canonical).hexdigest()
    if record['observationId'] != expected:
        raise StatisticsError('Run observation identity is invalid')
    if root is not None and pathlib.Path(record['repository']).resolve() != root.resolve():
        raise StatisticsError('Run observation belongs to another repository')
    return record


def read_observation(path, root):
    if path.is_symlink() or not path.is_file():
        raise StatisticsError('Run observation must be a regular non-symlink file')
    with path.open('rb') as source:
        body = source.read(MAX_RECORD_BYTES + 1)
    if len(body) > MAX_RECORD_BYTES:
        raise StatisticsError('Run observation exceeds 64 KiB')
    try:
        record = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise StatisticsError('Run observation is malformed JSON')
    return validate_observation(record, root)


def write_observation(root, record):
    body = json.dumps(record, separators=(',', ':'), sort_keys=True).encode() + b'\n'
    if len(body) > MAX_RECORD_BYTES:
        raise StatisticsError('Run observation exceeds 64 KiB')
    with observation_lock(root):
        path = observation_path(root, record['observationId'])
        if path.exists():
            if read_observation(path, root) != record:
                raise StatisticsError('Run observation ID collision')
            return record
        if path.parent.exists() and len(list(path.parent.glob('*.json'))) >= MAX_OBSERVATIONS:
            raise StatisticsError('Run observations reached their 500-record limit')
        ignore = safe_path(root, '.ai/council/runtime/.gitignore')
        atomic_write(ignore, b'*\n')
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        path.parent.chmod(0o700)
        atomic_write(path, body)
        return record


def capture_observation(root, terminals=None, now=None, host='127.0.0.1', port=9889, token=None):
    root = pathlib.Path(root).resolve()
    if terminals is None:
        token = token or read_cao_token()
        terminals = read_current_terminals(host, port, token)
    observed = iso(now) if isinstance(now, datetime.datetime) else now or iso(datetime.datetime.now(datetime.timezone.utc))
    record = observation_from_terminals(root, terminals, observed)
    return write_observation(root, record)


def read_current_terminals(host, port, token):
    if host not in ('127.0.0.1', 'localhost', 'council'):
        raise StatisticsError('CAO reads require loopback or the council service')
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
        if host == 'council':
            headers['Host'] = '127.0.0.1:9889'
        connection.request('GET', '/sessions', headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise StatisticsError('CAO sessions are unavailable')
        content = response.read(MAX_RECORD_BYTES + 1)
        if len(content) > MAX_RECORD_BYTES:
            raise StatisticsError('CAO sessions response is too large')
        sessions = json.loads(content)
        if not isinstance(sessions, list):
            raise StatisticsError('CAO sessions are malformed')
        if len(sessions) > 100:
            raise StatisticsError('CAO session evidence exceeds the 100-session completeness bound')
        terminals = []
        for session in sessions:
            if not isinstance(session, dict) or not isinstance(session.get('name'), str) or not re.fullmatch(r'[A-Za-z0-9_-]+', session['name']):
                raise StatisticsError('CAO session identity is invalid')
            connection.request('GET', f"/sessions/{session['name']}/terminals", headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                raise StatisticsError('CAO terminals are unavailable')
            content = response.read(MAX_TOTAL_BYTES + 1)
            if len(content) > MAX_TOTAL_BYTES:
                raise StatisticsError('CAO terminal response is too large')
            batch = json.loads(content)
            if not isinstance(batch, list):
                raise StatisticsError('CAO terminals are malformed')
            for terminal in batch:
                if not isinstance(terminal, dict) or not isinstance(terminal.get('id'), str) or not re.fullmatch(r'[a-f0-9]{8}', terminal['id']):
                    raise StatisticsError('CAO terminal identity is invalid')
                connection.request('GET', f"/terminals/{terminal['id']}", headers=headers)
                current_response = connection.getresponse()
                if current_response.status != 200:
                    raise StatisticsError('CAO exact terminal state is unavailable')
                current_body = current_response.read(MAX_RECORD_BYTES + 1)
                if len(current_body) > MAX_RECORD_BYTES:
                    raise StatisticsError('CAO exact terminal response is too large')
                current = json.loads(current_body)
                if not isinstance(current, dict) or current.get('id') != terminal['id']:
                    raise StatisticsError('CAO exact terminal identity changed')
                terminals.append({**terminal, **current})
        return terminals
    except (OSError, http.client.HTTPException, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise StatisticsError('CAO current state could not be read') from error
    finally:
        connection.close()


def load_parallelism(root):
    root = pathlib.Path(root).resolve()
    directory = safe_path(root, '.ai/council/runtime/run-observations')
    records = []
    errors = []
    total = 0
    truncated = False
    paths = [path for path in sorted(directory.iterdir()) if path.suffix == '.json'] if directory.exists() else []
    for index, path in enumerate(paths):
        if index >= MAX_OBSERVATIONS:
            errors.append('Run observations exceed the 500-record limit')
            truncated = True
            break
        try:
            if path.is_symlink() or not path.is_file():
                raise StatisticsError('Run observation must be a regular non-symlink file')
            size = path.stat().st_size
            if total + size > MAX_TOTAL_BYTES:
                errors.append('Run observations exceed the 1 MiB aggregate-read limit')
                truncated = True
                break
            total += size
            record = read_observation(path, root)
            if path.name != f"{record['observationId']}.json":
                raise StatisticsError('Run observation filename does not match identity')
            records.append(record)
        except (OSError, ValueError) as error:
            errors.append(f'{path.name}: {error}'[:500])
    records.sort(key=lambda record: (record['observedAt'], record['observationId']))
    series = [{
        'observationId': record['observationId'], 'observedAt': record['observedAt'],
        'processing': sum(item['status'] == 'processing' for item in record['runs']),
    } for record in records]
    gaps = []
    covered = 0
    weighted = 0
    for before, after in zip(series, series[1:]):
        seconds = (parse_time(after['observedAt']) - parse_time(before['observedAt'])).total_seconds()
        if seconds < 0:
            raise StatisticsError('Run observation ordering is invalid')
        if seconds > MAX_GAP_SECONDS:
            gaps.append({'from': before['observedAt'], 'to': after['observedAt']})
        else:
            covered += seconds
            weighted += before['processing'] * seconds
    complete = not errors and not truncated
    average = weighted / covered if complete and covered > 0 else None
    return {
        'schema': 1, 'series': series, 'gaps': gaps,
        'coveredSeconds': covered if records else None,
        'averageProcessing': average,
        'cutoff': records[-1]['observedAt'] if records else None,
        'coverageComplete': complete, 'errors': errors[:8],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    subparsers = parser.add_subparsers(dest='command', required=True)
    subparsers.add_parser('capture')
    args = parser.parse_args()
    try:
        record = capture_observation(pathlib.Path(args.root).resolve())
        print(json.dumps({'observationId': record['observationId'], 'observedAt': record['observedAt'], 'runs': len(record['runs'])}, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(f'ERROR: {str(error)[:500]}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
