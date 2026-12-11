let tokenProvider = () => '';
let currentModel = {schema: 1, jobs: []};
let currentPlanModel = null;
let currentNext = null;
let verifiedPrKey = '';
let jobsSignature = '';
let submitting = false;
let prCheckInFlight = false;
let prCheckGeneration = 0;
const pendingHostJobs = new Map();
const jobCards = new Map();

function byId(id) {
  return document.getElementById(id);
}

function idempotencyKey() {
  return globalThis.crypto?.randomUUID?.() || `job-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function setStatus(message, action = '') {
  const target = action === 'publish' || action.startsWith('pr-')
    ? 'publication-status'
    : action === 'implement' || action === 'review' ? 'automation-action-status' : 'lifecycle-action-status';
  byId(target).textContent = message;
}

function prEvidenceKey(form = byId('pr-form')) {
  return [form.elements.runId.value.trim(), form.elements.number.value, form.elements.branch.value.trim(), form.elements.base.value.trim(), form.elements.headSha.value.trim()].join(':');
}

function setPrActionConstraints(action) {
  const form = byId('pr-form');
  const merge = action === 'pr-merge';
  form.elements.title.required = !merge;
  form.elements.number.required = merge;
  form.elements.headSha.required = merge;
  form.elements.runId.required = true;
}

function updateAutomationControls() {
  const active = currentModel.jobs.some((job) => ['accepted', 'running', 'waiting-approval'].includes(job.status));
  byId('automation-form').querySelector('[value="implement"]').disabled = submitting || active || !currentNext;
  byId('automation-form').querySelector('[value="review"]').disabled = submitting || active || !currentNext?.reviewEligible;
}

function setSubmitting(value) {
  submitting = value;
  if (value) {
    for (const button of document.querySelectorAll('#lifecycle-controls button, #automation-form button, #publish-plan-button, #pr-form button')) {
      button.disabled = true;
    }
    return;
  }
  for (const button of document.querySelectorAll('#lifecycle-controls button')) button.disabled = false;
  updateAutomationControls();
  renderHostControls(currentPlanModel);
  byId('pr-form').querySelector('[value="pr-create"]').disabled = false;
  byId('pr-form').querySelector('[value="pr-merge"]').disabled = verifiedPrKey !== prEvidenceKey();
}

function uncertainRecovery(action, endpoint) {
  const expected = endpoint === '/api/lifecycle/host' ? `host-${action}` : endpoint === '/api/lifecycle/automation' ? action : `bootstrap-${action}`;
  return [...currentModel.jobs]
    .filter((job) => job.status === 'uncertain' && (endpoint === '/api/lifecycle/jobs' && ['resume', 'reconcile'].includes(action)
      ? job.type.startsWith('bootstrap-') && job.worker === 'dashboard'
      : job.type === expected))
    .sort((left, right) => right.updatedAt.localeCompare(left.updatedAt))[0] || null;
}

async function submit(action, payload, key, endpoint = '/api/lifecycle/jobs') {
  if (submitting) return;
  const recovery = uncertainRecovery(action, endpoint);
  if (recovery) {
    key = recovery.idempotencyKey;
    payload = {...payload, recoveryJobId: recovery.jobId, recoveryKey: recovery.idempotencyKey};
    if (endpoint === '/api/lifecycle/jobs' && ['resume', 'reconcile'].includes(action)) {
      payload.recoveryEvidence = recovery.requestEvidence;
    }
  }
  setSubmitting(true);
  setStatus('Submitting lifecycle action…', action);
  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Council-Token': tokenProvider()},
      body: JSON.stringify(endpoint === '/api/lifecycle/jobs'
        ? {action, payload, idempotencyKey: key}
        : {...payload, action, idempotencyKey: key}),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = result.details?.join('; ') || result.error || `Request failed (${response.status})`;
      throw new Error(detail);
    }
    if (endpoint === '/api/lifecycle/host') {
      if (typeof result.jobId !== 'string' || !result.jobId) throw new Error('Host job identity is missing');
      pendingHostJobs.set(action, result.jobId);
      if (action === 'pr-create') byId('pr-form').dataset.dirty = 'false';
    }
    const kind = result.type || action;
    const state = result.status || result.state || 'accepted';
    const identity = result.jobId || result.number || '';
    setStatus(`Accepted: ${kind} · ${state}${identity ? ` · ${identity}` : ''}`, action);
    if (action === 'run') byId('bootstrap-run-form').reset();
    return result;
  } catch (error) {
    setStatus(`Not accepted: ${error.message}. Your input is preserved.`, action);
    return null;
  } finally {
    setSubmitting(false);
  }
}

async function waitForLifecycleJob(jobId) {
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const response = await fetch('/api/lifecycle/jobs');
    const model = await response.json().catch(() => ({}));
    if (!response.ok || !Array.isArray(model.jobs)) throw new Error(model.error || 'Lifecycle job state is unavailable');
    const job = model.jobs.find((item) => item.jobId === jobId);
    if (job?.status === 'completed') return job;
    if (job?.status === 'failed' || job?.status === 'uncertain') throw new Error(job.error || `Host job ${job.status}`);
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error('Host job outcome remains uncertain; inspect the lifecycle job before retrying');
}

function restoreHostEvidence() {
  if (pendingHostJobs.size) return;
  const form = byId('pr-form');
  const latestCreate = [...currentModel.jobs]
    .filter((job) => job.type === 'host-pr-create' && job.status === 'completed')
    .sort((left, right) => right.updatedAt.localeCompare(left.updatedAt))[0];
  if (latestCreate && form.dataset.dirty !== 'true' && !form.elements.number.value && !form.elements.headSha.value) {
    const evidence = latestCreate.evidence || {};
    const request = latestCreate.requestEvidence || {};
    form.elements.branch.value = request.branch || '';
    form.elements.base.value = request.base || 'main';
    form.elements.number.value = evidence.number || '';
    form.elements.headSha.value = evidence.headSha || '';
    form.elements.runId.value = evidence.runId || request.runId || '';
    setStatus(`PR #${evidence.number || ''} · ${evidence.state || 'OPEN'}`, 'pr-create');
    void checkPrEvidence();
  }
  const latestPublication = [...currentModel.jobs]
    .filter((job) => job.type === 'host-publish' && job.status === 'completed')
    .sort((left, right) => right.updatedAt.localeCompare(left.updatedAt))[0];
  if (latestPublication && !byId('publication-status').textContent) {
    setStatus('Publication completed for the approved revision.', 'publish');
  }
}

function updatePendingHostJobs() {
  for (const [action, jobId] of pendingHostJobs) {
    const job = currentModel.jobs.find((item) => item.jobId === jobId);
    if (!job || !['completed', 'failed', 'uncertain'].includes(job.status)) continue;
    pendingHostJobs.delete(action);
    if (job.status !== 'completed') {
      setStatus(`${action} · ${job.status}: ${job.error || 'Inspect the lifecycle job before retrying'}`, action);
      continue;
    }
    const evidence = job.evidence || {};
    if (action === 'publish') setStatus('Publication completed for the approved revision.', action);
    if (action === 'pr-merge') setStatus(`PR #${evidence.number || ''} · MERGED`, action);
    if (action === 'pr-create') {
      setStatus(`PR #${evidence.number || ''} · ${evidence.state || 'OPEN'}`, action);
      const form = byId('pr-form');
      if (form.dataset.dirty !== 'true' && /^\d+$/.test(evidence.number || '') && /^[a-f0-9]{40}$/.test(evidence.headSha || '')) {
        form.elements.number.value = evidence.number;
        form.elements.headSha.value = evidence.headSha;
        form.elements.runId.value = evidence.runId || job.requestEvidence?.runId || '';
        void checkPrEvidence();
      }
    }
  }
}

async function checkPrEvidence() {
  const generation = ++prCheckGeneration;
  const form = byId('pr-form');
  const number = Number(form.elements.number.value);
  const headSha = form.elements.headSha.value.trim();
  const merge = form.querySelector('[value="pr-merge"]');
  const evidenceKey = prEvidenceKey(form);
  verifiedPrKey = '';
  merge.disabled = true;
  if (!Number.isInteger(number) || number < 1 || !/^[a-f0-9]{40}$/.test(headSha) || !/^[a-f0-9]{64}$/.test(form.elements.runId.value.trim())) {
    byId('pr-check-status').textContent = 'Merge requires exact run, head SHA, and green required checks.';
    return;
  }
  if (prCheckInFlight) {
    byId('pr-check-status').textContent = 'Waiting to check the latest PR evidence…';
    return;
  }
  prCheckInFlight = true;
  byId('pr-check-status').textContent = 'Checking required checks…';
  const recovery = uncertainRecovery('pr-checks', '/api/lifecycle/host');
  try {
    const response = await fetch('/api/lifecycle/host', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Council-Token': tokenProvider()},
      body: JSON.stringify({
        action: 'pr-checks', runId: form.elements.runId.value.trim(), number, head: form.elements.branch.value.trim(), base: form.elements.base.value.trim(), headSha,
        idempotencyKey: recovery?.idempotencyKey || idempotencyKey(),
        ...(recovery ? {recoveryJobId: recovery.jobId, recoveryKey: recovery.idempotencyKey} : {}),
      }),
    });
    const accepted = await response.json().catch(() => ({}));
    if (!response.ok || typeof accepted.jobId !== 'string') throw new Error(accepted.error || 'PR check job was not accepted');
    const job = await waitForLifecycleJob(accepted.jobId);
    const result = job.evidence || {};
    if (result.state !== 'green' || result.headSha !== headSha) throw new Error('Required checks are not green for the exact head');
    if (generation !== prCheckGeneration || evidenceKey !== prEvidenceKey(form)) return;
    verifiedPrKey = evidenceKey;
    merge.disabled = submitting;
    byId('pr-check-status').textContent = `Required checks are green for ${result.headSha}.`;
  } catch (error) {
    if (generation === prCheckGeneration) byId('pr-check-status').textContent = `Merge unavailable: ${error.message}`;
  } finally {
    prCheckInFlight = false;
    if (generation !== prCheckGeneration) void checkPrEvidence();
  }
}

export function initLifecycle(provider) {
  tokenProvider = provider;
  byId('bootstrap-run-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    void submit('run', {
      name: form.elements.name.value.trim(),
      description: form.elements.description.value.trim(),
    }, idempotencyKey());
  });
  byId('bootstrap-resume-button').addEventListener('click', () => {
    void submit('resume', {}, idempotencyKey());
  });
  byId('bootstrap-reconcile-button').addEventListener('click', () => {
    void submit('reconcile', {}, idempotencyKey());
  });
  byId('bootstrap-approve-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    void submit('approve', {
      reviewId: form.dataset.reviewId,
      approver: form.elements.approver.value.trim(),
      rationale: form.elements.rationale.value.trim(),
      approveVision: form.elements.approveVision.checked,
    }, idempotencyKey());
  });
  byId('publish-plan-button').addEventListener('click', () => {
    const revision = currentPlanModel?.revision;
    if (!revision) return;
    void submit('publish', {revision}, idempotencyKey(), '/api/lifecycle/host');
  });
  for (const button of byId('pr-form').querySelectorAll('button[type="submit"]')) {
    button.addEventListener('click', () => setPrActionConstraints(button.value));
  }
  byId('pr-form').addEventListener('input', () => {
    byId('pr-form').dataset.dirty = 'true';
    void checkPrEvidence();
  });
  byId('pr-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const action = event.submitter.value;
    setPrActionConstraints(action);
    if (!form.reportValidity()) return;
    if (action === 'pr-merge' && verifiedPrKey !== prEvidenceKey(form)) {
      setStatus('Not accepted: verify the exact head and green required checks before merge.', action);
      return;
    }
    const payload = {
      runId: form.elements.runId.value.trim(),
      branch: form.elements.branch.value.trim(),
      base: form.elements.base.value.trim(),
    };
    if (action === 'pr-create') {
      payload.title = form.elements.title.value.trim();
      payload.body = form.elements.body.value.trim();
    } else {
      payload.number = Number(form.elements.number.value);
      payload.head = payload.branch;
      payload.headSha = form.elements.headSha.value.trim();
    }
    void submit(action, payload, idempotencyKey(), '/api/lifecycle/host');
  });
  const automationForm = byId('automation-form');
  automationForm.addEventListener('input', () => {
    automationForm.dataset.dirty = 'true';
  });
  automationForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const action = event.submitter.value;
    const payload = {issue: automationForm.elements.issue.value.trim()};
    if (automationForm.elements.change.value.trim()) payload.change = automationForm.elements.change.value.trim();
    if (automationForm.elements.session.value.trim()) payload.session = automationForm.elements.session.value.trim();
    if (automationForm.elements.reconcile.checked) payload.reconcile = true;
    void (async () => {
      const result = await submit(action, payload, idempotencyKey(), '/api/lifecycle/automation');
      if (result) automationForm.dataset.dirty = 'false';
    })();
  });
}

export function renderHostControls(model) {
  currentPlanModel = model;
  const approved = model?.approvalStatus === 'approved' && typeof model.revision === 'string';
  byId('publish-plan-button').disabled = submitting || !approved;
  byId('publication-revision').textContent = approved
    ? `Approved plan revision: ${model.revision}`
    : 'The current plan revision is not approved.';
}

export function renderNext(model) {
  const form = byId('automation-form');
  if (!model || typeof model.issue !== 'string') {
    currentNext = null;
    byId('next-eligible').textContent = 'No eligible published issue is currently available.';
    updateAutomationControls();
    return;
  }
  const reviewEligible = model.reviewEligible === true && /^[a-f0-9]{64}$/.test(model.implementationRunId || '');
  currentNext = {...model, reviewEligible};
  const reviewReason = reviewEligible
    ? `Exact implementation run: ${model.implementationRunId}`
    : 'Review requires an exact implementation run.';
  byId('next-eligible').textContent = `Next eligible: ${model.issue} · ${model.title} · ${model.change} · ${reviewReason}`;
  if (form.dataset.dirty !== 'true') {
    form.elements.issue.value = model.issue;
    form.elements.change.value = model.change || '';
  }
  updateAutomationControls();
}

export function renderNextError(message) {
  currentNext = null;
  byId('next-eligible').textContent = `Eligibility unavailable: ${message}`;
  updateAutomationControls();
}

export function renderLifecycleJobs(model) {
  currentModel = model && Array.isArray(model.jobs) ? model : {schema: 1, jobs: []};
  updateAutomationControls();
  restoreHostEvidence();
  updatePendingHostJobs();
  const signature = JSON.stringify(currentModel.jobs);
  if (signature === jobsSignature) return currentModel;
  jobsSignature = signature;
  const jobs = [...currentModel.jobs].sort((left, right) => right.updatedAt.localeCompare(left.updatedAt)).slice(0, 5);
  const container = byId('lifecycle-jobs');
  if (currentModel.errors?.length) {
    byId('lifecycle-action-status').textContent = `${currentModel.errors.length} malformed lifecycle record(s) hidden; valid jobs remain available. Mutations require store reconciliation.`;
  }
  const focused = document.activeElement;
  const restoreFocus = container.contains(focused);
  const cards = jobs.map((job) => {
    let card = jobCards.get(job.jobId);
    if (!card) {
      card = document.createElement('article');
      card.className = 'issue-card lifecycle-job';
      const title = document.createElement('h4');
      const details = document.createElement('p');
      const history = document.createElement('details');
      history.className = 'lifecycle-event-history';
      const summary = document.createElement('summary');
      const list = document.createElement('ol');
      history.append(summary, list);
      card.append(title, details, history);
      jobCards.set(job.jobId, card);
    }
    const title = card.querySelector('h4');
    const titleText = `${job.type} · ${job.status}`;
    if (title.textContent !== titleText) title.textContent = titleText;
    const details = card.querySelector('p');
    const detailsText = `Stage: ${job.stage}${job.error ? ` · Diagnostic: ${job.error}` : ''}`;
    if (details.textContent !== detailsText) details.textContent = detailsText;
    const history = card.querySelector('details');
    const summary = history.querySelector('summary');
    const summaryText = `Event history (${job.events?.length || 0})`;
    if (summary.textContent !== summaryText) summary.textContent = summaryText;
    const list = history.querySelector('ol');
    list.replaceChildren();
    for (const event of job.events || []) {
      const item = document.createElement('li');
      item.textContent = `${event.at} · ${event.kind} · ${event.status} · ${event.stage}${event.evidenceRef ? ` · ${event.evidenceRef}` : ''}`;
      list.append(item);
    }
    if (!job.events?.length) {
      const item = document.createElement('li');
      item.textContent = 'No event history recorded for this job.';
      list.append(item);
    }
    return card;
  });
  for (const [jobId] of jobCards) {
    if (!jobs.some((job) => job.jobId === jobId)) jobCards.delete(jobId);
  }
  cards.forEach((card, index) => {
    const current = container.children[index];
    if (current !== card) container.insertBefore(card, current || null);
  });
  while (container.children.length > cards.length) container.lastElementChild.remove();
  if (restoreFocus && focused.isConnected && document.activeElement !== focused) focused.focus({preventScroll: true});
  return currentModel;
}

export function getLifecycleModel() {
  return currentModel;
}
