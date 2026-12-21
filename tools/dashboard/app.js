import { renderDelivery, setDashboardView } from '/delivery.js';
import { renderAgents } from '/agents.js';
import { renderReviews } from '/review.js';
import { renderPlan } from '/planning.js';
import { renderHistory } from '/history.js';
import { renderStatistics } from '/statistics.js';
import { initLifecycle, renderLifecycleJobs, renderNext, renderNextError, renderHostControls, renderBootstrapCurrentWork } from '/lifecycle.js';
import { initActivity, openActivityTerminal, renderActivity, setActivityError } from '/activity.js';
import { renderOrientation } from './orientation.js';

const state = {
  actionToken: '',
  view: 'workflow',
  terminals: new Map(),
  terminalIdentities: new Map(),
  terminalOutput: new Map(),
  workflowNodes: new Map(),
  currentTerminals: new Map(),
  caoFresh: false,
  runsModel: null,
  runsTimer: null,
  runsRequest: null,
  pendingReplies: new Map(),
  timer: null,
  request: null,
  workflowTimer: null,
  workflowRequest: null,
  deliveryModel: null,
  deliveryTimer: null,
  deliveryRequest: null,
  reviewsModel: null,
  reviewsTimer: null,
  reviewsRequest: null,
  planModel: null,
  planTimer: null,
  planRequest: null,
  planMutation: 0,
  historyModel: null,
  historyTimer: null,
  historyRequest: null,
  historyIteration: 'all',
  statisticsModel: null,
  statisticsTimer: null,
  statisticsRequest: null,
  bootstrapModel: null,
  bootstrapTimer: null,
  bootstrapRequest: null,
  lifecycleTimer: null,
  lifecycleRequest: null,
};

const byId = (id) => document.getElementById(id);

const POLL_INTERVAL_MS = 3000;
const REQUEST_TIMEOUT_MS = 10000;

async function fetchJSON(path, options = {}) {
  const { signal, ...remaining } = options;
  const deadline = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  const response = await fetch(path, {
    cache: 'no-store', ...remaining,
    signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
  });
  if (!response.ok) {
    const error = new Error(`Request failed (${response.status})`);
    error.status = response.status;
    try {
      const payload = await response.json();
      error.details = Array.isArray(payload.details)
        ? payload.details.filter((detail) => typeof detail === 'string').slice(0, 8).map((detail) => detail.slice(0, 500))
        : [];
    } catch {
      error.details = [];
    }
    throw error;
  }
  return response.json();
}

function setConnection(message, isError = false) {
  const element = byId('connection-status');
  element.textContent = message;
  element.dataset.error = String(isError);
}

function field(label, value) {
  const paragraph = document.createElement('p');
  const strong = document.createElement('strong');
  strong.textContent = `${label}: `;
  paragraph.append(strong, document.createTextNode(value || 'unknown'));
  return paragraph;
}

function describeOutput(result) {
  const output = typeof result.output === 'string' ? result.output : '';
  if (result.mode === 'last' && output.includes('[PARTIAL RESPONSE]')) {
    return 'Last response is partial (CAO marker); not a complete transcript.';
  }
  if (result.mode === 'last' && output.includes('[NO RESPONSE]')) {
    return 'No response detected by CAO for this read.';
  }
  if (result.mode === 'last') {
    return output.trim()
      ? 'Latest response extracted by CAO; not a complete transcript.'
      : 'No response text available from CAO.';
  }
  if (result.mode === 'full') {
    return output.trim()
      ? 'Latest output from CAO rolling buffer; older output may be truncated.'
      : 'No output in the current CAO rolling buffer.';
  }
  return 'Output received, but its mode and completeness are unknown.';
}

function createTerminal(raw) {
  const details = document.createElement('details');
  details.className = 'terminal';
  details.dataset.id = raw.id;
  details.dataset.provider = raw.provider;

  details.open = raw.description === 'Storage example' || (!state.terminals.size && !raw.description);

  const summary = document.createElement('summary');
  const title = document.createElement('span');
  title.className = 'terminal-title';
  title.textContent = raw.description || raw.name || raw.session_name || raw.id;
  const provider = document.createElement('span');
  provider.className = 'provider';
  provider.textContent = raw.provider || 'agent';
  const status = document.createElement('span');
  status.className = 'status-badge';
  status.dataset.role = 'status';
  summary.append(title, provider, status);
  details.append(summary);

  const body = document.createElement('div');
  body.className = 'terminal-body';
  body.append(
    field('Model', raw.model),
    field('Session', raw.sessionName || raw.session_name),
    field('Worktree', raw.worktree || raw.working_directory || `.cao/worktrees/${raw.id}`),
  );

  const outputLabel = document.createElement('p');
  outputLabel.dataset.role = 'output-state';
  outputLabel.textContent = raw.outputState || 'Output has not been read yet.';
  const output = document.createElement('pre');
  output.setAttribute('role', 'region');
  output.setAttribute('aria-label', `Output from ${raw.description || raw.id}`);
  output.tabIndex = 0;
  const code = document.createElement('code');
  output.append(code);
  body.append(outputLabel, output);

  const form = document.createElement('form');
  const intentLabel = document.createElement('label');
  intentLabel.textContent = 'Intent';
  const intent = document.createElement('select');
  intent.name = 'intent';
  for (const [value, text] of [
    ['ask', 'Ask a question'],
    ['guide', 'Give guidance'],
    ['answer', 'Answer a verified provider prompt'],
  ]) {
    const option = document.createElement('option');
    option.value = value;
    option.textContent = text;
    intent.append(option);
  }
  intentLabel.append(intent);
  const label = document.createElement('label');
  label.textContent = 'Follow-up message';
  const textarea = document.createElement('textarea');
  textarea.name = 'message';
  textarea.required = true;
  textarea.maxLength = 16000;
  label.append(textarea);
  const submit = document.createElement('button');
  submit.type = 'submit';
  submit.textContent = 'Send follow-up';
  const formStatus = document.createElement('span');
  formStatus.className = 'form-status';
  formStatus.setAttribute('role', 'status');
  formStatus.setAttribute('aria-live', 'polite');
  textarea.addEventListener('input', () => {
    if (formStatus.dataset.state === 'uncertain') return;
    formStatus.dataset.state = 'draft';
    formStatus.textContent = 'Draft not sent.';
  });
  const reconcileLabel = document.createElement('label');
  reconcileLabel.hidden = true;
  const reconcile = document.createElement('input');
  reconcile.type = 'checkbox';
  reconcile.name = 'reconcile';
  reconcileLabel.append(reconcile, document.createTextNode('I reconciled the uncertain delivery before retrying'));
  reconcile.addEventListener('change', () => {
    submit.disabled = formStatus.dataset.state === 'uncertain' && !reconcile.checked;
  });
  form.append(intentLabel, label, submit, reconcileLabel, formStatus);
  form.addEventListener('submit', (event) => sendFollowup(event, raw.id, intent, textarea, submit, reconcile, reconcileLabel, formStatus));
  body.append(form);
  details.append(body);
  return details;
}

async function sendFollowup(event, terminalId, intent, textarea, submit, reconcile, reconcileLabel, status) {
  event.preventDefault();
  if (status.dataset.state === 'uncertain' && !reconcile.checked) return;
  reconcileLabel.hidden = true;
  const message = textarea.value.trim();
  const intentValue = intent.value;
  if (!message) return;
  submit.disabled = true;
  textarea.disabled = true;
  intent.disabled = true;
  status.dataset.state = 'submitting';
  status.textContent = 'Submitting after exact-run checks…';
  let submitted = false;
  try {
    const current = await fetchJSON(`/api/terminals/${terminalId}`);
    const binding = state.terminalIdentities.get(terminalId);
    if (!binding || binding.incarnation !== current.session_incarnation_id
        || (binding.sessionName && binding.sessionName !== current.session_name)) {
      status.dataset.state = 'refused';
      status.textContent = 'Refused: the displayed run was replaced. Your old draft is preserved; copy it and reload to use the new run.';
      return;
    }
    if (current.status === 'processing') {
      status.dataset.state = 'refused';
      status.textContent = 'Refused: agent is processing. Your draft is preserved.';
      return;
    }
    if (!current.session_incarnation_id || !Number.isInteger(current.status_generation)) {
      status.dataset.state = 'refused';
      status.textContent = 'Refused: current run identity is unverified. Your draft is preserved.';
      return;
    }
    submitted = true;
    const result = await fetchJSON(`/api/terminals/${terminalId}/messages`, {
      method: 'POST',
      headers: {
        'Content-Type': 'text/plain',
        'X-Council-Token': state.actionToken,
        'X-Council-Intent': intentValue,
        'X-Council-Session-Incarnation': current.session_incarnation_id,
        'X-Council-Status-Generation': String(current.status_generation),
      },
      body: message,
    });
    if (result.success !== true || !Number.isInteger(result.dispatch_boundary) || result.dispatch_boundary < 0) {
      status.dataset.state = 'uncertain';
      reconcileLabel.hidden = false;
      status.textContent = 'Delivery uncertain: CAO did not confirm acceptance. Reconcile before retrying; your draft is preserved.';
      return;
    }
    status.dataset.state = 'accepted';
    status.textContent = 'Accepted by CAO; response not yet observed. No automatic retry.';
    state.pendingReplies.set(terminalId, {
      boundary: result.dispatch_boundary,
      incarnation: current.session_incarnation_id,
      sessionName: current.session_name || '',
    });
    textarea.value = '';
  } catch (error) {
    const detail = error.details?.join('; ') || error.message;
    const refused = !submitted && [400, 403, 409, 413, 422].includes(error.status);
    status.dataset.state = refused ? 'refused' : 'uncertain';
    status.textContent = refused
      ? `Refused: ${detail}. Your draft is preserved.`
      : `Delivery uncertain: ${detail}. Reconcile before retrying; your draft is preserved.`;
    if (!refused) reconcileLabel.hidden = false;
  } finally {
    submit.disabled = status.dataset.state === 'uncertain' && !reconcile.checked;
    textarea.disabled = false;
    intent.disabled = false;
  }
}

function updateTerminal(raw) {
  let details = state.terminals.get(raw.id);
  if (!details) {
    details = createTerminal(raw);
    state.terminals.set(raw.id, details);
    byId('terminals').append(details);
  }
  const identity = state.terminalIdentities.get(raw.id);
  const incarnation = raw.session_incarnation_id || '';
  const sessionName = raw.sessionName || raw.session_name || '';
  if (!identity && incarnation) {
    state.terminalIdentities.set(raw.id, { incarnation, sessionName });
  } else if (identity && incarnation) {
    const replaced = identity.incarnation !== incarnation || (identity.sessionName && identity.sessionName !== sessionName);
    if (replaced && details.dataset.runReplaced !== 'true') {
      details.querySelector('.form-status').textContent = 'Run changed; previous drafts will not be sent. Copy the draft and reload to use the new run.';
    }
    if (replaced) state.pendingReplies.delete(raw.id);
    details.dataset.runReplaced = String(Boolean(replaced));
  }
  const pending = state.pendingReplies.get(raw.id);
  if (pending && pending.incarnation === incarnation && Number.isInteger(raw.output_generation)
      && raw.output_generation > pending.boundary) {
    const formStatus = details.querySelector('.form-status');
    formStatus.dataset.state = 'observed';
    formStatus.textContent = 'Response observed for the exact run; output generation advanced.';
    state.pendingReplies.delete(raw.id);
  }
  details.querySelector('[data-role="status"]').textContent = raw.status || 'unknown';
  details.querySelector('[data-role="output-state"]').textContent = raw.outputState || 'Output has not been read yet.';
  details.querySelector('pre code').textContent = raw.output || 'No output yet.';
}

function workflowNode(key, title, status, lines) {
  let details = state.workflowNodes.get(key);
  if (!details) {
    details = document.createElement('details');
    details.className = 'stage workflow-node';
    details.dataset.workflowKey = key;
    const summary = document.createElement('summary');
    const titleElement = document.createElement('span');
    titleElement.className = 'workflow-node-title';
    const statusElement = document.createElement('span');
    statusElement.className = 'status-badge';
    statusElement.dataset.role = 'status';
    summary.append(titleElement, statusElement);
    const body = document.createElement('div');
    body.className = 'stage-body';
    const list = document.createElement('dl');
    body.append(list);
    details.append(summary, body);
    state.workflowNodes.set(key, details);
  }
  details.querySelector('.workflow-node-title').textContent = title;
  details.querySelector('[data-role="status"]').textContent = status || 'not-started';
  const list = details.querySelector('dl');
  list.replaceChildren();
  for (const [label, value] of lines) {
    if (value === null || value === undefined || value === '') continue;
    const term = document.createElement('dt');
    term.textContent = label;
    const description = document.createElement('dd');
    description.textContent = String(value);
    list.append(term, description);
  }
  return details;
}

function renderWorkflow(workflow) {
  const container = byId('workflow-stages');
  const nodes = [];
  for (const stage of workflow?.stages || []) {
    nodes.push(workflowNode(`stage-${stage.id}`, `${stage.id} · ${stage.kind}`, stage.status, [
      ['Owner', stage.owner],
      ['Artifacts', (stage.artifacts || []).join(', ')],
      ['Revision', stage.revision],
      ['CAO session', stage.session],
      ['Depends on', (stage.dependsOn || []).join(', ')],
    ]));
  }
  for (const handoff of workflow?.handoffs || []) {
    nodes.push(workflowNode(`handoff-${handoff.from}-${handoff.to}`, `Handoff · ${handoff.from} → ${handoff.to}`, 'recorded', [
      ['Artifact', handoff.artifact],
      ['Revision', handoff.revision],
      ['Reason', handoff.reason],
    ]));
  }
  for (const gate of workflow?.gates || []) {
    nodes.push(workflowNode(`gate-${gate.id}`, `${gate.id} · ${gate.kind} gate`, gate.status, [
      ['Artifact', gate.artifact],
      ['Revision', gate.revision],
      ['Decision', gate.decision],
      ['Approver', gate.approver],
      ['Decided at', gate.decidedAt],
    ]));
  }
  for (const check of workflow?.checks || []) {
    nodes.push(workflowNode(`check-${check.id}`, `Quality · ${check.id}`, check.status, [
      ['Command', check.command],
      ['Revision', check.revision],
      ['Evidence', check.evidence],
    ]));
  }
  const currentKeys = new Set(nodes.map((node) => node.dataset.workflowKey));
  for (const key of state.workflowNodes.keys()) {
    if (!currentKeys.has(key)) state.workflowNodes.delete(key);
  }
  const current = Array.from(container.children);
  const active = document.activeElement;
  const focusedKey = active?.closest('.workflow-node')?.dataset.workflowKey;
  const summaryFocused = active?.matches('.workflow-node summary');
  if (current.length !== nodes.length || current.some((node, index) => node !== nodes[index])) {
    container.replaceChildren(...nodes);
    if (focusedKey && summaryFocused) state.workflowNodes.get(focusedKey)?.querySelector('summary').focus();
  }
  container.hidden = nodes.length === 0;
}

async function refreshWorkflow() {
  if (state.workflowRequest) return;
  state.workflowRequest = new AbortController();
  const status = byId('workflow-status');
  try {
    const workflow = await fetchJSON('/api/workflow', { signal: state.workflowRequest.signal });
    renderWorkflow(workflow);
    status.textContent = '';
  } catch (error) {
    if (error.message.includes('404')) {
      renderWorkflow(null);
      status.textContent = 'No workflow manifest yet. Initialize .ai/council/workflow.json to visualize inception.';
      return;
    }
    if (error.name === 'AbortError') return;
    const detail = error.details?.join('; ') || error.message;
    const container = byId('workflow-stages');
    if (container.children.length) {
      for (const node of container.children) {
        const badge = node.querySelector('[data-role="status"]');
        if (!badge.textContent.startsWith('last valid:')) badge.textContent = `last valid: ${badge.textContent}`;
      }
      status.textContent = `Current workflow error: ${detail}. Showing last valid workflow; revalidate before acting.`;
    } else {
      status.textContent = `Workflow error: ${detail}. Run python3 tools/council_workflow.py validate for details.`;
    }
  } finally {
    state.workflowRequest = null;
  }
}

async function refresh() {
  if (state.request) return;
  state.request = new AbortController();
  try {
    const sessions = await fetchJSON('/api/sessions', { signal: state.request.signal });
    const nextTerminals = new Map();
    const seen = new Set();
    for (const session of sessions) {
      const terminals = await fetchJSON(`/api/sessions/${encodeURIComponent(session.name)}/terminals`, { signal: state.request.signal });
      for (const terminal of terminals) {
        const current = await fetchJSON(`/api/terminals/${terminal.id}`, { signal: state.request.signal });
        let output = '';
        let outputState = '';
        try {
          const result = await fetchJSON(`/api/terminals/${terminal.id}/output?mode=last`, { signal: state.request.signal });
          output = result.output || '';
          outputState = describeOutput(result);
          state.terminalOutput.set(terminal.id, { output, outputState });
        } catch (error) {
          if (error.name === 'AbortError') throw error;
          const cached = state.terminalOutput.get(terminal.id);
          output = cached?.output || '';
          outputState = cached
            ? 'Output unavailable; showing the last successful read.'
            : `Output unavailable; terminal status is ${current.status || terminal.status || 'unknown'}.`;
        }
        seen.add(terminal.id);
        const combined = { ...terminal, ...current, output, outputState };
        updateTerminal(combined);
        nextTerminals.set(terminal.id, combined);
      }
    }
    state.currentTerminals = nextTerminals;
    renderActivity([...nextTerminals.values()]);
    state.caoFresh = true;
    byId('empty-state').hidden = seen.size > 0;
    if (state.runsModel) renderAgents(state.runsModel, [...state.currentTerminals.values()], state.caoFresh);
    setConnection(`Updated ${new Date().toLocaleTimeString()}`);
  } catch (error) {
    state.caoFresh = false;
    setActivityError('CAO is unavailable; cached activity is historical and incomplete.');
    if (state.runsModel) renderAgents(state.runsModel, [...state.currentTerminals.values()], state.caoFresh);
    if (error.name !== 'AbortError') setConnection('CAO is unavailable. Retrying…', true);
  } finally {
    state.request = null;
  }
}

async function refreshDelivery() {
  if (state.deliveryRequest) return;
  state.deliveryRequest = new AbortController();
  try {
    state.deliveryModel = await fetchJSON('/api/delivery', { signal: state.deliveryRequest.signal });
  } catch (error) {
    if (error.name === 'AbortError') return;
    const detail = error.details?.join('; ') || error.message;
    const previous = state.deliveryModel;
    state.deliveryModel = {
      complete: false,
      coverage: {},
      errors: [`Delivery read failed: ${detail}`],
      freshness: 'error',
      ...previous,
    };
    if (previous) {
      state.deliveryModel.freshness = previous.complete ? 'stale' : 'error';
      state.deliveryModel.errors = [...(previous.errors || []), `Current delivery read failed: ${detail}`].slice(0, 8);
    }
  } finally {
    state.deliveryRequest = null;
  }
  renderDelivery(state.deliveryModel);
}

async function refreshAgents() {
  if (state.runsRequest) return;
  state.runsRequest = new AbortController();
  try {
    state.runsModel = await fetchJSON('/api/runs', { signal: state.runsRequest.signal });
  } catch (error) {
    if (error.name === 'AbortError') return;
    const detail = error.details?.join('; ') || error.message;
    state.runsModel = {
      runs: state.runsModel?.runs || [],
      errors: [...(state.runsModel?.errors || []), `Current run-record read failed: ${detail}`].slice(0, 8),
    };
  } finally {
    state.runsRequest = null;
  }
  renderAgents(state.runsModel, [...state.currentTerminals.values()], state.caoFresh);
}

async function refreshReviews() {
  if (state.reviewsRequest) return;
  state.reviewsRequest = new AbortController();
  const status = byId('review-status');
  try {
    state.reviewsModel = await fetchJSON('/api/reviews', { signal: state.reviewsRequest.signal });
    renderReviews(state.reviewsModel);
  } catch (error) {
    if (error.name === 'AbortError') return;
    const detail = error.details?.join('; ') || error.message;
    renderReviews({
      reviews: state.reviewsModel?.reviews || [],
      errors: [...(state.reviewsModel?.errors || []), `Current review read failed: ${detail}`].slice(0, 8),
    });
    status.textContent = `Review data unavailable: ${detail}. Showing last valid records; other views are unaffected.`;
  } finally {
    state.reviewsRequest = null;
  }
}

function notePlanMutation() {
  state.planMutation += 1;
  state.planRequest?.abort();
}

function applyPlanModel(model) {
  state.planModel = model;
  renderPlan(model, state.actionToken, applyPlanModel, notePlanMutation);
  renderHostControls(model);
}

async function refreshPlan() {
  if (state.planRequest) return;
  state.planRequest = new AbortController();
  const status = byId('plan-status');
  try {
    const mutationVersion = state.planMutation;
    const model = await fetchJSON('/api/plan', { signal: state.planRequest.signal });
    if (mutationVersion !== state.planMutation) return;
    applyPlanModel(model);
  } catch (error) {
    if (error.name === 'AbortError') return;
    const detail = error.details?.join('; ') || error.message;
    renderPlan({
      ...(state.planModel || {items: [], approval: null, approvalStatus: 'not-approved'}),
      errors: [...(state.planModel?.errors || []), `Current plan read failed: ${detail}`].slice(0, 8),
    }, state.actionToken, applyPlanModel, notePlanMutation);
    status.textContent = `Plan data unavailable: ${detail}. Existing views and dirty drafts are preserved.`;
  } finally {
    state.planRequest = null;
  }
}

function selectHistoryIteration(value) {
  state.historyIteration = value;
  refreshHistory();
}

function applyHistoryModel(model) {
  state.historyModel = model;
  renderHistory(model, selectHistoryIteration, state.historyIteration);
}

async function refreshHistory() {
  if (state.historyRequest) return;
  state.historyRequest = new AbortController();
  const status = byId('history-status');
  const requestedIteration = state.historyIteration;
  try {
    const suffix = requestedIteration === 'all' ? '' : `?iteration=${encodeURIComponent(requestedIteration)}`;
    const model = await fetchJSON(`/api/history${suffix}`, { signal: state.historyRequest.signal });
    if (requestedIteration !== state.historyIteration) return;
    applyHistoryModel(model);
  } catch (error) {
    if (error.name === 'AbortError') return;
    const detail = error.details?.join('; ') || error.message;
    renderHistory({
      ...(state.historyModel || {series: [], events: []}),
      errors: [...(state.historyModel?.errors || []), `Current history read failed: ${detail}`].slice(0, 8),
    }, selectHistoryIteration, state.historyIteration);
    status.textContent = `History data unavailable: ${detail}. Other views remain available.`;
  } finally {
    state.historyRequest = null;
    if (requestedIteration !== state.historyIteration) refreshHistory();
  }
}

async function refreshStatistics() {
  if (state.statisticsRequest) return;
  state.statisticsRequest = new AbortController();
  const status = byId('statistics-status');
  try {
    state.statisticsModel = await fetchJSON('/api/statistics', { signal: state.statisticsRequest.signal });
    renderStatistics(state.statisticsModel);
  } catch (error) {
    if (error.name === 'AbortError') return;
    renderStatistics({
      ...(state.statisticsModel || {}),
      errors: [...(state.statisticsModel?.errors || []), `Current statistics read failed: ${error.message}`].slice(0, 8),
    });
    status.textContent = `Statistics unavailable: ${error.message}. Other views remain usable.`;
  } finally {
    state.statisticsRequest = null;
  }
}

function renderBootstrap(model) {
  const presentation = renderBootstrapCurrentWork(model);
  renderOrientation(document.querySelector('#workflow-view [data-orientation-panel]'), {
    purpose: `${presentation.name} product bootstrap and recovery.`,
    state: `${presentation.stageLabel} · ${presentation.statusLabel}`,
    attention: presentation.alert || presentation.status === 'waiting-approval'
      ? presentation.cause : 'No immediate bootstrap attention is required.',
    nextAction: presentation.nextAction,
    alert: presentation.alert,
  });
  const status = byId('bootstrap-status');
  const details = byId('bootstrap-details');
  const name = typeof model?.name === 'string' ? model.name : 'No application';
  const stage = typeof model?.stage === 'string' ? model.stage : 'unknown';
  const current = typeof model?.status === 'string' ? model.status : 'unknown';
  status.textContent = `${name}: ${stage} · ${current}`;
  byId('bootstrap-review-link').hidden = current !== 'waiting-approval';
  byId('bootstrap-run-form').hidden = stage !== 'not-started';
  byId('bootstrap-resume-actions').hidden = stage === 'not-started' || stage === 'awaiting-approval' || stage === 'complete';
  const approveForm = byId('bootstrap-approve-form');
  approveForm.hidden = current !== 'waiting-approval' || typeof model?.reviewId !== 'string';
  if (!approveForm.hidden) approveForm.dataset.reviewId = model.reviewId;
  const information = [];
  if (typeof model?.reviewId === 'string') information.push(`Review ${model.reviewId.slice(0, 12)}`);
  if (current === 'waiting-approval') information.push('Human architecture approval required before planning.');
  if (model?.sessions && typeof model.sessions === 'object') {
    const sessions = Object.entries(model.sessions).slice(0, 8).map(([role, session]) => `${role}: ${String(session).slice(0, 128)}`);
    if (sessions.length) information.push(`Sessions: ${sessions.join(', ')}`);
  }
  details.textContent = information.join(' · ') || 'No approval or diagnostic action is currently required.';
}

async function refreshBootstrap() {
  if (state.bootstrapRequest) return;
  state.bootstrapRequest = new AbortController();
  try {
    state.bootstrapModel = await fetchJSON('/api/bootstrap', {signal: state.bootstrapRequest.signal});
    renderBootstrap(state.bootstrapModel);
  } catch (error) {
    if (error.name === 'AbortError') return;
    const previous = state.bootstrapModel;
    renderBootstrap({
      ...(previous || {name: 'Product bootstrap', stage: 'unknown'}),
      status: previous ? 'uncertain' : 'unknown',
      error: `Bootstrap status unavailable: ${error.message}`,
      unavailable: true,
      stale: Boolean(previous),
    });
    byId('bootstrap-status').textContent = `Bootstrap status unavailable: ${error.message}`;
    byId('bootstrap-details').textContent = previous
      ? 'Showing last valid evidence as stale; revalidate before acting. Other dashboard views remain usable.'
      : 'Current bootstrap state is unknown. Other dashboard views remain usable.';
  } finally {
    state.bootstrapRequest = null;
  }
}

async function refreshLifecycle() {
  if (state.lifecycleRequest) return;
  state.lifecycleRequest = new AbortController();
  try {
    try {
      const nextModel = await fetchJSON('/api/lifecycle/next', {signal: state.lifecycleRequest.signal});
      renderNext(nextModel);
    } catch (error) {
      if (error.name === 'AbortError') throw error;
      renderNextError(error.message);
    }
    const jobsModel = await fetchJSON('/api/lifecycle/jobs', {signal: state.lifecycleRequest.signal});
    renderLifecycleJobs(jobsModel);
  } catch (error) {
    if (error.name === 'AbortError') return;
    byId('lifecycle-action-status').textContent = `Lifecycle jobs unavailable: ${error.message}`;
  } finally {
    state.lifecycleRequest = null;
  }
}

function syncView() {
  const requested = window.location.hash.slice(1).split('?')[0];
  if (['workflow', 'plan', 'progress', 'history', 'backlog', 'agents', 'activity', 'review', 'statistics'].includes(requested)) state.view = requested;
  setDashboardView(state.view);
  if (state.deliveryModel) renderDelivery(state.deliveryModel);
  if (state.runsModel) renderAgents(state.runsModel, [...state.currentTerminals.values()], state.caoFresh);
  if (state.reviewsModel) renderReviews(state.reviewsModel);
  if (state.planModel) {
    renderPlan(state.planModel, state.actionToken, applyPlanModel, notePlanMutation);
    renderHostControls(state.planModel);
  }
  if (state.historyModel) applyHistoryModel(state.historyModel);
  if (state.statisticsModel) renderStatistics(state.statisticsModel);
  if (state.bootstrapModel) renderBootstrap(state.bootstrapModel);
  if (state.view === 'activity' && window.location.hash.includes('?')) {
    const query = new URLSearchParams(window.location.hash.slice(window.location.hash.indexOf('?') + 1));
    if (query.get('terminal')) openActivityTerminal(query.get('terminal'));
  }
}

function pollingEntries() {
  return [
    ['timer', 'request', refresh],
    ['workflowTimer', 'workflowRequest', refreshWorkflow],
    ['deliveryTimer', 'deliveryRequest', refreshDelivery],
    ['runsTimer', 'runsRequest', refreshAgents],
    ['reviewsTimer', 'reviewsRequest', refreshReviews],
    ['planTimer', 'planRequest', refreshPlan],
    ['historyTimer', 'historyRequest', refreshHistory],
    ['statisticsTimer', 'statisticsRequest', refreshStatistics],
    ['bootstrapTimer', 'bootstrapRequest', refreshBootstrap],
    ['lifecycleTimer', 'lifecycleRequest', refreshLifecycle],
  ];
}

function stopPolling() {
  for (const [timer, request] of pollingEntries()) {
    window.clearInterval(state[timer]);
    state[timer] = null;
    state[request]?.abort();
  }
}

function startPolling() {
  if (document.hidden) {
    stopPolling();
    return;
  }
  for (const [timer, , refreshCurrent] of pollingEntries()) {
    window.clearInterval(state[timer]);
    state[timer] = window.setInterval(refreshCurrent, POLL_INTERVAL_MS);
  }
}

async function start() {
  syncView();
  window.addEventListener('hashchange', syncView);
  initLifecycle(() => state.actionToken);
  initActivity();
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      stopPolling();
    } else {
      for (const [, , refreshCurrent] of pollingEntries()) void refreshCurrent();
      startPolling();
    }
  });
  const config = await fetchJSON('/api/dashboard/config');
  state.actionToken = config.actionToken;
  if (!document.hidden) {
    await Promise.all([
      refresh(), refreshWorkflow(), refreshDelivery(), refreshAgents(), refreshReviews(),
      refreshPlan(), refreshHistory(), refreshStatistics(), refreshBootstrap(), refreshLifecycle(),
    ]);
  }
  startPolling();
}

start().catch(() => setConnection('Dashboard initialization failed.', true));
