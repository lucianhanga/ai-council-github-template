import hashlib
import os
import pathlib
import re
import threading

from tools.council_automation import (
    AutomationError, AutomationUncertain, launch_internal, run_command,
)
from tools.council_bootstrap import (
    BootstrapError, BootstrapUncertain, approve_architecture, bootstrap_lock,
    generate_plan, git, load_state, run_inception,
)
from tools.council_jobs import get_job, submit_job, transition_job
from tools.council_workflow import safe_path


ACTION_FIELDS = {
    'run': {'name', 'description'},
    'resume': set(),
    'reconcile': set(),
    'approve': {'reviewId', 'approver', 'rationale', 'approveVision'},
}
RECOVERY_FIELDS = {'recoveryJobId', 'recoveryKey', 'recoveryEvidence'}


def public_evidence(payload):
    evidence = dict(payload)
    for key, value in list(evidence.items()):
        if value is None:
            evidence.pop(key)
        elif isinstance(value, bool):
            evidence[key] = 'true' if value else 'false'
        elif isinstance(value, int):
            evidence[key] = str(value)
    for field in ('description', 'rationale', 'body'):
        value = evidence.pop(field, None)
        if value is not None:
            evidence[f'{field}Hash'] = hashlib.sha256(value.encode()).hexdigest()
    return evidence


def prepare_bootstrap_worktree(root, name=None):
    root = pathlib.Path(root).resolve()
    if name is not None:
        slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
        if not slug:
            raise BootstrapError('Application name must contain a letter or digit')
        if git(root, 'branch', '--show-current') == 'main':
            worktree = safe_path(root, f'.cao/worktrees/bootstrap-{slug}')
            if not worktree.exists():
                git(root, 'worktree', 'add', '-b', f'bootstrap/{slug}', str(worktree), 'HEAD')
            elif git(worktree, 'branch', '--show-current') != f'bootstrap/{slug}' or git(worktree, 'status', '--porcelain'):
                raise BootstrapError('Existing bootstrap worktree is not clean and exact')
            return worktree
        return root
    state = load_state(root)
    return safe_path(root, state['worktree']) if state['worktree'] else root


def finalize_bootstrap_error(root, error, uncertain):
    from tools.council_bootstrap import write_state
    try:
        state = load_state(root)
        state['status'] = 'uncertain' if uncertain else 'failed'
        state['error'] = str(error)[:500]
        write_state(root, state)
    except (BootstrapError, OSError, ValueError):
        pass


def execute_bootstrap_job(root, job_id, action, evidence, lease):
    root = pathlib.Path(root).resolve()
    previous_environment = {
        key: os.environ.get(key)
        for key in ('COUNCIL_BOOTSTRAP_COORDINATION_ROOT', 'COUNCIL_BOOTSTRAP_WORKTREE')
    }
    try:
        transition_job(root, job_id, 'running', 'preparing', lease=lease)
        name = evidence.get('name')
        worktree = prepare_bootstrap_worktree(root, name)
        relative = worktree.relative_to(root).as_posix()
        os.environ['COUNCIL_BOOTSTRAP_COORDINATION_ROOT'] = str(root)
        os.environ['COUNCIL_BOOTSTRAP_WORKTREE'] = '' if relative == '.' else relative
        with bootstrap_lock(root):
            if action == 'approve':
                approve_architecture(
                    worktree, evidence['reviewId'], evidence['approver'], evidence['rationale'],
                    evidence.get('approveVision') is True,
                )
                result = generate_plan(worktree)
            else:
                result = run_inception(
                    worktree, name, evidence.get('description'), reconcile=action == 'reconcile',
                )
        patch = {'reviewId': result['reviewId']} if result.get('reviewId') else {}
        transition_job(
            root, job_id,
            'waiting-approval' if result['stage'] == 'awaiting-approval' else 'completed',
            result['stage'], evidence_patch=patch, lease=lease,
        )
    except BootstrapUncertain as error:
        finalize_bootstrap_error(root, error, True)
        transition_job(root, job_id, 'uncertain', 'uncertain', evidence_patch={'session': error.session}, error=str(error)[:500], lease=lease)
    except (BootstrapError, OSError, ValueError) as error:
        finalize_bootstrap_error(root, error, False)
        transition_job(root, job_id, 'failed', 'failed', error=str(error)[:500], lease=lease)
    finally:
        for key, value in previous_environment.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def submit_bootstrap(root, action, payload, idempotency_key):
    if action not in ACTION_FIELDS or not isinstance(payload, dict):
        raise BootstrapError('Bootstrap lifecycle action is invalid')
    if set(payload) - (ACTION_FIELDS[action] | RECOVERY_FIELDS):
        raise BootstrapError('Bootstrap lifecycle payload contains unknown fields')
    for field in ACTION_FIELDS[action] - {'approveVision'}:
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            raise BootstrapError(f'{field} is required')
    if 'approveVision' in payload and not isinstance(payload['approveVision'], bool):
        raise BootstrapError('approveVision must be a boolean')
    recovery = {key: payload.get(key) for key in RECOVERY_FIELDS if key in payload}
    if recovery and (not recovery.get('recoveryJobId') or not recovery.get('recoveryKey')):
        raise BootstrapError('Exact recovery job and idempotency key are required')
    if 'recoveryEvidence' in recovery and action not in ('resume', 'reconcile'):
        raise BootstrapError('Stored recovery evidence is only valid for bootstrap resume or reconcile')
    if action in ('resume', 'reconcile') and recovery and 'recoveryEvidence' not in recovery:
        raise BootstrapError('Exact original request evidence is required for recovery')
    if 'recoveryEvidence' in recovery and not isinstance(recovery['recoveryEvidence'], dict):
        raise BootstrapError('Recovery evidence must be an object')
    worker_payload = {key: value for key, value in payload.items() if key not in RECOVERY_FIELDS}
    evidence = public_evidence(worker_payload)
    job_type = f'bootstrap-{action}'
    if 'recoveryEvidence' in recovery:
        original = get_job(root, recovery['recoveryJobId'])
        if original['worker'] != 'dashboard' or not original['type'].startswith('bootstrap-'):
            raise BootstrapError('Recovery job is not dashboard bootstrap work')
        evidence = recovery['recoveryEvidence']
        job_type = original['type']
    record = submit_job(
        root, job_type, evidence, recovery.get('recoveryKey', idempotency_key),
        recover_job_id=recovery.get('recoveryJobId'),
    )
    if record.worker_lease:
        threading.Thread(
            target=execute_bootstrap_job,
            args=(root, record['jobId'], action, worker_payload, record.worker_lease),
            daemon=True,
        ).start()
    return record


def direct_launch(root, arguments):
    prepared = {
        'state': 'prepared',
        'role': arguments[arguments.index('--role') + 1],
        'issue': arguments[arguments.index('--issue') + 1],
        'change': arguments[arguments.index('--change') + 1],
        'key': arguments[arguments.index('--key') + 1],
        'title': arguments[arguments.index('--title') + 1],
        'worktree': arguments[arguments.index('--worktree') + 1],
        'revision': arguments[arguments.index('--revision') + 1],
        'branch': arguments[arguments.index('--branch') + 1],
        'baseRevision': arguments[arguments.index('--base-revision') + 1],
    }
    session = arguments[arguments.index('--session') + 1] if '--session' in arguments else None
    return launch_internal(root, prepared, session=session, reconcile='--reconcile' in arguments)


def execute_automation_job(root, job_id, command, payload, lease):
    try:
        transition_job(root, job_id, 'running', 'launching', lease=lease)
        result = run_command(
            command, payload['issue'], root, payload.get('change'),
            host_runner=direct_launch,
            session=payload.get('session'), reconcile=payload.get('reconcile', False),
        )
        patch = {}
        if result.get('runId'):
            patch['runId'] = result['runId']
        if result.get('session'):
            patch['session'] = result['session']
        transition_job(root, job_id, 'completed', result['state'], evidence_patch=patch, lease=lease)
    except AutomationUncertain as error:
        transition_job(root, job_id, 'uncertain', 'uncertain', evidence_patch={'session': error.session}, error=str(error)[:500], lease=lease)
    except (AutomationError, OSError, ValueError) as error:
        transition_job(root, job_id, 'failed', 'failed', error=str(error)[:500], lease=lease)


def submit_automation(root, command, payload, idempotency_key):
    if command not in ('implement', 'review') or not isinstance(payload, dict):
        raise AutomationError('Automation lifecycle action is invalid')
    if set(payload) - {'issue', 'change', 'session', 'reconcile', 'recoveryJobId', 'recoveryKey'}:
        raise AutomationError('Automation lifecycle payload contains unknown fields')
    if not isinstance(payload.get('issue'), str) or not payload['issue'].strip():
        raise AutomationError('issue is required')
    for field in ('change', 'session'):
        if field in payload and not isinstance(payload[field], str):
            raise AutomationError(f'{field} must be a string')
    if 'reconcile' in payload and not isinstance(payload['reconcile'], bool):
        raise AutomationError('reconcile must be a boolean')
    if ('recoveryJobId' in payload or 'recoveryKey' in payload) and not all(
        isinstance(payload.get(key), str) and payload[key] for key in ('recoveryJobId', 'recoveryKey')
    ):
        raise AutomationError('Exact recovery job and idempotency key are required')
    worker_payload = {key: value for key, value in payload.items() if key not in ('recoveryJobId', 'recoveryKey')}
    request_payload = dict(worker_payload)
    if payload.get('recoveryJobId'):
        original = get_job(root, payload['recoveryJobId'])
        session = original['evidence'].get('session')
        if original['worker'] != 'dashboard' or original['type'] != command or not session:
            raise AutomationError('Uncertain automation recovery requires its exact original session')
        worker_payload = dict(worker_payload, session=session, reconcile=True)
    record = submit_job(
        root, command, public_evidence(request_payload), payload.get('recoveryKey', idempotency_key),
        recover_job_id=payload.get('recoveryJobId'),
    )
    if record.worker_lease:
        threading.Thread(
            target=execute_automation_job,
            args=(root, record['jobId'], command, worker_payload, record.worker_lease),
            daemon=True,
        ).start()
    return record
