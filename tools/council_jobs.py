import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import pathlib
import re
import uuid

from tools.council_github import atomic_write
from tools.council_runs import valid_time
from tools.council_workflow import safe_path


MAX_STORE_BYTES = 1024 * 1024
MAX_JOBS = 100
MAX_EVENTS = 50
ACTIVE_STATUSES = {'accepted', 'running', 'uncertain'}
STATUSES = {'accepted', 'running', 'waiting-approval', 'completed', 'failed', 'uncertain'}
TRANSITIONS = {
    'accepted': {'running', 'failed', 'uncertain'},
    'running': {'waiting-approval', 'completed', 'failed', 'uncertain'},
    'waiting-approval': {'running', 'completed', 'failed', 'uncertain'},
    'uncertain': {'running', 'failed'},
    'failed': {'running'},
    'completed': set(),
}
JOB_FIELDS = {'schema', 'jobId', 'type', 'status', 'stage', 'evidence', 'requestEvidence', 'idempotencyKey', 'error', 'createdAt', 'updatedAt', 'worker', 'leaseHash', 'requestHash', 'events'}
EVENT_FIELDS = {'at', 'status', 'stage', 'kind'}
EVENT_REFERENCE_FIELDS = ('runId', 'reviewId', 'session', 'revision', 'prNumber', 'number', 'headSha', 'head')
WORKERS = {'dashboard', 'host'}
SECRET_FIELDS = {'token', 'secret', 'credential', 'prompt', 'transcript', 'rawOutput', 'tokenPath'}
IDEMPOTENCY = re.compile(r'[A-Za-z0-9._:-]{8,128}')


class JobError(ValueError):
    pass


class JobSubmission(dict):
    def __init__(self, record, worker_lease=None):
        super().__init__(record)
        self.worker_lease = worker_lease


def lease_hash(lease):
    return hashlib.sha256(lease.encode()).hexdigest()


def request_hash(job_type, evidence, worker):
    canonical = json.dumps([job_type, evidence, worker], separators=(',', ':'), sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def jobs_path(root):
    return safe_path(root, '.ai/council/runtime/lifecycle-jobs.json')


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def validate_evidence(value):
    if not isinstance(value, dict) or len(value) > 16 or len(json.dumps(value, separators=(',', ':')).encode()) > 4096:
        raise JobError('Job evidence is invalid or too large')
    for key, item in value.items():
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9]{0,63}', key) or key in SECRET_FIELDS:
            raise JobError('Job evidence contains a forbidden field')
        if not isinstance(item, str) or len(item) > 512:
            raise JobError('Job evidence values must be bounded strings')
    return value


def validate_events(events):
    if not isinstance(events, list) or not 1 <= len(events) <= MAX_EVENTS:
        raise JobError('Job event history is invalid')
    previous = None
    for event in events:
        if not isinstance(event, dict) or set(event) not in (EVENT_FIELDS, EVENT_FIELDS | {'evidenceRef'}):
            raise JobError('Job event schema is invalid')
        if not valid_time(event['at']) or event['status'] not in STATUSES or not re.fullmatch(r'[a-z-]{1,32}', event['kind']):
            raise JobError('Job event identity or timestamp is invalid')
        if not isinstance(event['stage'], str) or not 1 <= len(event['stage']) <= 100:
            raise JobError('Job event stage is invalid')
        if 'evidenceRef' in event:
            reference = event['evidenceRef']
            key, separator, value = reference.partition(':') if isinstance(reference, str) else ('', '', '')
            if (not separator or key not in EVENT_REFERENCE_FIELDS or not 1 <= len(value) <= 512
                    or any(ord(character) < 32 or ord(character) == 127 for character in value)):
                raise JobError('Job event evidence reference is invalid')
        current = datetime.datetime.fromisoformat(event['at'].replace('Z', '+00:00'))
        if previous is not None and current < previous:
            raise JobError('Job events are not chronological')
        previous = current
    return events


def evidence_reference(evidence):
    if not isinstance(evidence, dict):
        return None
    for key in EVENT_REFERENCE_FIELDS:
        if key in evidence and isinstance(evidence[key], str) and evidence[key]:
            return f'{key}:{evidence[key]}'
    return None


def append_event(record, kind, evidence=None):
    observed = utc_now()
    event = {'at': observed, 'status': record['status'], 'stage': record['stage'], 'kind': kind}
    reference = evidence_reference(evidence) or evidence_reference(record.get('evidence'))
    if reference is not None:
        event['evidenceRef'] = reference
    record['events'] = (record['events'] + [event])[-MAX_EVENTS:]
    record['updatedAt'] = observed
    return record


def validate_job(record):
    if not isinstance(record, dict) or set(record) != JOB_FIELDS or record.get('schema') != 1:
        raise JobError('Job record schema is invalid')
    if not isinstance(record['jobId'], str) or not re.fullmatch(r'[a-f0-9]{32}', record['jobId']):
        raise JobError('Job identity is invalid')
    if not isinstance(record['type'], str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,63}', record['type']):
        raise JobError('Job type is invalid')
    if record['status'] not in STATUSES:
        raise JobError('Job status is invalid')
    if record['worker'] not in WORKERS or not re.fullmatch(r'[a-f0-9]{64}', record['leaseHash']):
        raise JobError('Job worker ownership is invalid')
    if not re.fullmatch(r'[a-f0-9]{64}', record['requestHash']):
        raise JobError('Job request identity is invalid')
    if not isinstance(record['stage'], str) or not 1 <= len(record['stage']) <= 100:
        raise JobError('Job stage is invalid')
    if not isinstance(record['idempotencyKey'], str) or not IDEMPOTENCY.fullmatch(record['idempotencyKey']):
        raise JobError('Job idempotency key is invalid')
    if record['error'] is not None and (not isinstance(record['error'], str) or len(record['error']) > 500):
        raise JobError('Job diagnostic is invalid')
    for field in ('createdAt', 'updatedAt'):
        if not isinstance(record[field], str) or not valid_time(record[field]):
            raise JobError('Job timestamp is invalid')
    validate_evidence(record['evidence'])
    validate_evidence(record['requestEvidence'])
    if record['requestHash'] != request_hash(record['type'], record['requestEvidence'], record['worker']):
        raise JobError('Job request evidence does not match its identity')
    validate_events(record['events'])
    return record


@contextlib.contextmanager
def job_lock(root):
    path = safe_path(root, '.ai/council/runtime/lifecycle-jobs.lock')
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


def load_jobs_unlocked(root, errors=None):
    path = jobs_path(root)
    if not path.exists():
        return []
    try:
        if path.is_symlink() or not path.is_file():
            raise JobError('Job store is invalid')
        with path.open('rb') as source:
            body = source.read(MAX_STORE_BYTES + 1)
        if len(body) > MAX_STORE_BYTES:
            raise JobError('Job store exceeds its size bound')
        payload = json.loads(body)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise JobError('Job store is unavailable or malformed') from error
    if not isinstance(payload, list) or len(payload) > MAX_JOBS:
        raise JobError('Job store shape is invalid')
    normalized = []
    for index, record in enumerate(payload):
        try:
            if isinstance(record, dict) and 'worker' not in record and 'leaseHash' not in record:
                record = dict(
                    record,
                    worker='host' if str(record.get('type', '')).startswith('host-') else 'dashboard',
                    leaseHash='0' * 64,
                )
            if isinstance(record, dict) and 'requestEvidence' not in record:
                record = dict(record, requestEvidence=dict(record['evidence']))
            if isinstance(record, dict) and 'requestHash' not in record:
                record = dict(record, requestHash=request_hash(record['type'], record['requestEvidence'], record['worker']))
            if isinstance(record, dict) and 'events' not in record:
                record = dict(record, events=[{
                    'at': record['updatedAt'], 'status': record['status'],
                    'stage': record['stage'], 'kind': 'observed',
                }])
            normalized.append(validate_job(record))
        except (JobError, KeyError, TypeError, ValueError) as error:
            if errors is None:
                if isinstance(error, JobError):
                    raise
                raise JobError('Job record is invalid') from error
            errors.append({'index': index, 'error': 'Invalid lifecycle job record'})
    return normalized


def load_jobs(root):
    root = pathlib.Path(root).resolve()
    with job_lock(root):
        return load_jobs_unlocked(root)


def load_jobs_for_read(root):
    root = pathlib.Path(root).resolve()
    errors = []
    with job_lock(root):
        records = load_jobs_unlocked(root, errors)
    return records, errors


def get_job(root, job_id):
    for record in load_jobs(root):
        if record['jobId'] == job_id:
            return record
    raise JobError('Job not found')


def write_jobs_unlocked(root, records):
    def serialized():
        return json.dumps(records, separators=(',', ':'), ensure_ascii=True).encode() + b'\n'
    body = serialized()
    while len(body) > MAX_STORE_BYTES:
        candidates = sorted(
            (record for record in records if len(record['events']) > 1),
            key=lambda record: record['jobId'],
        )
        if not candidates:
            raise JobError('Job store exceeds its size bound even without event history')
        for record in candidates:
            record['events'] = record['events'][1:]
        body = serialized()
    path = jobs_path(root)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    atomic_write(path, body)


def submit_job(root, job_type, evidence, idempotency_key, worker='dashboard', recover_job_id=None):
    root = pathlib.Path(root).resolve()
    if not isinstance(job_type, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,63}', job_type):
        raise JobError('Job type is invalid')
    if worker not in WORKERS:
        raise JobError('Job worker is invalid')
    if not isinstance(idempotency_key, str) or not IDEMPOTENCY.fullmatch(idempotency_key):
        raise JobError('Job idempotency key is invalid')
    if recover_job_id is not None and (not isinstance(recover_job_id, str) or not re.fullmatch(r'[a-f0-9]{32}', recover_job_id)):
        raise JobError('Recovery job identity is invalid')
    validate_evidence(evidence)
    with job_lock(root):
        records = load_jobs_unlocked(root)
        for record in records:
            if record['idempotencyKey'] != idempotency_key:
                continue
            if record['requestHash'] != request_hash(job_type, evidence, worker):
                raise JobError('Idempotency key already identifies different work')
            if record['status'] == 'uncertain':
                if recover_job_id != record['jobId']:
                    raise JobError('Uncertain recovery requires the exact original job identity')
                return recover_job_unlocked(root, record['jobId'])
            if recover_job_id is not None and recover_job_id != record['jobId']:
                raise JobError('Recovery job identity does not match the idempotency key')
            return JobSubmission(record)
        if recover_job_id is not None:
            raise JobError('Recovery job identity or idempotency key is unknown')
        active = next((record for record in records if record['status'] in ACTIVE_STATUSES), None)
        if active is not None:
            raise JobError('Another lifecycle job requires completion or reconciliation')
        observed = utc_now()
        lease = uuid.uuid4().hex
        record = {
            'schema': 1,
            'jobId': uuid.uuid4().hex,
            'type': job_type,
            'status': 'accepted',
            'stage': 'initiated',
            'evidence': dict(evidence),
            'requestEvidence': dict(evidence),
            'idempotencyKey': idempotency_key,
            'error': None,
            'createdAt': observed,
            'updatedAt': observed,
            'worker': worker,
            'leaseHash': lease_hash(lease),
            'requestHash': request_hash(job_type, evidence, worker),
            'events': [{'at': observed, 'status': 'accepted', 'stage': 'initiated', 'kind': 'submission'}],
        }
        reference = evidence_reference(evidence)
        if reference is not None:
            record['events'][0]['evidenceRef'] = reference
        validate_job(record)
        if len(records) >= MAX_JOBS:
            records.sort(key=lambda item: (item['status'] != 'completed', item['updatedAt']))
            records = records[-(MAX_JOBS - 1):]
        records.append(record)
        write_jobs_unlocked(root, records)
        return JobSubmission(record, lease)


def recover_job_unlocked(root, job_id):
    records = load_jobs_unlocked(root)
    for index, record in enumerate(records):
        if record['jobId'] == job_id:
            if record['status'] != 'uncertain':
                raise JobError('Only an uncertain lifecycle job can be recovered')
            lease = uuid.uuid4().hex
            updated = append_event(dict(record, status='accepted', error=None, leaseHash=lease_hash(lease)), 'recovery')
            validate_job(updated)
            records[index] = updated
            write_jobs_unlocked(root, records)
            return JobSubmission(updated, lease)
    raise JobError('Job not found')


def recover_job(root, job_id):
    root = pathlib.Path(root).resolve()
    with job_lock(root):
        return recover_job_unlocked(root, job_id)


def transition_job(root, job_id, status, stage=None, evidence_patch=None, error=None, worker='dashboard', lease=None):
    root = pathlib.Path(root).resolve()
    if status not in STATUSES:
        raise JobError('Job status is invalid')
    if stage is not None and (not isinstance(stage, str) or not 1 <= len(stage) <= 100):
        raise JobError('Job stage is invalid')
    if status in ('failed', 'uncertain') and (not isinstance(error, str) or not error.strip()):
        raise JobError('Failed or uncertain jobs require a bounded diagnostic')
    if error is not None and (not isinstance(error, str) or len(error) > 500):
        raise JobError('Job diagnostic is invalid')
    if evidence_patch is not None:
        validate_evidence(evidence_patch)
    with job_lock(root):
        records = load_jobs_unlocked(root)
        for index, record in enumerate(records):
            if record['jobId'] != job_id:
                continue
            if record['worker'] != worker or not isinstance(lease, str) or lease_hash(lease) != record['leaseHash']:
                raise JobError('Job worker lease is invalid')
            if status not in TRANSITIONS[record['status']]:
                raise JobError('Job transition is invalid')
            updated = dict(record)
            updated['status'] = status
            if stage is not None:
                updated['stage'] = stage
            if evidence_patch is not None:
                updated['evidence'] = dict(record['evidence'], **evidence_patch)
            updated['error'] = error
            updated = append_event(updated, 'transition', evidence_patch)
            validate_job(updated)
            records[index] = updated
            write_jobs_unlocked(root, records)
            return updated
    raise JobError('Job not found')


def recover_jobs(root, worker='dashboard'):
    root = pathlib.Path(root).resolve()
    if worker not in WORKERS:
        raise JobError('Recovery worker is invalid')
    with job_lock(root):
        records = load_jobs_unlocked(root)
        changed = False
        for index, record in enumerate(records):
            if record['worker'] == worker and record['status'] in ('accepted', 'running'):
                updated = append_event(dict(record, status='uncertain', error='Worker restarted before job completion'), 'restart')
                validate_job(updated)
                records[index] = updated
                changed = True
        if changed:
            write_jobs_unlocked(root, records)
        return records
