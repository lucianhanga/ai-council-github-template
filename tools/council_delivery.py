import copy
import json
import pathlib
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


CATEGORIES = ('todo', 'inProgress', 'review', 'blocked', 'done')
EXCLUSIONS = (
    'pullRequest', 'draft', 'archived', 'redacted',
    'parent', 'excludedLabel', 'otherRepository',
)


def bounded_errors(values):
    errors = []
    for value in values or []:
        if isinstance(value, dict):
            value = value.get('message', 'Unknown upstream error')
        if not isinstance(value, str):
            value = str(value)
        value = re.sub(r'Bearer\s+[^\s]+', 'Bearer [REDACTED]', value, flags=re.I)
        value = re.sub(r'(?i)(access_token|token|ticket|message)=([^\s&]+)', r'\1=[REDACTED]', value)
        errors.append(value.replace('\n', ' ')[:200])
        if len(errors) == 8:
            break
    return errors


def valid_github_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = re.match(r'^https://github\.com/([A-Za-z0-9_.-]+)/([^?#]+)', value)
        return value if parsed and not any(char.isspace() for char in value) else None
    except (TypeError, ValueError):
        return None


def load_delivery_config(root):
    path = pathlib.Path(root) / '.ai/council/project.json'
    if not path.is_file():
        return None
    try:
        project = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f'Cannot read project configuration: {error}')
    if not isinstance(project, dict):
        raise ValueError('Project configuration must be an object')
    delivery = project.get('delivery')
    if delivery is None:
        return None
    if not isinstance(delivery, dict):
        raise ValueError('delivery configuration must be an object')
    return delivery


def validate_delivery_config(config, live_schema=None):
    errors = []
    if not isinstance(config, dict):
        return ['delivery configuration must be an object']
    if config.get('version') != 1:
        errors.append('delivery version must be 1')
    repository = config.get('repository')
    if not isinstance(repository, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        errors.append('repository must use owner/name')
    project = config.get('project')
    if not isinstance(project, dict):
        errors.append('project must be an object')
        project = {}
    if project.get('ownerType') not in ('user', 'organization'):
        errors.append('project ownerType must be user or organization')
    for key in ('owner', 'id'):
        if not isinstance(project.get(key), str) or not project.get(key):
            errors.append(f'project {key} must be a nonempty string')
    if type(project.get('number')) is not int or project.get('number', 0) < 1:
        errors.append('project number must be a positive integer')
    fields = config.get('fields')
    status = fields.get('status') if isinstance(fields, dict) else None
    if not isinstance(status, dict) or not isinstance(status.get('id'), str) or not status.get('id'):
        errors.append('fields.status.id is required')
        status = {}
    categories = status.get('categories')
    if not isinstance(categories, dict):
        errors.append('status categories must be an object')
        categories = {}
    configured_options = set()
    for category in CATEGORIES:
        values = categories.get(category)
        if not isinstance(values, list) or any(not isinstance(value, str) or not value for value in values):
            errors.append(f'status category {category} must be an array of option IDs')
            continue
        configured_options.update(values)
    if not categories.get('done'):
        errors.append('at least one Done option ID is required')
    for name in ('iteration', 'priority', 'estimate'):
        value = fields.get(name) if isinstance(fields, dict) else None
        if value is not None and (not isinstance(value, dict) or not isinstance(value.get('id'), str) or not value.get('id')):
            errors.append(f'fields.{name} must be null or contain an ID')
    selected = config.get('selectedIterationId')
    if selected is not None and not isinstance(selected, str):
        errors.append('selectedIterationId must be null or a string')
    eligibility = config.get('eligibility')
    if not isinstance(eligibility, dict):
        errors.append('eligibility must be an object')
        eligibility = {}
    for name in ('includePullRequests', 'includeDrafts', 'excludeParents'):
        if type(eligibility.get(name)) is not bool:
            errors.append(f'eligibility {name} must be boolean')
    labels = eligibility.get('excludeLabels')
    if not isinstance(labels, list) or any(not isinstance(label, str) for label in labels):
        errors.append('excludeLabels must be an array of strings')
    calendar = config.get('calendar')
    if not isinstance(calendar, dict):
        errors.append('calendar must be an object')
        calendar = {}
    try:
        ZoneInfo(calendar.get('timezone', ''))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        errors.append('calendar timezone is invalid')
    workdays = calendar.get('workdays')
    if not isinstance(workdays, list) or not workdays or any(type(day) is not int or day < 0 or day > 6 for day in workdays):
        errors.append('calendar workdays must contain integers 0–6')
    holidays = calendar.get('holidays')
    if not isinstance(holidays, list):
        errors.append('calendar holidays must be an array')
    else:
        for holiday in holidays:
            try:
                datetime.strptime(holiday, '%Y-%m-%d')
            except (TypeError, ValueError):
                errors.append(f'invalid holiday: {holiday}')
    refresh = config.get('refresh')
    if not isinstance(refresh, dict):
        errors.append('refresh must be an object')
        refresh = {}
    for name, maximum in (('staleAfterSeconds', 86400), ('maxItems', 2000)):
        value = refresh.get(name)
        if type(value) is not int or value < 1 or value > maximum:
            errors.append(f'refresh {name} must be between 1 and {maximum}')
    if live_schema is not None:
        live_fields = {field.get('id'): field for field in live_schema.get('fields', []) if isinstance(field, dict)}
        configured_fields = [status.get('id')]
        configured_fields.extend(
            fields.get(name, {}).get('id')
            for name in ('iteration', 'priority', 'estimate')
            if fields.get(name) is not None
        )
        for field_id in configured_fields:
            if field_id not in live_fields:
                errors.append(f'Configured field is missing upstream: {field_id}')
        live_status = live_fields.get(status.get('id'), {})
        live_options = {option.get('id') for option in live_status.get('options', []) if isinstance(option, dict)}
        for option in configured_options - live_options:
            errors.append(f'Configured status option is missing upstream: {option}')
    return bounded_errors(errors)


def normalize_project(payload, config, observed_at):
    if not isinstance(payload, dict) or not isinstance(payload.get('items'), list):
        raise ValueError('GitHub project payload must contain an items array')
    project = payload.get('project')
    if not isinstance(project, dict):
        raise ValueError('GitHub project payload must contain project metadata')
    if len(payload['items']) > config['refresh']['maxItems']:
        raise ValueError('GitHub project exceeds maxItems')
    seen = set()
    items = []
    coverage = {
        'rawItems': len(payload['items']),
        'eligible': 0,
        'excluded': {name: 0 for name in EXCLUSIONS},
        'unmapped': 0,
        'missingEstimates': 0,
    }
    option_categories = {
        option: category
        for category in CATEGORIES
        for option in config['fields']['status']['categories'][category]
    }
    for raw in payload['items']:
        if not isinstance(raw, dict) or not isinstance(raw.get('id'), str) or not raw['id']:
            raise ValueError('Every project item must have a stable ID')
        if raw['id'] in seen:
            raise ValueError(f'Duplicate project item ID: {raw["id"]}')
        seen.add(raw['id'])
        item_type = raw.get('type')
        content = raw.get('content')
        exclusion = None
        if item_type == 'PULL_REQUEST' and not config['eligibility']['includePullRequests']:
            exclusion = 'pullRequest'
        elif item_type == 'DRAFT_ISSUE' and not config['eligibility']['includeDrafts']:
            exclusion = 'draft'
        elif raw.get('isArchived'):
            exclusion = 'archived'
        elif item_type == 'REDACTED' or not isinstance(content, dict):
            exclusion = 'redacted'
        elif raw.get('hasSubIssues') and config['eligibility']['excludeParents']:
            exclusion = 'parent'
        elif set(raw.get('labels', [])) & set(config['eligibility']['excludeLabels']):
            exclusion = 'excludedLabel'
        elif content.get('repository') != config['repository']:
            exclusion = 'otherRepository'
        if exclusion:
            coverage['excluded'][exclusion] += 1
            continue
        raw_fields = raw.get('fields') or {}
        status = raw_fields.get('status') or {}
        status_id = status.get('optionId')
        category = option_categories.get(status_id)
        if category is None:
            coverage['unmapped'] += 1
        iteration = raw_fields.get('iteration') or {}
        iteration_enabled = config['fields'].get('iteration') is not None
        priority = raw_fields.get('priority') or {}
        estimate = raw_fields.get('estimate')
        if estimate is not None and (type(estimate) not in (int, float)):
            estimate = None
        if config['fields'].get('estimate') and estimate is None:
            coverage['missingEstimates'] += 1
        blocked_by = []
        for dependency in raw.get('blockedBy') or []:
            if isinstance(dependency, dict):
                blocked_by.append({
                    'number': dependency.get('number'),
                    'url': valid_github_url(dependency.get('url')),
                    'state': dependency.get('state'),
                })
        items.append({
            'itemId': raw['id'],
            'number': content.get('number'),
            'title': str(content.get('title') or 'Untitled'),
            'url': valid_github_url(content.get('url')),
            'repository': content.get('repository'),
            'status': category,
            'statusId': status_id,
            'statusName': status.get('name'),
            'iterationId': iteration.get('id') if iteration_enabled else None,
            'priority': priority.get('name'),
            'estimate': estimate,
            'parentUrl': valid_github_url((content.get('parent') or {}).get('url')),
            'blockedBy': blocked_by,
            'hasSubIssues': bool(raw.get('hasSubIssues')),
            'issueState': content.get('state'),
            'stateReason': content.get('stateReason'),
            'excluded': False,
            'exclusionReason': None,
        })
    coverage['eligible'] = len(items)
    errors = bounded_errors(payload.get('errors', []))
    iterations = []
    for iteration in (payload.get('iterations') or []) if config['fields'].get('iteration') else []:
        if isinstance(iteration, dict):
            iterations.append({
                'id': iteration.get('id'),
                'title': iteration.get('title'),
                'startDate': iteration.get('startDate'),
                'duration': iteration.get('duration'),
            })
    return {
        'schema': 1,
        'project': {
            'id': project.get('id'),
            'number': project.get('number'),
            'title': project.get('title'),
            'url': valid_github_url(project.get('url')),
            'ownerType': project.get('ownerType'),
            'owner': project.get('owner'),
        },
        'repository': config['repository'],
        'observedAt': observed_at,
        'complete': not errors and payload.get('complete', True) is True,
        'items': items,
        'iterations': iterations,
        'coverage': coverage,
        'errors': errors,
    }


def parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def workdays_between(start, end, config):
    days = 0
    current = start
    holidays = set(config['calendar']['holidays'])
    while current < end:
        if current.weekday() in config['calendar']['workdays'] and current.isoformat() not in holidays:
            days += 1
        current = current.fromordinal(current.toordinal() + 1)
    return days


def derive_delivery(snapshot, attempt, config, now):
    base = {
        'schema': 1,
        'source': {'kind': 'github', 'syncMode': 'host'},
        'observedAt': snapshot.get('observedAt') if snapshot else None,
        'project': snapshot.get('project') if snapshot else None,
        'complete': bool(snapshot and snapshot.get('complete')),
        'errors': [],
    }
    if config is None:
        return {**base, 'freshness': 'unconfigured', 'iteration': None}
    config_errors = validate_delivery_config(config)
    if config_errors:
        return {**base, 'complete': False, 'freshness': 'config-invalid', 'iteration': None, 'errors': config_errors}
    if not snapshot or not snapshot.get('complete'):
        errors = bounded_errors((attempt or {}).get('errors', []))
        attempt_state = (attempt or {}).get('state')
        freshness = attempt_state if attempt_state in ('config-invalid', 'syncing', 'partial', 'rate-limited', 'auth-error', 'error') else 'error'
        return {
            **base,
            'freshness': freshness,
            'iteration': None,
            'errors': errors or ['No complete delivery snapshot is available'],
        }
    if snapshot.get('project', {}).get('id') != config['project']['id'] or snapshot.get('repository') != config['repository']:
        return {
            **base,
            'complete': False,
            'freshness': 'config-invalid',
            'iteration': None,
            'errors': ['Snapshot project or repository does not match current configuration'],
        }
    iterations = snapshot.get('iterations', [])
    selected_id = config.get('selectedIterationId')
    zone = ZoneInfo(config['calendar']['timezone'])
    today = now.astimezone(zone).date()
    if selected_id:
        selected = [iteration for iteration in iterations if iteration.get('id') == selected_id]
        if not selected:
            return {**base, 'complete': False, 'freshness': 'config-invalid', 'iteration': None, 'errors': ['Selected iteration is missing']}
    else:
        selected = []
        for iteration in iterations:
            try:
                start = datetime.strptime(iteration['startDate'], '%Y-%m-%d').date()
                duration = iteration['duration']
                if type(duration) is not int or duration < 1:
                    continue
                end = start.fromordinal(start.toordinal() + duration)
                if start <= today < end:
                    selected.append(iteration)
            except (TypeError, ValueError, KeyError):
                continue
        if len(selected) > 1:
            return {**base, 'complete': False, 'freshness': 'config-invalid', 'iteration': None, 'errors': ['Multiple current iterations are ambiguous']}
    selected_iteration = selected[0] if selected else None
    selected_id = selected_iteration.get('id') if selected_iteration else None
    if selected_iteration:
        start = datetime.strptime(selected_iteration['startDate'], '%Y-%m-%d').date()
        end = start.fromordinal(start.toordinal() + selected_iteration['duration'])
        iteration_model = {
            **selected_iteration,
            'endDate': end.isoformat(),
            'daysRemaining': max(0, (end - today).days),
            'workdaysRemaining': workdays_between(today, end, config) if today < end else 0,
        }
    else:
        start = end = None
        iteration_model = None
    categories = config['fields']['status']['categories']
    option_categories = {option: category for category in CATEGORIES for option in categories[category]}
    items = []
    for original in snapshot.get('items', []):
        item = copy.deepcopy(original)
        item['status'] = option_categories.get(item.get('statusId'))
        iteration_id = item.get('iterationId')
        if selected_id and iteration_id == selected_id:
            item['group'] = 'sprint'
        elif iteration_id is None:
            item['group'] = 'unscheduled'
        else:
            item_iteration = next((iteration for iteration in iterations if iteration.get('id') == iteration_id), None)
            if item_iteration and item_iteration.get('startDate'):
                try:
                    item_start = datetime.strptime(item_iteration['startDate'], '%Y-%m-%d').date()
                    item_duration = item_iteration['duration']
                    if type(item_duration) is not int or item_duration < 1:
                        raise ValueError('Invalid iteration duration')
                    if start:
                        item['group'] = 'carryOver' if item_start < start else 'future'
                    else:
                        item['group'] = 'future' if item_start > today else 'carryOver'
                except (TypeError, ValueError):
                    item['group'] = 'unscheduled'
            else:
                item['group'] = 'unscheduled'
        items.append(item)
    current_items = [
        item for item in items
        if (item.get('iterationId') == selected_id if selected_id else item.get('iterationId') is None)
    ]
    counts = {'total': len(current_items)}
    for category in (*CATEGORIES, 'unmapped'):
        counts[category] = sum(
            item['status'] == category if category != 'unmapped' else item['status'] is None
            for item in current_items
        )
    attention = []
    for item in current_items:
        if item['status'] == 'blocked':
            attention.append({'kind': 'blocked', 'number': item['number'], 'url': item['url']})
        if any(dependency.get('state') != 'CLOSED' for dependency in item.get('blockedBy', [])):
            attention.append({'kind': 'dependency-blocked', 'number': item['number'], 'url': item['url']})
        if item['status'] is None:
            attention.append({'kind': 'unmapped', 'number': item['number'], 'url': item['url']})
        if item.get('issueState') == 'CLOSED' and item['status'] != 'done':
            attention.append({'kind': 'closed-not-done', 'number': item['number'], 'url': item['url']})
    observed = parse_time(snapshot.get('observedAt'))
    age = max(0, (now.astimezone(timezone.utc) - observed).total_seconds()) if observed else None
    attempt_state = (attempt or {}).get('state')
    if attempt_state in ('auth-error', 'rate-limited', 'partial', 'syncing', 'config-invalid'):
        freshness = attempt_state
    elif attempt_state == 'error' or age is None or age > config['refresh']['staleAfterSeconds']:
        freshness = 'stale'
    else:
        freshness = 'fresh'
    errors = bounded_errors([*snapshot.get('errors', []), *(attempt or {}).get('errors', [])])
    coverage = copy.deepcopy(snapshot.get('coverage', {}))
    coverage['unmapped'] = sum(item['status'] is None for item in items)
    return {
        **base,
        'freshness': freshness,
        'iteration': iteration_model,
        'counts': counts,
        'items': items,
        'coverage': coverage,
        'attention': attention,
        'errors': errors,
    }
