#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import pathlib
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
    return pathlib.Path(root).resolve() / '.ai/council/workflow.json'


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


def load_manifest(root):
    path = manifest_path(root)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError('Workflow manifest is too large')
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError('Workflow manifest must be a JSON object')
    return data


def write_manifest(root, data):
    path = manifest_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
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


def validate_manifest(root, data=None):
    root = pathlib.Path(root).resolve()
    try:
        if data is None:
            data = load_manifest(root)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return [f'Cannot read workflow manifest: {error}']
    errors = []
    for key in ('schema', 'project', 'stages', 'handoffs', 'gates', 'checks'):
        if key not in data:
            errors.append(f'Missing workflow field: {key}')
    if errors:
        return errors
    stages = data['stages']
    gates = data['gates']
    checks = data['checks']
    handoffs = data['handoffs']
    if not isinstance(stages, list) or not isinstance(gates, list) or not isinstance(checks, list) or not isinstance(handoffs, list):
        return ['Stages, gates, checks, and handoffs must be arrays']
    for name, items in (('stages', stages), ('handoffs', handoffs), ('gates', gates), ('checks', checks)):
        if any(not isinstance(item, dict) for item in items):
            errors.append(f'{name} entries must be objects')
    stage_map = {stage.get('id'): stage for stage in stages if isinstance(stage, dict)}
    if len(stage_map) != len(stages):
        errors.append('Stage IDs must be unique objects')
    for stage in stages:
        if not isinstance(stage, dict):
            continue
        if stage.get('status') not in STAGE_STATUSES:
            errors.append(f"Invalid stage status: {stage.get('status')}")
        artifacts = stage.get('artifacts', [])
        dependencies = stage.get('dependsOn', [])
        if not isinstance(artifacts, list) or not isinstance(dependencies, list):
            errors.append(f"Stage {stage.get('id')} artifacts and dependsOn must be arrays")
            continue
        for artifact in artifacts:
            try:
                safe_path(root, artifact)
            except ValueError as error:
                errors.append(str(error))
        for dependency in dependencies:
            if dependency == stage.get('id'):
                errors.append(f"Stage {stage.get('id')} depends on itself")
            elif dependency not in stage_map:
                errors.append(f"Stage {stage.get('id')} depends on unknown stage {dependency}")
            elif stage.get('status') == 'done' and stage_map[dependency].get('status') != 'done':
                errors.append(f"Stage {stage.get('id')} is done before dependency {dependency}")
    for handoff in handoffs:
        if not isinstance(handoff, dict):
            continue
        source = handoff.get('from')
        target = handoff.get('to')
        if source == target:
            errors.append(f'Handoff from {source} to itself is not allowed')
        if source not in stage_map or target not in stage_map:
            errors.append(f'Handoff references unknown stage: {source} -> {target}')
        try:
            safe_path(root, handoff.get('artifact', ''))
        except ValueError as error:
            errors.append(str(error))
    if _cycle([handoff for handoff in handoffs if isinstance(handoff, dict)]):
        errors.append('Handoffs contain a cycle')
    for gate in gates:
        if not isinstance(gate, dict):
            continue
        if gate.get('status') not in GATE_STATUSES:
            errors.append(f"Invalid gate status: {gate.get('status')}")
        if gate.get('status') != 'approved':
            continue
        artifact = gate.get('artifact', '')
        try:
            path = safe_path(root, artifact)
        except ValueError as error:
            errors.append(str(error))
            continue
        if not path.is_file():
            errors.append(f'Approved artifact is missing for {gate.get("id")}: {artifact}')
            continue
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current != gate.get('revision'):
            errors.append(f'Approval is stale for {gate.get("id")}: {artifact}')
        if gate.get('decision') != 'approved' or not gate.get('approver') or not gate.get('decidedAt'):
            errors.append(f'Approved gate {gate.get("id")} lacks decision metadata')
    for check in checks:
        if not isinstance(check, dict):
            continue
        if check.get('status') not in CHECK_STATUSES:
            errors.append(f"Invalid check status: {check.get('status')}")
        if check.get('status') == 'passed' and not check.get('revision'):
            errors.append(f'Passed check {check.get("id")} lacks a revision')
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
    stage.add_argument('--owner', default='')
    stage.add_argument('--session', default='')
    stage.add_argument('--artifacts', nargs='*', default=[])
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
    check.add_argument('--command', dest='check_command', default='')
    check.add_argument('--evidence', default='')
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    try:
        if args.command == 'init':
            path = manifest_path(root)
            if path.exists():
                raise ValueError('Workflow manifest already exists')
            write_manifest(root, default_manifest(root))
            _find(load_manifest(root)['stages'], 'D0')
            print(path)
            return 0
        data = load_manifest(root)
        if args.command == 'set-stage':
            stage = _find(data['stages'], args.id)
            stage['status'] = args.status
            if args.owner:
                stage['owner'] = args.owner
            if args.session:
                stage['session'] = args.session
            if args.artifacts:
                for artifact in args.artifacts:
                    safe_path(root, artifact)
                stage['artifacts'] = args.artifacts
                stage['revision'] = _current_revision(root)
        elif args.command == 'record-gate':
            gate = _find(data['gates'], args.id)
            path = safe_path(root, args.artifact)
            if not path.is_file():
                raise ValueError(f'Gate artifact does not exist: {args.artifact}')
            gate.update({
                'artifact': args.artifact,
                'status': args.decision,
                'decision': args.decision,
                'approver': args.approver,
                'decidedAt': datetime.now(timezone.utc).isoformat(),
                'revision': hashlib.sha256(path.read_bytes()).hexdigest(),
            })
        elif args.command == 'handoff':
            _find(data['stages'], args.source)
            _find(data['stages'], args.target)
            safe_path(root, args.artifact)
            data['handoffs'].append({
                'from': args.source,
                'to': args.target,
                'artifact': args.artifact,
                'revision': _current_revision(root),
                'reason': args.reason,
            })
        elif args.command == 'record-check':
            check = _find(data['checks'], args.id)
            check['status'] = args.status
            check['revision'] = _current_revision(root)
            if args.check_command:
                check['command'] = args.check_command
            if args.evidence:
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
