import { renderOrientation } from './orientation.js';

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function focusable(node, key) {
  node.dataset.agentFocus = key;
  return node;
}

function issueLink(issue, runId) {
  const match = /^([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)#([1-9][0-9]*)$/.exec(issue || '');
  if (!match) return null;
  const link = element('a', issue);
  link.href = `https://github.com/${match[1]}/${match[2]}/issues/${match[3]}`;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return focusable(link, `issue:${runId}`);
}

function appendMetadata(card, run, current) {
  const list = element('dl', '', 'run-metadata');
  const values = [
    ['Change', run.change], ['Role', run.role], ['Provider', run.provider],
    ['Model', run.model], ['Terminal', run.terminalId], ['Session', run.sessionName],
    ['Incarnation', run.incarnation], ['Worktree', run.worktree],
    ['Last seen', run.lastSeenAt], ['CAO status', current?.status],
    ['Output', current ? current.outputState || 'Latest output available' : 'Unavailable'],
  ];
  for (const [label, value] of values) {
    if (value === null || value === undefined || value === '') continue;
    list.append(element('dt', label), element('dd', String(value)));
  }
  card.append(list);
}

export function deriveRunState(run, terminals) {
  const current = terminals.find((terminal) => (
    terminal.id === run.terminalId
    && (terminal.sessionName || terminal.session_name) === run.sessionName
    && terminal.session_incarnation_id === run.incarnation
  ));
  return current ? { state: 'current', current } : { state: 'past', current: null };
}

function runCard(run, terminals) {
  const { state, current } = deriveRunState(run, terminals);
  const card = element('article', '', 'issue-card run-card');
  const heading = element('h3', '', 'issue-heading');
  const link = issueLink(run.issue, run.runId);
  heading.append(link || element('span', run.issue));
  heading.append(element('span', state === 'current' ? 'current' : 'past / unavailable', 'status-chip'));
  card.append(heading);
  appendMetadata(card, run, current);
  if (state === 'current') {
    const workflow = focusable(element('a', 'Open in Workflow'), `workflow:${run.runId}`);
    workflow.href = '#workflow';
    const activity = focusable(element('a', 'Open live activity'), `activity:${run.runId}`);
    activity.href = `#activity?terminal=${encodeURIComponent(run.terminalId)}`;
    card.append(workflow, activity);
  }
  return card;
}

function renderGroup(container, runs, terminals) {
  if (!runs.length) {
    container.replaceChildren(element('p', 'No runs in this section.', 'empty-state'));
    return;
  }
  const list = element('div', '', 'run-list');
  list.append(...runs.map((run) => runCard(run, terminals)));
  container.replaceChildren(list);
}

export function renderAgents(model, terminals, caoFresh = true) {
  const focusedKey = document.activeElement?.dataset.agentFocus;
  const runs = Array.isArray(model?.runs) ? model.runs : [];
  const verifiedTerminals = caoFresh ? terminals : [];
  const current = [];
  const past = [];
  for (const run of runs) {
    (deriveRunState(run, verifiedTerminals).state === 'current' ? current : past).push(run);
  }
  const freshness = caoFresh ? '' : 'CAO state unavailable; identities unverified · ';
  document.getElementById('agents-status').textContent = `${freshness}${current.length} current · ${past.length} past / unavailable`;
  renderGroup(document.getElementById('current-runs'), current, terminals);
  renderGroup(document.getElementById('past-runs'), past, terminals);
  const errors = Array.isArray(model?.errors) ? model.errors : [];
  document.getElementById('run-errors').replaceChildren(...errors.map((error) => element('li', error)));
  if (focusedKey) {
    const replacement = [...document.querySelectorAll('[data-agent-focus]')].find((node) => node.dataset.agentFocus === focusedKey);
    replacement?.focus();
  }
  renderOrientation(document.querySelector('#agents-view [data-orientation-panel]'), {
    purpose: 'Inspect exact agent runs and their verified current or historical identities.',
    state: `${current.length} current · ${past.length} past / unavailable`,
    attention: errors.length ? `${errors.length} run-record diagnostic(s).`
      : !caoFresh ? 'CAO state is unavailable; current identities are unverified and cached output may be incomplete.'
      : current.length ? 'Current agent identities are verified; inspect each status before sending follow-ups.'
      : 'No verified current agent runs.',
    nextAction: current.length ? 'Open live activity or Workflow to inspect the exact agent before communicating.'
      : 'Open Workflow or Plan to start or resume work; historical identities remain available below.',
    alert: errors.length > 0 || !caoFresh,
  });
}
