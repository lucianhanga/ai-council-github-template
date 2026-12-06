#!/usr/bin/env python3
"""Validate and mutate a local dependency-aware publication preview."""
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
from tools.council_runs import timestamp, valid_time
from tools.council_workflow import safe_path


MAX_PLAN_BYTES = 256 * 1024
MAX_ITEMS = 200
MAX_MILESTONES = 50
MAX_REFERENCES = 20
KEY = re.compile(r'^[A-Z][A-Z0-9]{0,15}-[0-9]{3}$')
ITEM_FIELDS = {'key', 'title', 'description', 'kind', 'priority', 'parent', 'dependsOn', 'milestone'}
MILESTONE_FIELDS = {'key', 'title', 'description', 'dueOn', 'state'}
PLAN_FIELDS = {'schema', 'items', 'milestones', 'revision', 'createdAt', 'updatedAt', 'approval'}
APPROVAL_FIELDS = {'approver', 'decision', 'revision', 'decidedAt'}
KINDS = {'epic', 'feature', 'task'}
PRIORITIES = {'low', 'medium', 'high', 'urgent'}


class PlanningError(ValueError):
    pass


class RevisionConflict(PlanningError):
    pass


def utc_now():
    return timestamp(datetime.datetime.now(datetime.timezone.utc))


def planning_path(root):
    return safe_path(root, '.ai/council/runtime/planning.json')


@contextlib.contextmanager
def planning_lock(root):
    root = pathlib.Path(root).resolve()
    planning_path(root)
    path = safe_path(root, '.ai/council/runtime/planning.lock')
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


def locked_mutation(function):
    @functools.wraps(function)
    def wrapped(root, *args):
        with planning_lock(root):
            return function(root, *args)
    return wrapped


def items_revision(items, milestones=None):
    content = {'items': items, 'milestones': milestones or []}
    body = json.dumps(content, separators=(',', ':'), sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(body).hexdigest()


def require_fields(value, fields, label):
    if not isinstance(value, dict):
        raise PlanningError(f'{label} must be an object')
    unknown = set(value) - fields
    missing = fields - set(value)
    if unknown:
        raise PlanningError(f'{label} contains unknown fields: {", ".join(sorted(unknown))}')
    if missing:
        raise PlanningError(f'{label} is missing fields: {", ".join(sorted(missing))}')


def bounded_string(value, label, maximum, empty=False):
    if not isinstance(value, str) or (not empty and not value.strip()) or len(value) > maximum:
        raise PlanningError(f'{label} exceeds its string boundary')
    return value


def normalize_item(item):
    if isinstance(item, dict):
        item = dict(item)
        item.setdefault('milestone', '')
    return item


def validate_item(item):
    require_fields(item, ITEM_FIELDS, 'Plan item')
    for field in ('key', 'kind', 'priority', 'parent', 'milestone'):
        if not isinstance(item[field], str):
            raise PlanningError(f'{field} must be a string')
    if not KEY.fullmatch(item['key']):
        raise PlanningError('Item key must look like DOC-001')
    bounded_string(item['title'], 'Item title', 200)
    bounded_string(item['description'], 'Item description', 4000, empty=True)
    if item['kind'] not in KINDS or item['priority'] not in PRIORITIES:
        raise PlanningError('Item kind or priority is invalid')
    if item['parent'] and not KEY.fullmatch(item['parent']):
        raise PlanningError('Parent key is invalid')
    if item['parent'] == item['key']:
        raise PlanningError('An item cannot be its own parent')
    if item['milestone'] and not KEY.fullmatch(item['milestone']):
        raise PlanningError('Milestone key is invalid')
    dependencies = item['dependsOn']
    if not isinstance(dependencies, list) or len(dependencies) > MAX_REFERENCES:
        raise PlanningError('Item dependencies exceed their collection boundary')
    if any(not isinstance(value, str) or not KEY.fullmatch(value) for value in dependencies):
        raise PlanningError('Dependency keys are invalid')
    if item['key'] in dependencies:
        raise PlanningError('An item cannot depend on itself')
    if len(set(dependencies)) != len(dependencies):
        raise PlanningError('Duplicate dependencies are not allowed')
    return item


def validate_milestone(milestone):
    require_fields(milestone, MILESTONE_FIELDS, 'Milestone')
    for field in ('key', 'title', 'description', 'dueOn', 'state'):
        if not isinstance(milestone[field], str):
            raise PlanningError(f'Milestone {field} must be a string')
    if not KEY.fullmatch(milestone['key']):
        raise PlanningError('Milestone key must look like RELEASE-001')
    bounded_string(milestone['title'], 'Milestone title', 200)
    bounded_string(milestone['description'], 'Milestone description', 4000, empty=True)
    if milestone['state'] != 'open':
        raise PlanningError('Planned milestones must be open')
    if milestone['dueOn']:
        try:
            parsed = datetime.date.fromisoformat(milestone['dueOn'])
        except ValueError:
            raise PlanningError('Milestone dueOn must be a valid ISO calendar date')
        if parsed.isoformat() != milestone['dueOn']:
            raise PlanningError('Milestone dueOn must be a valid ISO calendar date')
    return milestone


def assert_acyclic(items, field):
    edges = {}
    for item in items:
        if field == 'parent':
            edges[item['key']] = [item[field]] if item[field] else []
        elif field == 'combined':
            edges[item['key']] = item['dependsOn'] + ([item['parent']] if item['parent'] else [])
        else:
            edges[item['key']] = item[field]
    visited = set()
    active = set()

    def visit(key):
        if key in active:
            raise PlanningError(f'Plan {field} relationships contain a cycle')
        if key in visited:
            return
        active.add(key)
        for target in edges.get(key, []):
            visit(target)
        active.remove(key)
        visited.add(key)

    for key in edges:
        visit(key)


def validate_plan(plan):
    require_fields(plan, PLAN_FIELDS, 'Plan')
    if type(plan['schema']) is not int or plan['schema'] != 1:
        raise PlanningError('Plan schema must be 1')
    if not isinstance(plan['items'], list) or len(plan['items']) > MAX_ITEMS:
        raise PlanningError('Plan exceeds its item boundary')
    if not isinstance(plan['milestones'], list) or len(plan['milestones']) > MAX_MILESTONES:
        raise PlanningError('Plan exceeds its milestone boundary')
    for milestone in plan['milestones']:
        validate_milestone(milestone)
    milestone_keys = [milestone['key'] for milestone in plan['milestones']]
    if len(set(milestone_keys)) != len(milestone_keys):
        raise PlanningError('Milestone keys must be unique')
    for item in plan['items']:
        validate_item(item)
    keys = [item['key'] for item in plan['items']]
    if len(set(keys)) != len(keys):
        raise PlanningError('Item keys must be unique')
    for item in plan['items']:
        if item['parent'] and item['parent'] not in keys:
            raise PlanningError(f"Missing parent: {item['parent']}")
        for dependency in item['dependsOn']:
            if dependency not in keys:
                raise PlanningError(f'Missing dependency: {dependency}')
    for item in plan['items']:
        if item['milestone'] and item['milestone'] not in milestone_keys:
            raise PlanningError(f"Missing milestone: {item['milestone']}")
    assert_acyclic(plan['items'], 'parent')
    assert_acyclic(plan['items'], 'dependsOn')
    assert_acyclic(plan['items'], 'combined')
    if plan['revision'] != items_revision(plan['items'], plan['milestones']):
        raise PlanningError('Plan revision does not match item content')
    for field in ('createdAt', 'updatedAt'):
        if not valid_time(plan[field]):
            raise PlanningError(f'{field} must be a timezone-aware timestamp')
    approval = plan['approval']
    if approval is not None:
        require_fields(approval, APPROVAL_FIELDS, 'Approval')
        bounded_string(approval['approver'], 'Approver', 200)
        if approval['decision'] != 'approved' or not isinstance(approval['revision'], str) or not re.fullmatch(r'[a-f0-9]{64}', approval['revision']):
            raise PlanningError('Approval decision or revision is invalid')
        if not valid_time(approval['decidedAt']):
            raise PlanningError('Approval timestamp is invalid')
    return plan


def public_plan(plan):
    result = copy.deepcopy(plan)
    approval = result['approval']
    result['approvalStatus'] = (
        'not-approved' if approval is None
        else 'approved' if approval['revision'] == result['revision']
        else 'stale'
    )
    return result


def empty_plan():
    items = []
    milestones = []
    return {
        'schema': 1, 'items': items, 'milestones': milestones,
        'revision': items_revision(items, milestones),
        'createdAt': None, 'updatedAt': None, 'approval': None, 'approvalStatus': 'not-approved',
    }


def load_plan(root):
    path = planning_path(root)
    if not path.exists():
        return empty_plan()
    if path.is_symlink() or not path.is_file():
        raise PlanningError('Plan must be a regular non-symlink file')
    with path.open('rb') as source:
        body = source.read(MAX_PLAN_BYTES + 1)
    if len(body) > MAX_PLAN_BYTES:
        raise PlanningError('Plan exceeds 256 KiB')
    try:
        plan = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PlanningError('Plan is malformed JSON')
    if isinstance(plan, dict) and plan.get('schema') == 1 and 'milestones' not in plan:
        original_revision = plan.get('revision')
        original_items = plan.get('items')
        if isinstance(original_items, list):
            legacy_body = json.dumps(
                original_items, separators=(',', ':'), sort_keys=True, ensure_ascii=True,
            ).encode()
            legacy_valid = original_revision == hashlib.sha256(legacy_body).hexdigest()
        else:
            legacy_valid = False
        plan['milestones'] = []
        if isinstance(original_items, list):
            plan['items'] = [normalize_item(item) for item in original_items]
        if legacy_valid:
            plan['revision'] = items_revision(plan['items'], plan['milestones'])
    return public_plan(validate_plan(plan))


def write_plan(root, plan):
    validate_plan(plan)
    body = json.dumps(plan, separators=(',', ':'), sort_keys=True, ensure_ascii=True).encode() + b'\n'
    if len(body) > MAX_PLAN_BYTES:
        raise PlanningError('Plan exceeds 256 KiB')
    ignore = safe_path(root, '.ai/council/runtime/.gitignore')
    atomic_write(ignore, b'*\n')
    path = planning_path(root)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    atomic_write(path, body)
    return public_plan(plan)


def stored_plan(root):
    plan = load_plan(root)
    plan.pop('approvalStatus', None)
    return plan


def require_base_revision(plan, base_revision):
    if not isinstance(base_revision, str) or not re.fullmatch(r'[a-f0-9]{64}', base_revision):
        raise PlanningError('A valid baseRevision is required')
    if base_revision != plan['revision']:
        raise RevisionConflict('Plan changed; reconcile the new revision before saving')


def mutate_plan(root, base_revision, change):
    plan = stored_plan(root)
    require_base_revision(plan, base_revision)
    change(plan)
    plan['revision'] = items_revision(plan['items'], plan['milestones'])
    observed = utc_now()
    if plan['createdAt'] is None:
        plan['createdAt'] = observed
    plan['updatedAt'] = observed
    return write_plan(root, plan)


@locked_mutation
def create_item(root, item, base_revision):
    item = normalize_item(item)
    validate_item(item)

    def create(plan):
        if any(existing['key'] == item['key'] for existing in plan['items']):
            raise PlanningError(f"Item key already exists: {item['key']}")
        plan['items'].append(copy.deepcopy(item))
    return mutate_plan(root, base_revision, create)


@locked_mutation
def update_item(root, key, item, base_revision):
    if not isinstance(item, dict):
        raise PlanningError('Updated plan item must be an object')
    if key != item.get('key'):
        raise PlanningError('Stable item keys cannot be changed')
    item = normalize_item(item)
    validate_item(item)

    def update(plan):
        for index, existing in enumerate(plan['items']):
            if existing['key'] == key:
                plan['items'][index] = copy.deepcopy(item)
                return
        raise PlanningError(f'Unknown item: {key}')
    return mutate_plan(root, base_revision, update)


@locked_mutation
def delete_item(root, key, base_revision):
    if not KEY.fullmatch(key):
        raise PlanningError('Invalid item key')

    def delete(plan):
        original = len(plan['items'])
        plan['items'] = [item for item in plan['items'] if item['key'] != key]
        if len(plan['items']) == original:
            raise PlanningError(f'Unknown item: {key}')
    return mutate_plan(root, base_revision, delete)


@locked_mutation
def create_milestone(root, milestone, base_revision):
    validate_milestone(milestone)

    def create(plan):
        if any(existing['key'] == milestone['key'] for existing in plan['milestones']):
            raise PlanningError(f"Milestone key already exists: {milestone['key']}")
        plan['milestones'].append(copy.deepcopy(milestone))
    return mutate_plan(root, base_revision, create)


@locked_mutation
def update_milestone(root, key, milestone, base_revision):
    if not isinstance(milestone, dict):
        raise PlanningError('Updated milestone must be an object')
    if key != milestone.get('key'):
        raise PlanningError('Stable milestone keys cannot be changed')
    validate_milestone(milestone)

    def update(plan):
        for index, existing in enumerate(plan['milestones']):
            if existing['key'] == key:
                plan['milestones'][index] = copy.deepcopy(milestone)
                return
        raise PlanningError(f'Unknown milestone: {key}')
    return mutate_plan(root, base_revision, update)


@locked_mutation
def delete_milestone(root, key, base_revision):
    if not KEY.fullmatch(key):
        raise PlanningError('Invalid milestone key')

    def delete(plan):
        if any(item['milestone'] == key for item in plan['items']):
            raise PlanningError('Cannot delete an assigned milestone')
        original = len(plan['milestones'])
        plan['milestones'] = [milestone for milestone in plan['milestones'] if milestone['key'] != key]
        if len(plan['milestones']) == original:
            raise PlanningError(f'Unknown milestone: {key}')
    return mutate_plan(root, base_revision, delete)


@locked_mutation
def approve_plan(root, base_revision, approver):
    bounded_string(approver, 'Approver', 200)
    normalized = approver.strip().lower().replace('-', '_').replace(' ', '_')
    if normalized in {'kimi', 'kimi_cli', 'kimi_code', 'claude', 'claude_code', 'codex', 'agent'}:
        raise PlanningError('Approval requires an identified human')
    plan = stored_plan(root)
    require_base_revision(plan, base_revision)
    plan['approval'] = {
        'approver': approver, 'decision': 'approved',
        'revision': plan['revision'], 'decidedAt': utc_now(),
    }
    plan['updatedAt'] = utc_now()
    return write_plan(root, plan)


def preview_from_plan(plan):
    by_key = {item['key']: item for item in plan['items']}
    ordered = []
    visited = set()
    active = set()

    def visit(key):
        if key in active:
            raise PlanningError('Plan dependency relationships contain a cycle')
        if key in visited:
            return
        active.add(key)
        item = by_key[key]
        blockers = list(item['dependsOn']) + ([item['parent']] if item['parent'] else [])
        for blocker in blockers:
            visit(blocker)
        active.remove(key)
        visited.add(key)
        ordered.append(item)

    for key in sorted(by_key):
        visit(key)
    operations = [{
        'action': 'create-milestone', 'key': milestone['key'], 'title': milestone['title'],
        'description': milestone['description'], 'dueOn': milestone['dueOn'], 'state': milestone['state'],
    } for milestone in sorted(plan['milestones'], key=lambda milestone: milestone['key'])]
    operations.extend({
        'action': 'create-issue', 'key': item['key'], 'title': item['title'],
        'description': item['description'], 'kind': item['kind'], 'priority': item['priority'],
        'milestone': item['milestone'],
    } for item in ordered)
    for item in ordered:
        if item['parent']:
            operations.append({'action': 'set-parent', 'key': item['key'], 'parent': item['parent']})
        for dependency in item['dependsOn']:
            operations.append({'action': 'set-blocked-by', 'key': item['key'], 'blockedBy': dependency})
    return {
        'schema': 1, 'revision': plan['revision'], 'approvalStatus': plan['approvalStatus'],
        'operations': operations, 'publication': 'not-attempted',
    }


def preview_plan(root):
    return preview_from_plan(load_plan(root))
