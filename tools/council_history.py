#!/usr/bin/env python3
"""Capture and derive bounded, privacy-preserving delivery history."""
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import math
import os
import pathlib
import re
import sys
from collections import Counter

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_github import atomic_write, read_runtime_json
from tools.council_delivery import load_delivery_config
from tools.council_workflow import safe_path


MAX_RECORD_BYTES = 64 * 1024
MAX_TOTAL_BYTES = 1024 * 1024
MAX_OBSERVATIONS = 500
MAX_ITEMS = 2000
RETENTION_DAYS = 90
OBSERVATION_ID = re.compile(r'^[a-f0-9]{64}$')
RECORD_FIELDS = {'schema', 'observationId', 'repository', 'projectId', 'observedAt', 'contentHash', 'counts', 'iterations', 'items'}
ITEM_FIELDS = {'itemId', 'status', 'iterationId', 'estimate'}


class HistoryError(ValueError):
    pass


def parse_time(value):
    if not isinstance(value, str):
        raise HistoryError('Timestamp must be a string')
    try:
        parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise HistoryError('Timestamp must be ISO-8601')
    if parsed.tzinfo is None:
        raise HistoryError('Timestamp must be timezone-aware')
    return parsed.astimezone(datetime.timezone.utc)


def iso(value):
    return value.astimezone(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def history_path(root, observation_id):
    if not OBSERVATION_ID.fullmatch(observation_id):
        raise HistoryError('Invalid observation ID')
    return safe_path(root, f'.ai/council/runtime/history/{observation_id}.json')


@contextlib.contextmanager
def history_lock(root):
    path = safe_path(root, '.ai/council/runtime/history.lock')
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


def normalize_item(item):
    if not isinstance(item, dict):
        raise HistoryError('Snapshot item must be an object')
    for field in ('itemId', 'status', 'iterationId', 'estimate'):
        if field not in item:
            raise HistoryError(f'Snapshot item is missing {field}')
    if not isinstance(item['itemId'], str) or not item['itemId'] or len(item['itemId']) > 256:
        raise HistoryError('Snapshot itemId is invalid')
    status = item['status'] if item['status'] is not None else 'unmapped'
    if not isinstance(status, str) or len(status) > 100:
        raise HistoryError('Snapshot status is invalid')
    if item['iterationId'] is not None and (not isinstance(item['iterationId'], str) or len(item['iterationId']) > 256):
        raise HistoryError('Snapshot iterationId is invalid')
    estimate = item['estimate']
    if estimate is not None and (isinstance(estimate, bool) or not isinstance(estimate, (int, float)) or not math.isfinite(estimate) or estimate < 0):
        raise HistoryError('Snapshot estimate must be a nonnegative finite number or null')
    return {'itemId': item['itemId'], 'status': status, 'iterationId': item['iterationId'], 'estimate': estimate}


def observation_identity(repository, project_id, observed_at, content_hash):
    canonical = json.dumps([repository, project_id, observed_at, content_hash], separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def normalize_iterations(iterations):
    if not isinstance(iterations, list) or len(iterations) > 100:
        raise HistoryError('Snapshot iterations exceed their bound')
    normalized = []
    for iteration in iterations:
        if not isinstance(iteration, dict) or not isinstance(iteration.get('id'), str) or not isinstance(iteration.get('title'), str):
            raise HistoryError('Snapshot iteration metadata is invalid')
        start = iteration.get('startDate')
        if start is not None:
            if not isinstance(start, str):
                raise HistoryError('Iteration startDate is invalid')
            try:
                datetime.date.fromisoformat(start)
            except ValueError:
                raise HistoryError('Iteration startDate is invalid')
        duration = iteration.get('duration')
        normalized.append({'id': iteration['id'], 'title': iteration['title'], 'startDate': start, 'duration': duration if type(duration) is int and duration > 0 else None})
    return normalized


def observation_from_snapshot(snapshot):
    if not isinstance(snapshot, dict) or type(snapshot.get('schema')) is not int or snapshot.get('schema') != 1 or snapshot.get('complete') is not True or snapshot.get('errors') != []:
        raise HistoryError('History requires a complete error-free schema-1 snapshot')
    repository = snapshot.get('repository')
    project = snapshot.get('project')
    if not isinstance(project, dict):
        raise HistoryError('Snapshot project is invalid')
    project_id = project.get('id')
    if not isinstance(repository, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise HistoryError('Snapshot repository is invalid')
    if not isinstance(project_id, str) or not project_id:
        raise HistoryError('Snapshot project ID is invalid')
    observed_at = iso(parse_time(snapshot.get('observedAt')))
    items = snapshot.get('items')
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise HistoryError('Snapshot items exceed their bound')
    normalized = [normalize_item(item) for item in items]
    ids = [item['itemId'] for item in normalized]
    if len(ids) != len(set(ids)):
        raise HistoryError('Snapshot item IDs must be unique')
    counts = dict(sorted(Counter(item['status'] for item in normalized).items()))
    normalized_iterations = normalize_iterations(snapshot.get('iterations', []))
    content_hash = hashlib.sha256(json.dumps({
        'items': normalized, 'iterations': normalized_iterations, 'counts': counts,
    }, separators=(',', ':'), sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    return {
        'schema': 1,
        'observationId': observation_identity(repository, project_id, observed_at, content_hash),
        'repository': repository, 'projectId': project_id, 'observedAt': observed_at,
        'contentHash': content_hash, 'counts': counts,
        'iterations': normalized_iterations, 'items': normalized,
    }


def validate_observation(record, root=None):
    if not isinstance(record, dict) or set(record) != RECORD_FIELDS:
        raise HistoryError('Observation schema is invalid')
    if type(record['schema']) is not int or record['schema'] != 1 or not isinstance(record['repository'], str) or not isinstance(record['projectId'], str):
        raise HistoryError('Observation schema version or identity is invalid')
    observed_at = iso(parse_time(record['observedAt']))
    if observed_at != record['observedAt']:
        raise HistoryError('Observation timestamp must be canonical UTC')
    if not isinstance(record['items'], list) or len(record['items']) > MAX_ITEMS:
        raise HistoryError('Observation items exceed their bound')
    if any(not isinstance(item, dict) or set(item) != ITEM_FIELDS for item in record['items']):
        raise HistoryError('Observation item schema or privacy boundary is invalid')
    items = [normalize_item(item) for item in record['items']]
    counts = dict(sorted(Counter(item['status'] for item in items).items()))
    if record['counts'] != counts:
        raise HistoryError('Observation counts do not match items')
    facts = {'items': items, 'iterations': normalize_iterations(record['iterations']), 'counts': counts}
    content_hash = hashlib.sha256(json.dumps(facts, separators=(',', ':'), sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    if record['contentHash'] != content_hash:
        raise HistoryError('Observation content hash is invalid')
    if record['observationId'] != observation_identity(record['repository'], record['projectId'], observed_at, content_hash):
        raise HistoryError('Observation identity is invalid')
    if root is not None:
        history_path(root, record['observationId'])
    return record


def read_observation(path):
    if path.is_symlink() or not path.is_file():
        raise HistoryError('Observation must be a regular non-symlink file')
    with path.open('rb') as source:
        body = source.read(MAX_RECORD_BYTES + 1)
    if len(body) > MAX_RECORD_BYTES:
        raise HistoryError('Observation exceeds 64 KiB')
    try:
        record = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HistoryError('Observation is malformed JSON')
    return validate_observation(record)


def capture_snapshot(root, snapshot):
    root = pathlib.Path(root).resolve()
    record = observation_from_snapshot(snapshot)
    body = json.dumps(record, separators=(',', ':'), sort_keys=True, ensure_ascii=True).encode() + b'\n'
    if len(body) > MAX_RECORD_BYTES:
        raise HistoryError('Observation exceeds 64 KiB')
    with history_lock(root):
        path = history_path(root, record['observationId'])
        if path.exists():
            existing = read_observation(path)
            if existing != record:
                raise HistoryError('Observation ID collision')
            return existing
        paths = [path for path in path.parent.iterdir() if path.suffix == '.json'] if path.parent.exists() else []
        if len(paths) >= MAX_OBSERVATIONS:
            raise HistoryError('History reached its 500-observation limit; purge explicitly before capture')
        ignore = safe_path(root, '.ai/council/runtime/.gitignore')
        atomic_write(ignore, b'*\n')
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        path.parent.chmod(0o700)
        atomic_write(path, body)
        return record


def read_records(root, now=None):
    directory = safe_path(root, '.ai/council/runtime/history')
    records = []
    errors = []
    total = 0
    truncated = False
    paths = [path for path in sorted(directory.iterdir()) if path.suffix == '.json'] if directory.exists() else []
    for index, path in enumerate(paths):
        if index >= MAX_OBSERVATIONS:
            errors.append(f'History exceeds the {MAX_OBSERVATIONS}-observation limit')
            truncated = True
            break
        try:
            if path.is_symlink() or not path.is_file():
                raise HistoryError('Observation must be a regular non-symlink file')
            size = path.stat().st_size
            if total + size > MAX_TOTAL_BYTES:
                errors.append('History exceeds the 1 MiB aggregate-read limit')
                truncated = True
                break
            total += size
            record = read_observation(path)
            if path.name != f"{record['observationId']}.json":
                raise HistoryError('Observation filename does not match its identity')
            records.append(record)
        except (OSError, ValueError) as error:
            errors.append(f'{path.name}: {error}'[:500])
    current = parse_time(now) if now else datetime.datetime.now(datetime.timezone.utc)
    expired = [record['observationId'] for record in records if current - parse_time(record['observedAt']) > datetime.timedelta(days=RETENTION_DAYS)]
    return records, errors[:8], {'retentionDays': RETENTION_DAYS, 'expired': len(expired), 'expiredIds': expired, 'truncated': truncated}


def selected_items(record, iteration):
    if iteration == 'all':
        return record['items']
    if iteration == 'unscheduled':
        return [item for item in record['items'] if item['iterationId'] is None]
    return [item for item in record['items'] if item['iterationId'] == iteration]


def event(kind, item_id, observed_at, summary):
    return {'type': kind, 'itemId': item_id, 'observedAt': observed_at, 'summary': summary}


def derive_series(records, iteration, since=None):
    series = []
    events = []
    completed_ids = set()
    seen_done = set()
    previous = None
    for record in records:
        items = selected_items(record, iteration)
        done = sum(item['status'] == 'done' for item in items)
        total = len(items)
        series.append({
            'observationId': record['observationId'], 'observedAt': record['observedAt'],
            'total': total, 'done': done, 'remaining': total - done,
        })
        current = {item['itemId']: item for item in items}
        if previous is None:
            seen_done.update(item_id for item_id, item in current.items() if item['status'] == 'done')
        if previous is not None:
            previous_time = parse_time(previous['observedAt'])
            previous_ids = set(previous['items'])
            for item_id in sorted(set(current) - previous_ids):
                events.append(event('added', item_id, record['observedAt'], f'added {item_id}'))
            for item_id in sorted(previous_ids - set(current)):
                events.append(event('removed', item_id, record['observedAt'], f'removed {item_id}'))
            for item_id in sorted(set(current) & previous_ids):
                before = previous['items'][item_id]
                after = current[item_id]
                if before['status'] != 'done' and after['status'] == 'done' and item_id not in seen_done:
                    if since is None or parse_time(record['observedAt']) >= parse_time(since):
                        completed_ids.add(item_id)
                    seen_done.add(item_id)
                    events.append(event('completed', item_id, record['observedAt'], f'completed {item_id}'))
                if before['status'] == 'done' and after['status'] != 'done':
                    events.append(event('reopened', item_id, record['observedAt'], f'reopened {item_id}'))
                if before['estimate'] != after['estimate']:
                    events.append(event('estimate-changed', item_id, record['observedAt'], f'estimate changed for {item_id}'))
                if before['iterationId'] != after['iterationId']:
                    events.append(event('iteration-changed', item_id, record['observedAt'], f'iteration changed for {item_id}'))
        previous = {'observedAt': record['observedAt'], 'items': current}
    return series, events, completed_ids


def estimate_points(root, records, iteration):
    series = []
    numeric = all(item['estimate'] is not None for record in records for item in selected_items(record, iteration))
    if not numeric:
        return {'available': False, 'reason': 'numeric estimate coverage is incomplete', 'series': None}
    try:
        config = load_delivery_config(root)
        fields = config.get('fields') if config else None
        configured = bool(config and isinstance(fields, dict) and fields.get('estimate'))
    except (OSError, ValueError):
        configured = False
    if not configured:
        return {'available': False, 'reason': 'Estimate mapping is not configured', 'series': None}
    for record in records:
        items = selected_items(record, iteration)
        series.append({
            'observationId': record['observationId'], 'observedAt': record['observedAt'],
            'total': sum(item['estimate'] for item in items),
            'done': sum(item['estimate'] for item in items if item['status'] == 'done'),
        })
    return {'available': True, 'reason': None, 'series': series}


def baseline_for(records, iteration, iterations):
    if not records:
        return {'status': 'empty', 'missing': True, 'observedAt': None, 'effectiveAt': None}
    metadata = next((item for item in iterations if item['id'] == iteration), None)
    if not metadata or not metadata.get('startDate'):
        return {'status': 'available', 'missing': False, 'observedAt': records[0]['observedAt'], 'effectiveAt': records[0]['observedAt']}
    try:
        start = parse_time(metadata['startDate'] + 'T00:00:00Z')
    except HistoryError:
        return {'status': 'missing', 'missing': True, 'observedAt': None, 'effectiveAt': None}
    candidates = [record for record in records if parse_time(record['observedAt']) <= start]
    if not candidates:
        return {'status': 'missing', 'missing': True, 'observedAt': None, 'effectiveAt': None}
    return {'status': 'available', 'missing': False, 'observedAt': candidates[-1]['observedAt'], 'effectiveAt': iso(start)}


def load_history(root, iteration='all', now=None):
    root = pathlib.Path(root).resolve()
    if iteration is not None and (not isinstance(iteration, str) or not iteration or len(iteration) > 256):
        raise HistoryError('Iteration selection is invalid')
    iteration = iteration or 'all'
    records, errors, retention = read_records(root, now)
    records.sort(key=lambda record: (record['observedAt'], record['observationId']))
    repository = None
    project_id = None
    config_path = safe_path(root, '.ai/council/project.json')
    try:
        config = load_delivery_config(root)
    except (OSError, ValueError):
        config = None
        if config_path.exists():
            errors.append('Delivery identity configuration is invalid')
    if config:
        repository = config.get('repository')
        project = config.get('project') or {}
        if not isinstance(project, dict):
            raise HistoryError('Configured project identity is invalid')
        project_id = project.get('id')
        records = [record for record in records if record['repository'] == repository and (project_id is None or record['projectId'] == project_id)]
    identities = {(record['repository'], record['projectId']) for record in records}
    if len(identities) > 1:
        errors.append('History identity is ambiguous; configure the exact repository and project')
        records = []
        identities = set()
    if len(identities) == 1:
        repository, project_id = next(iter(identities))
    iterations = {}
    for record in records:
        for item in record['iterations']:
            iterations[item['id']] = item
    baseline = baseline_for(records, iteration, list(iterations.values()))
    series, events, completed_ids = derive_series(records, iteration, baseline['effectiveAt'])
    gaps = []
    for before, after in zip(records, records[1:]):
        start = parse_time(before['observedAt'])
        end = parse_time(after['observedAt'])
        if end - start > datetime.timedelta(hours=24):
            gaps.append({'from': iso(start), 'to': iso(end)})
    complete = bool(records) and not errors and not retention['truncated']
    denominator = None
    velocity = None
    if complete and not baseline['missing'] and series:
        denominator = (parse_time(series[-1]['observedAt']) - parse_time(baseline['effectiveAt'])).total_seconds() / 86400
        if denominator > 0:
            velocity = round(len(completed_ids) / denominator, 4)
    points = estimate_points(root, records, iteration)
    if not complete:
        points = {'available': False, 'reason': 'History coverage is incomplete', 'series': None}
    return {
        'schema': 1, 'iteration': iteration, 'repository': repository, 'projectId': project_id,
        'iterations': sorted(iterations.values(), key=lambda item: item['id']),
        'observations': [{'observationId': record['observationId'], 'observedAt': record['observedAt']} for record in records],
        'series': series, 'events': events, 'baseline': baseline,
        'coverage': {
            'complete': complete, 'cutoff': records[-1]['observedAt'] if records else None,
            'gaps': gaps, 'recordCount': len(records),
        },
        'metrics': {
            'throughput': len(completed_ids) if complete and not baseline['missing'] else None,
            'velocity': velocity, 'velocityDenominatorDays': denominator, 'provisional': True,
        },
        'points': points, 'retention': retention, 'errors': errors[:8],
    }


def purge_history(root, before):
    root = pathlib.Path(root).resolve()
    cutoff = parse_time(before)
    directory = safe_path(root, '.ai/council/runtime/history')
    paths = [path for path in sorted(directory.iterdir()) if path.suffix == '.json'] if directory.exists() else []
    if len(paths) > MAX_OBSERVATIONS:
        raise HistoryError('Purge requires a bounded observation count')
    with history_lock(root):
        records = []
        for path in paths:
            if path.is_symlink():
                continue
            if not path.is_file():
                raise HistoryError('Purge requires regular observation files')
            record = read_observation(path)
            if path.name != f"{record['observationId']}.json":
                raise HistoryError('Observation filename does not match its identity')
            records.append(record)
        expired = [record for record in records if parse_time(record['observedAt']) < cutoff]
        for record in expired:
            history_path(root, record['observationId']).unlink()
    return len(expired)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('capture')
    purge = commands.add_parser('purge')
    purge.add_argument('--before', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'capture':
            record = capture_snapshot(pathlib.Path(args.root).resolve(), read_runtime_json(pathlib.Path(args.root).resolve(), 'snapshot.json'))
            result = {'observationId': record['observationId'], 'observedAt': record['observedAt'], 'items': len(record['items'])}
        else:
            result = {'removed': purge_history(pathlib.Path(args.root).resolve(), args.before)}
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(f'ERROR: {str(error)[:500]}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
