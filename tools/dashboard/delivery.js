import { renderOrientation } from './orientation.js';

const VIEW_NAMES = new Set(['workflow', 'plan', 'progress', 'history', 'backlog', 'agents', 'activity', 'review', 'statistics']);
const GROUPS = [
  ['sprint', 'Selected sprint'],
  ['future', 'Future'],
  ['carryOver', 'Carry-over'],
  ['unscheduled', 'Unscheduled'],
];
const STATUS_GROUPS = [
  ['inProgress', 'In progress'],
  ['review', 'Review'],
  ['blocked', 'Blocked status'],
  ['todo', 'To do'],
  ['done', 'Done'],
  ['unmapped', 'Unmapped'],
];
const FILTER_NAMES = ['iteration', 'status', 'priority'];
let backlogHash = '#backlog';
let latestModel = null;
let viewElements = {};

function byId(id) {
  return viewElements[id] || document.getElementById(id);
}

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function focusable(node, key) {
  node.dataset.deliveryFocus = key;
  return node;
}

function githubLink(value, text, focusKey = '') {
  if (typeof value === 'string') {
    try {
      const url = new URL(value);
      if (url.protocol === 'https:' && url.hostname === 'github.com') {
        const link = element('a', text);
        link.href = value;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        if (focusKey) focusable(link, focusKey);
        return link;
      }
    } catch {
      return null;
    }
  }
  return null;
}

function appendDefinition(list, term, value) {
  if (value === null || value === undefined || value === '') return;
  list.append(element('dt', term), element('dd', String(value)));
}

function hashFilters() {
  if (window.location.hash.startsWith('#backlog')) backlogHash = window.location.hash;
  const query = backlogHash.includes('?') ? backlogHash.slice(backlogHash.indexOf('?') + 1) : '';
  const params = new URLSearchParams(query);
  return Object.fromEntries(FILTER_NAMES.map((name) => [name, params.get(name) || '']));
}

function filteredItems(model) {
  const filters = Object.fromEntries(FILTER_NAMES.map((name) => [
    name,
    byId('backlog-filters')?.querySelector(`select[name="${name}"]`)?.value || '',
  ]));
  return (Array.isArray(model.items) ? model.items : []).filter((item) => {
    if (filters.status && (filters.status === 'unmapped' ? item.status !== null : item.status !== filters.status)) return false;
    if (filters.iteration && (filters.iteration === 'unscheduled' ? item.iterationId !== null : item.iterationId !== filters.iteration)) return false;
    if (filters.priority && item.priority !== filters.priority) return false;
    return true;
  });
}

function updateFilter(name, values, allLabel, selected) {
  const select = byId('backlog-filters')?.querySelector(`select[name="${name}"]`);
  if (!select) return;
  const options = [element('option', allLabel)];
  options[0].value = '';
  for (const value of values) {
    const option = element('option', value === 'unscheduled' ? 'Unscheduled' : value === 'unmapped' ? 'Unmapped' : value);
    option.value = value;
    options.push(option);
  }
  select.replaceChildren(...options);
  select.value = values.includes(selected) ? selected : '';
}

function renderFilters(model) {
  const filters = hashFilters();
  const items = Array.isArray(model.items) ? model.items : [];
  const statuses = STATUS_GROUPS.map(([value]) => value);
  const iterations = [...new Set(items.map((item) => item.iterationId).filter(Boolean))];
  if (items.some((item) => item.iterationId === null)) iterations.push('unscheduled');
  const priorities = [...new Set(items.map((item) => item.priority).filter(Boolean))];
  updateFilter('status', statuses, 'All statuses', filters.status);
  updateFilter('iteration', iterations, 'All iterations', filters.iteration);
  updateFilter('priority', priorities, 'All priorities', filters.priority);
  document.querySelector('[data-view="backlog"]').href = backlogHash;
}

function renderCounts(container, model) {
  if (!model.counts) {
    container.replaceChildren();
    return;
  }
  const cards = [
    ['Total', model.counts.total],
    ['To do', model.counts.todo],
    ['In progress', model.counts.inProgress],
    ['Review', model.counts.review],
    ['Blocked status', model.counts.blocked],
    ['Done', model.counts.done],
    ['Unmapped', model.counts.unmapped],
  ];
  container.replaceChildren(...cards.map(([label, value]) => {
    const card = element('article', '', 'metric-card');
    card.append(element('p', label, 'metric-label'), element('strong', String(value), 'metric-value'));
    return card;
  }));
}

function renderAttention(list, model) {
  const items = Array.isArray(model.attention) ? model.attention : [];
  if (!model.complete) {
    list.replaceChildren(element('li', 'No current delivery data'));
    return;
  }
  if (!items.length) {
    list.replaceChildren(element('li', 'No current attention items'));
    return;
  }
  list.replaceChildren(...items.map((item) => {
    const row = element('li', '', 'attention-item');
    row.append(element('span', String(item.kind || 'attention').replaceAll('-', ' '), 'status-chip'));
    const label = `Issue #${item.number}`;
    const link = githubLink(item.url, label, `attention:${item.kind}:${item.number}`);
    row.append(link || element('span', label));
    return row;
  }));
}

function renderIssue(item) {
  const card = element('article', '', 'issue-card');
  const heading = element('h4', '', 'issue-heading');
  const label = `#${item.number} · ${item.title}`;
  const title = githubLink(item.url, label, `issue:${item.itemId}`);
  heading.append(title || element('span', label));
  const status = item.status || 'unmapped';
  heading.append(element('span', item.statusName || status, 'status-chip'));
  card.append(heading);
  const facts = [];
  if (item.priority) facts.push(`Priority ${item.priority}`);
  if (item.estimate !== null && item.estimate !== undefined) facts.push(`Estimate ${item.estimate}`);
  if (item.iterationId) facts.push(`Iteration ${item.iterationId}`);
  if (item.issueState === 'CLOSED' && item.status !== 'done') facts.push('Closed but not mapped Done');
  if (facts.length) card.append(element('p', facts.join(' · '), 'issue-metadata'));
  if (item.parentUrl) {
    const parent = element('p', '', 'issue-metadata');
    parent.append(element('span', 'Parent: '));
    parent.append(githubLink(item.parentUrl, 'Open parent issue', `parent:${item.itemId}`) || element('span', 'Unavailable'));
    card.append(parent);
  }
  if (item.blockedBy?.length) {
    const dependencies = element('p', '', 'issue-metadata dependency-list');
    dependencies.append(element('span', 'Blocked by: '));
    for (const [index, dependency] of item.blockedBy.entries()) {
      if (index) dependencies.append(document.createTextNode(', '));
      const label = `#${dependency.number} (${dependency.state || 'unknown'})`;
      dependencies.append(githubLink(dependency.url, label, `dependency:${item.itemId}:${index}`) || element('span', label));
    }
    card.append(dependencies);
  }
  return card;
}

function renderBacklog(model) {
  renderFilters(model);
  const container = byId('backlog-groups');
  const status = byId('backlog-status');
  if (!model.complete) {
    container.replaceChildren();
    setText(status, 'No complete delivery data. Run the host sync after configuration.');
    return;
  }
  const items = filteredItems(model);
  setText(status, `${items.length} eligible issue${items.length === 1 ? '' : 's'} in the current filter; ${model.freshness}`);
  const sections = [];
  for (const [key, label] of GROUPS) {
    const groupItems = items.filter((item) => item.group === key);
    if (!groupItems.length) continue;
    const section = element('section', '', 'backlog-group');
    section.append(element('h3', `${label} · ${groupItems.length}`));
    for (const [statusKey, statusLabel] of STATUS_GROUPS) {
      const statusItems = groupItems.filter((item) => (item.status || 'unmapped') === statusKey);
      if (!statusItems.length) continue;
      const statusGroup = element('section', '', 'status-group');
      statusGroup.append(element('h4', `${statusLabel} · ${statusItems.length}`));
      const list = element('ul', '', 'issue-list');
      list.setAttribute('role', 'list');
      list.append(...statusItems.map((item) => {
        const row = element('li');
        row.append(renderIssue(item));
        return row;
      }));
      statusGroup.append(list);
      section.append(statusGroup);
    }
    sections.push(section);
  }
  if (!sections.length) {
    const coverage = model.coverage || {};
    container.replaceChildren(element('p', `No eligible issues in this filter. Raw project items: ${coverage.rawItems ?? 'unknown'}; eligible issues: ${coverage.eligible ?? 'unknown'}.`));
  } else {
    container.replaceChildren(...sections);
  }
}

export function setDashboardView(view) {
  if (!VIEW_NAMES.has(view)) return;
  for (const name of VIEW_NAMES) {
    byId(`${name}-view`).hidden = name !== view;
    const link = document.querySelector(`[data-view="${name}"]`);
    if (name === view) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  document.title = `${view[0].toUpperCase()}${view.slice(1)} | AI Council`;
}

export function renderDelivery(model, elements = {}) {
  latestModel = model;
  viewElements = elements;
  const focusedKey = document.activeElement?.dataset.deliveryFocus;
  const status = byId('delivery-status');
  const coverage = model.coverage || {};
  setText(status, `${model.freshness || 'unknown'} · ${model.complete ? 'Complete snapshot' : 'No complete snapshot'} · ${coverage.rawItems ?? 'unknown'} raw / ${coverage.eligible ?? 'unknown'} eligible`);
  const project = byId('delivery-project');
  const title = model.project?.title || 'GitHub project';
  const link = githubLink(model.project?.url, title, 'project');
  project.replaceChildren(link || element('span', title));
  const context = byId('delivery-context');
  const iteration = model.iteration;
  context.replaceChildren();
  appendDefinition(context, 'Iteration', iteration?.title || 'Unscheduled');
  appendDefinition(context, 'Start', iteration?.startDate);
  appendDefinition(context, 'End (exclusive)', iteration?.endDate);
  appendDefinition(context, 'Days remaining', iteration?.daysRemaining);
  appendDefinition(context, 'Working days remaining', iteration?.workdaysRemaining);
  appendDefinition(context, 'Observed at', model.observedAt || 'Never');
  appendDefinition(context, 'Sync', 'Host-run only');
  appendDefinition(context, 'Missing estimates', coverage.missingEstimates);
  appendDefinition(context, 'Unmapped statuses', coverage.unmapped);
  renderCounts(byId('delivery-counts'), model);
  renderAttention(byId('delivery-attention'), model);
  const errors = byId('delivery-errors');
  const messages = Array.isArray(model.errors) ? model.errors : [];
  errors.replaceChildren(...(messages.length ? messages.map((error) => element('li', error)) : [element('li', 'No current sync diagnostics.')]));
  renderBacklog(model);
  if (focusedKey) {
    const replacement = [...document.querySelectorAll('[data-delivery-focus]')].find((node) => node.dataset.deliveryFocus === focusedKey);
    replacement?.focus();
  }
  const attentionItems = Array.isArray(model.attention) ? model.attention : [];
  for (const view of ['progress', 'backlog']) {
    const items = view === 'backlog' ? filteredItems(model) : [];
    const eligible = view === 'backlog' ? items.length : model.counts?.total ?? coverage.eligible ?? 'unknown';
    renderOrientation(document.querySelector(`#${view}-view [data-orientation-panel]`), {
      purpose: view === 'progress'
        ? 'Understand GitHub delivery progress from the latest complete host snapshot.'
        : 'Filter eligible GitHub issues without changing GitHub.',
      state: model.complete ? `${model.freshness || 'unknown'} snapshot · ${eligible} eligible issues` : 'No complete snapshot',
      attention: messages.length ? `${messages.length} sync diagnostic(s); the snapshot may be incomplete or stale.`
        : !model.complete ? 'No complete GitHub snapshot is available.'
        : attentionItems.length ? `${attentionItems.length} issue(s) need status or dependency attention.`
        : view === 'backlog' && !items.length ? 'No eligible issues match the current filter.'
        : 'No current sync or issue attention.',
      nextAction: messages.length || !model.complete ? 'Run the host delivery sync, then review the refreshed evidence. The browser does not write GitHub.'
        : view === 'progress' ? 'Review the counts and Attention section, or open Backlog to filter eligible work.'
        : items.length ? 'Select an issue to inspect it on GitHub, or open Plan to start eligible implementation.'
        : 'Adjust the filters or open Plan to review the local backlog.',
      alert: messages.length > 0,
    });
  }
}

byId('backlog-filters').addEventListener('submit', (event) => {
  event.preventDefault();
  const params = new URLSearchParams();
  for (const name of FILTER_NAMES) {
    const value = byId('backlog-filters')?.querySelector(`select[name="${name}"]`)?.value || '';
    if (value) params.set(name, value);
  }
  backlogHash = `#backlog${params.size ? `?${params}` : ''}`;
  if (window.location.hash === backlogHash) {
    if (latestModel) renderDelivery(latestModel);
  } else {
    window.location.hash = backlogHash;
  }
});
