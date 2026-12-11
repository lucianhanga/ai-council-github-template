#!/usr/bin/env python3
"""Record exact-revision independent architecture reviews without launching agents."""
import argparse
import contextlib
import copy
import datetime
import fcntl
import functools
import hashlib
import json
import os
import pathlib
import re
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools.council_github import atomic_write
from tools.council_runs import read_record, record_path, timestamp, valid_time, validate_record
from tools.council_workflow import artifact_digest, safe_path


MAX_RECORD_BYTES = 256 * 1024
MAX_INPUT_BYTES = 64 * 1024
MAX_RECORDS = 100
MAX_TOTAL_RECORD_BYTES = 1024 * 1024
MAX_FINDINGS = 100
REVIEW_ID = re.compile(r'^[a-f0-9]{64}$')
FINDING_ID = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
PROVIDERS = ('claude_code', 'codex')
REVIEWER_STATUSES = {'pending', 'running', 'complete', 'failed', 'unavailable', 'stale'}
SEVERITIES = {'critical', 'high', 'medium', 'low', 'info'}
RECORD_FIELDS = {
    'schema', 'reviewId', 'artifact', 'artifactHash', 'round', 'createdAt', 'updatedAt',
    'reviewers', 'synthesis', 'escalation', 'resolution',
}
REVIEWER_FIELDS = {'provider', 'runId', 'status', 'findings'}
FINDING_FIELDS = {'id', 'severity', 'evidence', 'location'}
SYNTHESIS_FIELDS = {'provider', 'runId', 'status', 'agreement', 'disagreement', 'unresolved'}


class ReviewError(ValueError):
    pass


def utc_now():
    return timestamp(datetime.datetime.now(datetime.timezone.utc))


def review_id(artifact, artifact_hash, round_number):
    canonical = json.dumps([artifact, artifact_hash, round_number], separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def review_path(root, value):
    if not isinstance(value, str) or not REVIEW_ID.fullmatch(value):
        raise ReviewError('Invalid review ID')
    return safe_path(root, f'.ai/council/runtime/reviews/{value}.json')


def require_fields(value, fields, label):
    if not isinstance(value, dict):
        raise ReviewError(f'{label} must be an object')
    unknown = set(value) - fields
    missing = fields - set(value)
    if unknown:
        raise ReviewError(f'{label} contains unknown fields: {", ".join(sorted(unknown))}')
    if missing:
        raise ReviewError(f'{label} is missing fields: {", ".join(sorted(missing))}')


def bounded_string(value, label, maximum, empty=False):
    if not isinstance(value, str) or (not empty and not value.strip()) or len(value) > maximum:
        raise ReviewError(f'{label} must be a {"possibly empty " if empty else "nonempty "}string of at most {maximum} characters')
    return value


def validate_finding(value, artifact):
    require_fields(value, FINDING_FIELDS, 'Finding')
    if not FINDING_ID.fullmatch(value['id']):
        raise ReviewError('Finding id must be a short kebab-case identifier')
    if value['severity'] not in SEVERITIES:
        raise ReviewError('Finding severity is invalid')
    bounded_string(value['evidence'], 'Finding evidence', 4000)
    location = bounded_string(value['location'], 'Finding location', 512)
    if location != artifact and not re.fullmatch(re.escape(artifact) + r':[1-9][0-9]*', location):
        raise ReviewError('Finding location must refer to the reviewed artifact')
    return value


def validate_review(record, root=None):
    require_fields(record, RECORD_FIELDS, 'Review record')
    if type(record['schema']) is not int or record['schema'] != 1:
        raise ReviewError('Review schema must be 1')
    bounded_string(record['reviewId'], 'reviewId', 64)
    if not REVIEW_ID.fullmatch(record['reviewId']):
        raise ReviewError('Invalid review ID')
    artifact = bounded_string(record['artifact'], 'artifact', 512)
    if pathlib.Path(artifact).is_absolute() or '..' in pathlib.Path(artifact).parts:
        raise ReviewError('Review artifact must stay inside the project')
    if root is not None:
        safe_path(root, artifact)
    if not re.fullmatch(r'[a-f0-9]{64}', record['artifactHash']):
        raise ReviewError('Invalid artifact hash')
    if type(record['round']) is not int or record['round'] not in (1, 2):
        raise ReviewError('Review round must be 1 or 2')
    if record['reviewId'] != review_id(artifact, record['artifactHash'], record['round']):
        raise ReviewError('reviewId does not match artifact, hash, and round')
    for field in ('createdAt', 'updatedAt'):
        if not valid_time(record[field]):
            raise ReviewError(f'{field} must be a timezone-aware ISO-8601 timestamp')
    if not isinstance(record['reviewers'], list) or len(record['reviewers']) != 2:
        raise ReviewError('Review must contain exactly two reviewers')
    if [item.get('provider') for item in record['reviewers'] if isinstance(item, dict)] != list(PROVIDERS):
        raise ReviewError('Reviewers must be Claude Code followed by Codex')
    for reviewer in record['reviewers']:
        require_fields(reviewer, REVIEWER_FIELDS, 'Reviewer')
        if reviewer['status'] not in REVIEWER_STATUSES:
            raise ReviewError('Reviewer status is invalid')
        if not isinstance(reviewer['runId'], str) or len(reviewer['runId']) > 64 or (reviewer['runId'] and not REVIEW_ID.fullmatch(reviewer['runId'])):
            raise ReviewError('Reviewer runId is invalid')
        if reviewer['status'] in ('pending', 'stale') and reviewer['runId']:
            raise ReviewError('Pending or stale reviewer cannot retain an active run link')
        if reviewer['status'] in ('running', 'complete', 'failed', 'unavailable') and not reviewer['runId']:
            raise ReviewError('Assigned reviewer requires an exact run link')
        if not isinstance(reviewer['findings'], list) or len(reviewer['findings']) > MAX_FINDINGS:
            raise ReviewError('Reviewer findings exceed their collection limit')
        if reviewer['status'] != 'complete' and reviewer['findings']:
            raise ReviewError('Only a complete reviewer can contain findings')
        ids = set()
        for finding in reviewer['findings']:
            validate_finding(finding, artifact)
            if finding['id'] in ids:
                raise ReviewError('Finding IDs must be unique per reviewer')
            ids.add(finding['id'])
    synthesis = record['synthesis']
    require_fields(synthesis, SYNTHESIS_FIELDS, 'Synthesis')
    if synthesis['provider'] != 'kimi_cli':
        raise ReviewError('Synthesis provider must be kimi_cli')
    if synthesis['status'] not in ('pending', 'incomplete', 'complete', 'failed', 'unavailable'):
        raise ReviewError('Synthesis status is invalid')
    if not isinstance(synthesis['runId'], str) or (synthesis['runId'] and not REVIEW_ID.fullmatch(synthesis['runId'])):
        raise ReviewError('Synthesis runId is invalid')
    if synthesis['status'] in ('pending', 'incomplete') and synthesis['runId']:
        raise ReviewError('Pending or incomplete synthesis cannot retain a run link')
    if synthesis['status'] in ('complete', 'failed', 'unavailable') and not synthesis['runId']:
        raise ReviewError('Recorded synthesis requires an exact Kimi run link')
    if synthesis['status'] != 'complete' and any(synthesis[field] for field in ('agreement', 'disagreement', 'unresolved')):
        raise ReviewError('Incomplete or failed synthesis cannot contain results')
    available = {
        (reviewer['provider'], finding['id'])
        for reviewer in record['reviewers'] for finding in reviewer['findings']
    }
    referenced = []
    for group in ('agreement', 'disagreement', 'unresolved'):
        entries = synthesis[group]
        if not isinstance(entries, list) or len(entries) > MAX_FINDINGS:
            raise ReviewError('Synthesis groups must be bounded lists')
        for entry in entries:
            require_fields(entry, {'summary', 'references'}, 'Synthesis entry')
            bounded_string(entry['summary'], 'Synthesis summary', 4000)
            references = entry['references']
            if not isinstance(references, list) or not 1 <= len(references) <= 2:
                raise ReviewError('Synthesis entries require one or two finding references')
            for reference in references:
                require_fields(reference, {'provider', 'findingId'}, 'Synthesis reference')
                key = (reference['provider'], reference['findingId'])
                if key not in available:
                    raise ReviewError('Synthesis references an unknown reviewer finding')
                referenced.append(key)
            if group == 'disagreement' and {item['provider'] for item in references} != set(PROVIDERS):
                raise ReviewError('Material disagreement must preserve both reviewer positions')
    if synthesis['status'] == 'complete' and (len(referenced) != len(available) or set(referenced) != available):
        raise ReviewError('Synthesis must reference every reviewer finding exactly once')
    escalation = record['escalation']
    require_fields(escalation, {'required', 'reason', 'status'}, 'Escalation')
    if type(escalation['required']) is not bool or escalation['status'] not in ('none', 'pending', 'resolved'):
        raise ReviewError('Escalation state is invalid')
    bounded_string(escalation['reason'], 'Escalation reason', 2000, empty=True)
    if escalation['required'] != (escalation['status'] != 'none'):
        raise ReviewError('Escalation required flag and status disagree')
    resolution = record['resolution']
    if resolution is not None:
        require_fields(resolution, {'approver', 'decision', 'rationale', 'resolvedAt'}, 'Resolution')
        bounded_string(resolution['approver'], 'Approver', 200)
        if resolution['decision'] not in ('approved', 'changes-required', 'rejected'):
            raise ReviewError('Human resolution decision is invalid')
        bounded_string(resolution['rationale'], 'Resolution rationale', 4000)
        if not valid_time(resolution['resolvedAt']):
            raise ReviewError('Resolution timestamp is invalid')
    return record


def read_json(path, maximum, label, expected_digest=None):
    if expected_digest is not None and (not isinstance(expected_digest, str) or not re.fullmatch(r'[a-f0-9]{64}', expected_digest)):
        raise ReviewError(f'{label} expected digest is invalid')
    if path.is_symlink() or not path.is_file():
        raise ReviewError(f'{label} must be a regular non-symlink file')
    with path.open('rb') as source:
        body = source.read(maximum + 1)
    if len(body) > maximum:
        raise ReviewError(f'{label} exceeds its size limit')
    if expected_digest is not None and hashlib.sha256(body).hexdigest() != expected_digest:
        raise ReviewError(f'{label} content does not match staged evidence')
    try:
        return json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ReviewError(f'{label} is malformed JSON')


def load_review(root, value):
    path = review_path(root, value)
    record = read_json(path, MAX_RECORD_BYTES, 'Review record')
    validate_review(record, root)
    if path.name != f"{record['reviewId']}.json":
        raise ReviewError('Review filename does not match reviewId')
    return record


def write_review(root, record):
    validate_review(record, root)
    body = json.dumps(record, separators=(',', ':'), sort_keys=True).encode() + b'\n'
    if len(body) > MAX_RECORD_BYTES:
        raise ReviewError('Review record exceeds its size limit')
    ignore = safe_path(root, '.ai/council/runtime/.gitignore')
    atomic_write(ignore, b'*\n')
    path = review_path(root, record['reviewId'])
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    atomic_write(path, body)
    return record


def empty_reviewer(provider):
    return {'provider': provider, 'runId': '', 'status': 'pending', 'findings': []}


def empty_synthesis():
    return {
        'provider': 'kimi_cli', 'runId': '', 'status': 'pending',
        'agreement': [], 'disagreement': [], 'unresolved': [],
    }


def revision_records(root, artifact, artifact_hash):
    directory = safe_path(root, '.ai/council/runtime/reviews')
    if not directory.exists():
        return []
    if not directory.is_dir():
        raise ReviewError('Review record directory is not a directory')
    records = []
    for path in sorted(directory.iterdir()):
        if path.suffix != '.json':
            continue
        record = load_review(root, path.stem)
        if record['artifact'] == artifact and record['artifactHash'] == artifact_hash:
            records.append(record)
    return sorted(records, key=lambda item: item['round'])


def create_review_round(root, artifact, digest, round_number):
    observed = utc_now()
    return write_review(root, {
        'schema': 1,
        'reviewId': review_id(artifact, digest, round_number),
        'artifact': artifact,
        'artifactHash': digest,
        'round': round_number,
        'createdAt': observed,
        'updatedAt': observed,
        'reviewers': [empty_reviewer(provider) for provider in PROVIDERS],
        'synthesis': empty_synthesis(),
        'escalation': {'required': False, 'reason': '', 'status': 'none'},
        'resolution': None,
    })


def validate_retry(existing):
    current = existing[-1]
    if current['round'] >= 2:
        raise ReviewError('At most two review rounds are allowed; human resolution is required')
    if any(item['status'] not in ('complete', 'failed', 'unavailable') for item in current['reviewers']):
        raise ReviewError('A retry requires both reviewers to reach a terminal state')


def start_review(root, artifact, retry=False):
    root = pathlib.Path(root).resolve()
    path = safe_path(root, artifact)
    if path.is_symlink() or not path.is_file():
        raise ReviewError('Review artifact must be a regular non-symlink file')
    artifact = pathlib.Path(artifact).as_posix()
    digest = artifact_digest(path)
    first_id = review_id(artifact, digest, 1)
    with review_lock(root, first_id):
        existing = revision_records(root, artifact, digest)
        if not existing:
            return create_review_round(root, artifact, digest, 1)
        if not retry:
            return existing[-1]
        validate_retry(existing)
        second_id = review_id(artifact, digest, 2)
        with review_lock(root, second_id):
            existing = revision_records(root, artifact, digest)
            validate_retry(existing)
            return create_review_round(root, artifact, digest, 2)


@contextlib.contextmanager
def review_lock(root, value):
    root = pathlib.Path(root).resolve()
    review_path(root, value)
    directory = safe_path(root, '.ai/council/runtime/review-locks')
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    path = safe_path(root, f'.ai/council/runtime/review-locks/{value}.lock')
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def synchronized_transition(function):
    @functools.wraps(function)
    def wrapped(root, value, *args, **kwargs):
        with review_lock(root, value):
            return function(root, value, *args, **kwargs)
    return wrapped


def require_unresolved(record):
    if record['resolution'] is not None:
        raise ReviewError('Review already has human resolution; evidence cannot be replaced')


def require_current_artifact(root, record):
    path = safe_path(root, record['artifact'])
    if path.is_symlink() or not path.is_file() or artifact_digest(path) != record['artifactHash']:
        raise ReviewError('Review is stale; start a new exact-revision review')


def exact_run(root, run_id, provider):
    if not REVIEW_ID.fullmatch(run_id):
        raise ReviewError('Invalid run ID')
    path = record_path(root, run_id)
    if path.is_symlink() or not path.is_file():
        raise ReviewError('Exact run record is unavailable')
    run = validate_record(read_record(path), root)
    if run['provider'] != provider or run['role'] != 'reviewer':
        raise ReviewError(f'Run must be an exact {provider} reviewer record')
    worktree = pathlib.Path(run['worktree'])
    if not worktree.is_dir() or not (worktree / '.git').exists():
        raise ReviewError('Reviewer worktree must be a real repository-confined worktree')
    return run


@synchronized_transition
def assign_reviewer(root, value, provider, run_id):
    root = pathlib.Path(root).resolve()
    record = load_review(root, value)
    require_current_artifact(root, record)
    require_unresolved(record)
    reviewer = next(item for item in record['reviewers'] if item['provider'] == provider)
    run = exact_run(root, run_id, provider)
    other = next(item for item in record['reviewers'] if item['provider'] != provider)
    if other['runId']:
        other_run = validate_record(read_record(record_path(root, other['runId'])), root)
        if pathlib.Path(other_run['worktree']).resolve() == pathlib.Path(run['worktree']).resolve():
            raise ReviewError('Independent reviewers require separate worktrees')
    if reviewer['status'] == 'running' and reviewer['runId'] == run_id:
        return record
    if reviewer['status'] != 'pending':
        raise ReviewError('Reviewer evidence is terminal; create a retry round instead')
    reviewer.update(runId=run_id, status='running', findings=[])
    record['updatedAt'] = utc_now()
    return write_review(root, record)


def read_findings(root, value, artifact, expected_digest=None):
    path = safe_path(root, value)
    payload = read_json(path, MAX_INPUT_BYTES, 'Findings input', expected_digest=expected_digest)
    require_fields(payload, {'status', 'findings'}, 'Findings input')
    if payload['status'] not in ('complete', 'failed', 'unavailable'):
        raise ReviewError('Findings status must be complete, failed, or unavailable')
    if not isinstance(payload['findings'], list) or len(payload['findings']) > MAX_FINDINGS:
        raise ReviewError('Findings input exceeds its collection limit')
    if payload['status'] != 'complete' and payload['findings']:
        raise ReviewError('Failed or unavailable reviewers cannot contain findings')
    for finding in payload['findings']:
        validate_finding(finding, artifact)
    return payload


@synchronized_transition
def record_reviewer(root, value, provider, findings_path, expected_digest=None):
    root = pathlib.Path(root).resolve()
    record = load_review(root, value)
    require_current_artifact(root, record)
    require_unresolved(record)
    reviewer = next(item for item in record['reviewers'] if item['provider'] == provider)
    if reviewer['status'] != 'running':
        raise ReviewError('Reviewer must be assigned and running before recording findings')
    run = exact_run(root, reviewer['runId'], provider)
    other = next(item for item in record['reviewers'] if item['provider'] != provider)
    if other['runId']:
        other_run = exact_run(root, other['runId'], other['provider'])
        if pathlib.Path(run['worktree']).resolve() == pathlib.Path(other_run['worktree']).resolve():
            raise ReviewError('Independent reviewers require separate worktrees')
    payload = read_findings(root, findings_path, record['artifact'], expected_digest=expected_digest)
    reviewer['status'] = payload['status']
    reviewer['findings'] = payload['findings']
    if payload['status'] != 'complete':
        record['synthesis']['status'] = 'incomplete'
        record['escalation'] = {
            'required': True,
            'reason': f'{provider} review is {payload["status"]}; synthesis is incomplete',
            'status': 'pending',
        }
    record['updatedAt'] = utc_now()
    return write_review(root, record)


@synchronized_transition
def synthesize_review(root, value, run_id, findings_path):
    root = pathlib.Path(root).resolve()
    record = load_review(root, value)
    require_current_artifact(root, record)
    require_unresolved(record)
    if record['synthesis']['status'] != 'pending':
        raise ReviewError('Review already has a terminal or incomplete synthesis; start a new round instead')
    if any(reviewer['status'] != 'complete' for reviewer in record['reviewers']):
        raise ReviewError('Kimi synthesis requires complete current Claude Code and Codex reviews')
    exact_run(root, run_id, 'kimi_cli')
    payload = read_json(safe_path(root, findings_path), MAX_INPUT_BYTES, 'Synthesis input')
    require_fields(payload, {'status', 'agreement', 'disagreement', 'unresolved'}, 'Synthesis input')
    if payload['status'] not in ('complete', 'failed', 'unavailable'):
        raise ReviewError('Synthesis status must be complete, failed, or unavailable')
    updated = copy.deepcopy(record)
    updated['synthesis'] = {
        'provider': 'kimi_cli', 'runId': run_id, 'status': payload['status'],
        'agreement': payload['agreement'], 'disagreement': payload['disagreement'],
        'unresolved': payload['unresolved'],
    }
    if payload['status'] != 'complete':
        updated['escalation'] = {
            'required': True, 'reason': f'Kimi synthesis is {payload["status"]}', 'status': 'pending',
        }
    elif payload['disagreement'] or payload['unresolved']:
        updated['escalation'] = {
            'required': True,
            'reason': 'Kimi synthesis preserves material disagreement or unresolved findings',
            'status': 'pending',
        }
    updated['updatedAt'] = utc_now()
    validate_review(updated, root)
    return write_review(root, updated)


@synchronized_transition
def resolve_review(root, value, decision, approver, rationale):
    root = pathlib.Path(root).resolve()
    record = load_review(root, value)
    require_current_artifact(root, record)
    require_unresolved(record)
    bounded_string(approver, 'Approver', 200)
    normalized_approver = approver.strip().lower().replace('-', '_').replace(' ', '_')
    if normalized_approver in {'kimi', 'kimi_cli', 'kimi_code', 'claude', 'claude_code', 'codex', 'agent'}:
        raise ReviewError('Resolution requires an identified human, not a provider identity')
    bounded_string(rationale, 'Resolution rationale', 4000)
    if decision not in ('approved', 'changes-required', 'rejected'):
        raise ReviewError('Human resolution decision is invalid')
    record['resolution'] = {
        'approver': approver, 'decision': decision, 'rationale': rationale, 'resolvedAt': utc_now(),
    }
    if record['escalation']['required']:
        record['escalation']['status'] = 'resolved'
    record['updatedAt'] = utc_now()
    return write_review(root, record)


def public_review(root, record):
    result = copy.deepcopy(record)
    try:
        require_current_artifact(root, record)
        current = True
    except (OSError, ValueError):
        current = False
    result['current'] = current
    if not current:
        for reviewer in result['reviewers']:
            reviewer['status'] = 'stale'
        result['synthesis'] = empty_synthesis()
        result['synthesis']['status'] = 'incomplete'
        result['escalation'] = {
            'required': True,
            'reason': 'Artifact changed or is unavailable; this review is historical',
            'status': 'pending' if record['resolution'] is None else 'resolved',
        }
    return result


def load_reviews(root):
    root = pathlib.Path(root).resolve()
    directory = safe_path(root, '.ai/council/runtime/reviews')
    records = []
    errors = []
    total_bytes = 0
    if not directory.exists():
        return {'schema': 1, 'reviews': [], 'errors': []}
    if not directory.is_dir():
        raise ReviewError('Review record directory is not a directory')
    paths = [path for path in sorted(directory.iterdir()) if path.suffix == '.json']
    for index, path in enumerate(paths):
        if index >= MAX_RECORDS:
            errors.append(f'Review directory exceeds the {MAX_RECORDS}-record limit')
            break
        try:
            if path.is_symlink() or not path.is_file():
                raise ReviewError('Review record must be a regular non-symlink file')
            size = path.stat().st_size
            if size > MAX_RECORD_BYTES:
                raise ReviewError('Review record exceeds 256 KiB')
            if total_bytes + size > MAX_TOTAL_RECORD_BYTES:
                errors.append('Review records exceed the 1 MiB aggregate-read limit')
                break
            total_bytes += size
            record = load_review(root, path.stem)
            records.append(public_review(root, record))
        except (OSError, ValueError) as error:
            errors.append(f'{path.name}: {error}'[:500])
    return {'schema': 1, 'reviews': records, 'errors': errors[:8]}


def result(record):
    if record['resolution'] is not None:
        state = f"resolved:{record['resolution']['decision']}"
    elif record['synthesis']['status'] != 'pending':
        state = 'synthesized' if record['synthesis']['status'] == 'complete' else record['synthesis']['status']
    elif all(item['status'] == 'complete' for item in record['reviewers']):
        state = 'awaiting-synthesis'
    elif any(item['status'] == 'running' for item in record['reviewers']):
        state = 'running'
    else:
        state = 'pending'
    return {'reviewId': record['reviewId'], 'state': state}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    commands = parser.add_subparsers(dest='command', required=True)
    start = commands.add_parser('start')
    start.add_argument('--artifact', required=True)
    start.add_argument('--retry', action='store_true')
    for name in ('assign', 'record'):
        command = commands.add_parser(name)
        command.add_argument('--review', required=True)
        command.add_argument('--provider', choices=PROVIDERS, required=True)
        if name == 'assign':
            command.add_argument('--run', required=True)
        else:
            command.add_argument('--findings', required=True)
    synthesis = commands.add_parser('synthesize')
    synthesis.add_argument('--review', required=True)
    synthesis.add_argument('--run', required=True)
    synthesis.add_argument('--findings', required=True)
    resolution = commands.add_parser('resolve')
    resolution.add_argument('--review', required=True)
    resolution.add_argument('--decision', choices=('approved', 'changes-required', 'rejected'), required=True)
    resolution.add_argument('--approver', required=True)
    resolution.add_argument('--rationale', required=True)
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    try:
        if args.command == 'start':
            record = start_review(root, args.artifact, args.retry)
        elif args.command == 'assign':
            record = assign_reviewer(root, args.review, args.provider, args.run)
        elif args.command == 'record':
            record = record_reviewer(root, args.review, args.provider, args.findings)
        elif args.command == 'synthesize':
            record = synthesize_review(root, args.review, args.run, args.findings)
        else:
            record = resolve_review(root, args.review, args.decision, args.approver, args.rationale)
        print(json.dumps(result(record), separators=(',', ':')))
        return 0
    except (OSError, ValueError) as error:
        print(f'ERROR: {str(error)[:500]}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
