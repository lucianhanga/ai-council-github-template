#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone


STAGES = (
    ('D0', 'intake', 'human'),
    ('D1', 'discovery', 'kimi'),
    ('D2', 'architecture', 'council'),
    ('D3', 'planning', 'kimi'),
    ('D4', 'skeleton', 'council'),
    ('D5', 'delivery', 'council'),
    ('D6', 'evolution', 'council'),
)
GATES = (
    ('G1', 'decision'),
    ('G2', 'decision'),
    ('G3', 'publication'),
    ('G4', 'implementation'),
    ('G5', 'review'),
)
STAGE_STATUSES = {'not-started', 'ready', 'in-progress', 'blocked', 'waiting-approval', 'done', 'stale', 'failed'}
GATE_STATUSES = {'pending', 'approved', 'rejected', 'stale', 'blocked'}
CHECK_STATUSES = {'not-run', 'running', 'passed', 'failed', 'stale'}
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ARTIFACT_BYTES = 1024 * 1024
SCHEMA_PATH = pathlib.Path(__file__).resolve().parents[1] / '.ai/council/workflow.schema.json'
STAGE_GATES = {'D1': 'G1', 'D2': 'G2', 'D4': 'G3', 'D5': 'G4', 'D6': 'G5'}
HANDOFF_GATES = {('D1', 'D2'): 'G1', ('D2', 'D3'): 'G2'}
ALLOWED_TRANSITIONS = {
    'not-started': {'ready', 'in-progress', 'blocked'},
    'ready': {'not-started', 'in-progress', 'blocked'},
    'in-progress': {'ready', 'waiting-approval', 'blocked', 'failed', 'done'},
    'blocked': {'ready', 'in-progress', 'failed'},
    'waiting-approval': {'in-progress', 'blocked', 'done', 'stale'},
    'failed': {'ready', 'in-progress', 'blocked'},
    'stale': {'ready', 'in-progress', 'blocked'},
    'done': {'in-progress', 'stale'},
}


def default_manifest(root):
    root = pathlib.Path(root).resolve()
    return {
        'schema': 1,
        'project': {'name': root.name, 'issue': None, 'change': 'unassigned'},
        'stages': [
            {
                'id': stage_id,
                'kind': kind,
                'status': 'not-started',
                'owner': owner,
                'artifacts': [],
                'revision': '',
                'session': '',
                'dependsOn': [] if index == 0 else [STAGES[index - 1][0]],
            }
            for index, (stage_id, kind, owner) in enumerate(STAGES)
        ],
        'handoffs': [],
        'gates': [
            {'id': gate_id, 'kind': kind, 'status': 'pending', 'artifact': '', 'revision': '', 'decision': None, 'approver': None, 'decidedAt': None}
            for gate_id, kind in GATES
        ],
        'checks': [
            {'id': 'quality-gate', 'status': 'not-run', 'command': 'bash .ai/scripts/quality-gate.sh', 'revision': '', 'evidence': None},
        ],
    }


def manifest_path(root):
    return safe_path(root, '.ai/council/workflow.json')


def safe_path(root, value):
    root = pathlib.Path(root).resolve()
    path = pathlib.Path(value)
    if not value or path.is_absolute() or '..' in path.parts:
        raise ValueError(f'Artifact must be a relative path inside the project: {value}')
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f'Artifact path contains a symlink: {value}')
    resolved = (root / path).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ValueError(f'Artifact is outside the project: {value}')
    return resolved


class ManifestTooLargeError(ValueError):
    pass


def load_manifest(root):
    path = manifest_path(root)
    with path.open('rb') as source:
        body = source.read(MAX_MANIFEST_BYTES + 1)
    if len(body) > MAX_MANIFEST_BYTES:
        raise ManifestTooLargeError('Workflow manifest is too large')
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError('Workflow manifest must be a JSON object')
    return data


def write_manifest(root, data):
    path = manifest_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = manifest_path(root)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as temporary:
        json.dump(data, temporary, indent=2, sort_keys=True)
        temporary.write('\n')
        temporary.flush()
        os.fsync(temporary.fileno())
    os.replace(temporary.name, path)


def _cycle(items):
    edges = {}
    for item in items:
        edges.setdefault(item['from'], []).append(item['to'])
    visited = set()
    active = set()

    def visit(node):
        if node in active:
            return True
        if node in visited:
            return False
        active.add(node)
        for target in edges.get(node, []):
            if visit(target):
                return True
        active.remove(node)
        visited.add(node)
        return False

    return any(visit(node) for node in edges)


def _matches_type(value, expected):
    return {
        'object': isinstance(value, dict),
        'array': isinstance(value, list),
        'string': isinstance(value, str),
        'null': value is None,
    }.get(expected, True)


def _schema_errors(value, rule, document, path='workflow'):
    if '$ref' in rule:
        target = document
        for part in rule['$ref'].removeprefix('#/').split('/'):
            target = target[part]
        return _schema_errors(value, target, document, path)
    expected = rule.get('type')
    if expected:
        allowed = expected if isinstance(expected, list) else [expected]
        if not any(_matches_type(value, item) for item in allowed):
            return [f'{path}: expected {" or ".join(allowed)}']
    errors = []
    if 'const' in rule and (type(value) is not type(rule['const']) or value != rule['const']):
        errors.append(f'{path}: expected {rule["const"]!r}')
    if 'enum' in rule and value not in rule['enum']:
        errors.append(f'{path}: invalid value {value!r}')
    if isinstance(value, str):
        if len(value) < rule.get('minLength', 0):
            errors.append(f'{path}: must not be empty')
        if 'pattern' in rule and not re.search(rule['pattern'], value):
            errors.append(f'{path}: invalid identifier {value!r}')
    if isinstance(value, list):
        if len(value) < rule.get('minItems', 0) or len(value) > rule.get('maxItems', len(value)):
            errors.append(f'{path}: invalid item count {len(value)}')
        if 'items' in rule:
            for index, item in enumerate(value):
                errors.extend(_schema_errors(item, rule['items'], document, f'{path}[{index}]'))
    if isinstance(value, dict):
        for key in rule.get('required', []):
            if key not in value:
                errors.append(f'{path}: missing field {key}')
        properties = rule.get('properties', {})
        if rule.get('additionalProperties') is False:
            for key in sorted(set(value) - set(properties)):
                errors.append(f'{path}: undeclared field {key}')
        for key, child in properties.items():
            if key in value:
                errors.extend(_schema_errors(value[key], child, document, f'{path}.{key}'))
    return errors


def artifact_digest(path):
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as source:
        while chunk := source.read(64 * 1024):
            size += len(chunk)
            if size > MAX_ARTIFACT_BYTES:
                raise ValueError(f'Artifact is too large (maximum {MAX_ARTIFACT_BYTES} bytes): {path.name}')
            digest.update(chunk)
    return digest.hexdigest()


def validate_manifest(root, data=None):
    root = pathlib.Path(root).resolve()
    try:
        if data is None:
            data = load_manifest(root)
        schema = json.loads(SCHEMA_PATH.read_bytes())
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return [f'Cannot read workflow manifest: {error}']
    errors = _schema_errors(data, schema, schema)
    if errors:
        return errors
    stages = data['stages']
    gates = data['gates']
    checks = data['checks']
    handoffs = data['handoffs']
    stage_map = {stage['id']: stage for stage in stages}
    gate_map = {gate['id']: gate for gate in gates}
    if len(stage_map) != len(stages):
        errors.append('Stage IDs must be unique')
    if len(gate_map) != len(gates):
        errors.append('Gate IDs must be unique')
    if len({check['id'] for check in checks}) != len(checks):
        errors.append('Check IDs must be unique')
    handoff_keys = [(item['from'], item['to'], item['artifact']) for item in handoffs]
    if len(set(handoff_keys)) != len(handoff_keys):
        errors.append('Handoffs must be unique')
    for stage in stages:
        for artifact in stage['artifacts']:
            try:
                path = safe_path(root, artifact)
                if stage['status'] == 'done' and not path.is_file():
                    errors.append(f'Done stage {stage["id"]} artifact is missing: {artifact}')
            except ValueError as error:
                errors.append(str(error))
        for dependency in stage['dependsOn']:
            if dependency == stage['id']:
                errors.append(f'Stage {stage["id"]} depends on itself')
            elif dependency not in stage_map:
                errors.append(f'Stage {stage["id"]} depends on unknown stage {dependency}')
            elif stage['status'] == 'done' and stage_map[dependency]['status'] != 'done':
                errors.append(f'Stage {stage["id"]} is done before dependency {dependency}')
        gate_id = STAGE_GATES.get(stage['id'])
        if stage['status'] == 'done' and gate_id and gate_map.get(gate_id, {}).get('status') != 'approved':
            errors.append(f'Stage {stage["id"]} cannot be done before {gate_id} approval')
        if stage['status'] == 'done' and stage['id'] == 'D2' and not any(
            handoff['from'] == 'D1' and handoff['to'] == 'D2' for handoff in handoffs
        ):
            errors.append('Stage D2 cannot be done without the approved D1 -> D2 handoff')
    dependency_edges = [
        {'from': dependency, 'to': stage['id']}
        for stage in stages for dependency in stage['dependsOn'] if dependency in stage_map
    ]
    if _cycle(dependency_edges):
        errors.append('Stage dependencies contain a cycle')
    for handoff in handoffs:
        source = handoff['from']
        target = handoff['to']
        if source == target:
            errors.append(f'Handoff from {source} to itself is not allowed')
        if source not in stage_map or target not in stage_map:
            errors.append(f'Handoff references unknown stage: {source} -> {target}')
        try:
            path = safe_path(root, handoff['artifact'])
            if not path.is_file():
                raise ValueError(f'Handoff artifact is missing: {handoff["artifact"]}')
            current = artifact_digest(path)
            if current != handoff['revision']:
                errors.append(f'Handoff revision is stale for {source} -> {target}: {handoff["artifact"]}')
            required_gate = HANDOFF_GATES.get((source, target))
            approved = [
                gate for gate in gates
                if gate['status'] == 'approved' and gate['artifact'] == handoff['artifact']
                and gate['revision'] == current and (required_gate is None or gate['id'] == required_gate)
            ]
            if not approved:
                errors.append(f'Handoff {source} -> {target} lacks a matching approved artifact revision')
        except ValueError as error:
            errors.append(str(error))
    if _cycle(handoffs):
        errors.append('Handoffs contain a cycle')
    for gate in gates:
        if gate['status'] != 'approved':
            continue
        artifact = gate['artifact']
        try:
            path = safe_path(root, artifact)
            if not path.is_file():
                raise ValueError(f'Approved artifact is missing for {gate["id"]}: {artifact}')
            current = artifact_digest(path)
            if current != gate['revision']:
                errors.append(f'Approval is stale for {gate["id"]}: {artifact}')
        except ValueError as error:
            errors.append(str(error))
        if gate['decision'] != 'approved' or not gate['approver'] or not gate['decidedAt']:
            errors.append(f'Approved gate {gate["id"]} lacks decision metadata')
    for check in checks:
        if check['status'] == 'passed' and not check['revision']:
            errors.append(f'Passed check {check["id"]} lacks a revision')
    return errors


def _current_revision(root):
    result = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ''


def _find(items, key):
    for item in items:
        if item.get('id') == key:
            return item
    raise ValueError(f'Unknown workflow item: {key}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    subparsers = parser.add_subparsers(dest='command', required=True)
    subparsers.add_parser('init').add_argument('--change', required=True)
    subparsers.add_parser('validate')
    stage = subparsers.add_parser('set-stage')
    stage.add_argument('id')
    stage.add_argument('--status', choices=sorted(STAGE_STATUSES), required=True)
    stage.add_argument('--owner', default=None)
    stage.add_argument('--session', default=None)
    stage.add_argument('--artifacts', nargs='*', default=None)
    gate = subparsers.add_parser('record-gate')
    gate.add_argument('id')
    gate.add_argument('--artifact', required=True)
    gate.add_argument('--decision', choices=('approved', 'rejected'), required=True)
    gate.add_argument('--approver', required=True)
    handoff = subparsers.add_parser('handoff')
    handoff.add_argument('source')
    handoff.add_argument('target')
    handoff.add_argument('--artifact', required=True)
    handoff.add_argument('--reason', required=True)
    check = subparsers.add_parser('record-check')
    check.add_argument('id')
    check.add_argument('--status', choices=sorted(CHECK_STATUSES), required=True)
    check.add_argument('--command', dest='check_command', default=None)
    check.add_argument('--evidence', default=None)
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    try:
        if args.command == 'init':
            path = manifest_path(root)
            if path.exists():
                raise ValueError('Workflow manifest already exists')
            data = default_manifest(root)
            data['project']['change'] = args.change
            errors = validate_manifest(root, data)
            if errors:
                raise ValueError('\n'.join(errors))
            write_manifest(root, data)
            _find(load_manifest(root)['stages'], 'D0')
            print(path)
            return 0
        data = load_manifest(root)
        errors = validate_manifest(root, data)
        if errors and args.command not in ('record-gate', 'handoff'):
            raise ValueError('\n'.join(errors))
        if args.command in ('record-gate', 'handoff'):
            schema = json.loads(SCHEMA_PATH.read_bytes())
            structural_errors = _schema_errors(data, schema, schema)
            if structural_errors:
                raise ValueError('\n'.join(structural_errors))
        if args.command == 'set-stage':
            stage = _find(data['stages'], args.id)
            if args.status != stage['status'] and args.status not in ALLOWED_TRANSITIONS[stage['status']]:
                raise ValueError(f'Invalid stage transition for {args.id}: {stage["status"]} -> {args.status}')
            stage['status'] = args.status
            if args.owner is not None:
                stage['owner'] = args.owner
            if args.session is not None:
                stage['session'] = args.session
            if args.artifacts is not None:
                for artifact in args.artifacts:
                    safe_path(root, artifact)
                stage['artifacts'] = args.artifacts
                stage['revision'] = _current_revision(root)
        elif args.command == 'record-gate':
            gate = _find(data['gates'], args.id)
            path = safe_path(root, args.artifact)
            if not path.is_file():
                raise ValueError(f'Gate artifact does not exist: {args.artifact}')
            revision = artifact_digest(path)
            gate.update({
                'artifact': args.artifact,
                'status': args.decision,
                'decision': args.decision,
                'approver': args.approver,
                'decidedAt': datetime.now(timezone.utc).isoformat(),
                'revision': revision,
            })
            if args.decision == 'approved':
                for handoff in data['handoffs']:
                    if handoff['artifact'] == args.artifact:
                        handoff['revision'] = revision
        elif args.command == 'handoff':
            _find(data['stages'], args.source)
            _find(data['stages'], args.target)
            path = safe_path(root, args.artifact)
            if not path.is_file():
                raise ValueError(f'Handoff artifact does not exist: {args.artifact}')
            revision = artifact_digest(path)
            required_gate = HANDOFF_GATES.get((args.source, args.target))
            if not any(
                gate['status'] == 'approved' and gate['artifact'] == args.artifact
                and gate['revision'] == revision and (required_gate is None or gate['id'] == required_gate)
                for gate in data['gates']
            ):
                raise ValueError('Handoff requires a matching approved artifact revision')
            record = {
                'from': args.source,
                'to': args.target,
                'artifact': args.artifact,
                'revision': revision,
                'reason': args.reason,
            }
            existing = next((item for item in data['handoffs'] if item['from'] == args.source and item['to'] == args.target), None)
            if existing:
                existing.update(record)
            else:
                data['handoffs'].append(record)
        elif args.command == 'record-check':
            check = _find(data['checks'], args.id)
            check['status'] = args.status
            check['revision'] = _current_revision(root)
            if args.check_command is not None:
                check['command'] = args.check_command
            if args.evidence is not None:
                check['evidence'] = args.evidence
        errors = validate_manifest(root, data)
        if errors:
            raise ValueError('\n'.join(errors))
        if args.command != 'validate':
            write_manifest(root, data)
            print(f'Updated {manifest_path(root)}')
        else:
            print('Workflow manifest is valid')
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
