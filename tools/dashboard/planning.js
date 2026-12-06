const cards = new Map();
let latestModel = null;
let planningToken = '';
let modelHandler = null;
let mutationStartHandler = null;

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(path, options = {}) {
  const response = await fetch(path, {cache: 'no-store', ...options});
  let payload = {};
  try { payload = await response.json(); } catch { payload = {}; }
  if (!response.ok) {
    const error = new Error(Array.isArray(payload.details) ? payload.details.join('; ') : payload.error || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

function mutation(path, method, payload) {
  mutationStartHandler?.();
  return request(path, {
    method,
    headers: {'Content-Type': 'application/json', 'X-Council-Token': planningToken},
    body: JSON.stringify(payload),
  });
}

function formItem(form) {
  const control = (name) => form.querySelector(`[name="${name}"]`);
  return {
    key: control('key').value.trim(),
    title: control('title').value,
    description: control('description').value,
    kind: control('kind').value,
    priority: control('priority').value,
    parent: control('parent').value.trim(),
    dependsOn: control('dependsOn').value.split(',').map((value) => value.trim()).filter(Boolean),
  };
}

function errorMessage(error) {
  if (error.status === 409) return `Conflict: ${error.message}`;
  if (error.status === 503) return `Outcome uncertain: ${error.message}. Re-read the plan before retrying.`;
  return `Not saved: ${error.message}`;
}

function field(name, labelText, type = 'text') {
  const label = element('label');
  label.textContent = labelText;
  let input;
  if (type === 'textarea') {
    input = element('textarea');
    input.rows = 3;
  } else if (type === 'select') {
    input = element('select');
  } else {
    input = element('input');
    input.type = type;
  }
  input.name = name;
  input.dataset.field = name;
  input.required = ['key', 'title', 'kind', 'priority'].includes(name);
  if (name === 'key') input.readOnly = true;
  if (name === 'description') input.maxLength = 4000;
  if (name === 'title') input.maxLength = 200;
  if (name === 'parent' || name === 'dependsOn') {
    input.spellcheck = false;
    input.placeholder = name === 'dependsOn' ? 'DOC-001, DOC-002' : 'Optional parent key';
  }
  label.append(input);
  return label;
}

function choices(select, values) {
  for (const value of values) select.append(element('option', value));
}

function setFormValues(form, item) {
  for (const name of ['key', 'title', 'description', 'kind', 'priority', 'parent']) {
    form.elements[name].value = item[name] || '';
  }
  form.elements.dependsOn.value = (item.dependsOn || []).join(', ');
}

function createCard(item) {
  const card = element('article', '', 'issue-card plan-card');
  card.dataset.planKey = item.key;
  card.baseRevision = item.revision;
  card.dirty = false;
  card.editVersion = 0;
  const heading = element('h3', item.key, 'issue-heading');
  card.append(heading);
  const form = element('form', '', 'plan-editor');
  const key = field('key', 'Stable key');
  const title = field('title', 'Title');
  const description = field('description', 'Description / acceptance criteria', 'textarea');
  const kind = field('kind', 'Kind', 'select');
  choices(kind.querySelector('select'), ['epic', 'feature', 'task']);
  const priority = field('priority', 'Priority', 'select');
  choices(priority.querySelector('select'), ['low', 'medium', 'high', 'urgent']);
  const parent = field('parent', 'Parent');
  const dependencies = field('dependsOn', 'Blocked by (comma-separated keys)');
  const grid = element('div', '', 'plan-editor-grid');
  grid.append(key, title, kind, priority, parent, dependencies);
  const actions = element('div', '', 'plan-actions');
  const save = element('button', 'Save changes');
  save.type = 'submit';
  save.dataset.action = 'save';
  const reset = element('button', 'Reset draft', 'secondary-button');
  reset.type = 'button';
  reset.dataset.action = 'reset';
  const remove = element('button', 'Delete', 'danger-button');
  remove.type = 'button';
  remove.dataset.action = 'delete';
  const status = element('span', '', 'plan-form-status');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  actions.append(save, reset, remove);
  form.append(grid, description, actions, status);
  card.append(form);

  form.addEventListener('input', () => {
    card.dirty = true;
    card.editVersion += 1;
    status.textContent = 'Draft not saved.';
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submittedVersion = card.editVersion;
    save.disabled = true;
    status.textContent = 'Saving…';
    try {
      const model = await mutation(`/api/plan/items/${encodeURIComponent(item.key)}`, 'PATCH', {
        baseRevision: card.baseRevision, item: formItem(form),
      });
      card.baseRevision = model.revision;
      card.dirty = card.editVersion !== submittedVersion;
      status.textContent = card.dirty ? 'Saved earlier draft; newer input is not saved.' : 'Saved.';
      modelHandler?.(model);
    } catch (error) {
      status.textContent = errorMessage(error);
    } finally {
      save.disabled = false;
    }
  });
  reset.addEventListener('click', () => {
    card.dirty = false;
    card.confirmDelete = false;
    remove.textContent = 'Delete';
    const current = latestModel?.items?.find((candidate) => candidate.key === item.key);
    if (current) {
      card.baseRevision = latestModel.revision;
      setFormValues(form, current);
      status.textContent = 'Draft reset to the latest plan.';
    } else {
      cards.delete(item.key);
      card.remove();
      document.getElementById('plan-status').textContent = `${latestModel?.items?.length || 0} items · deleted item draft discarded.`;
    }
  });
  remove.addEventListener('click', async () => {
    if (!card.confirmDelete) {
      card.confirmDelete = true;
      remove.textContent = 'Confirm delete';
      status.textContent = 'Delete is not confirmed yet.';
      return;
    }
    remove.disabled = true;
    try {
      const model = await mutation(`/api/plan/items/${encodeURIComponent(item.key)}`, 'DELETE', {
        baseRevision: card.baseRevision,
      });
      card.dirty = false;
      cards.delete(item.key);
      modelHandler?.(model);
    } catch (error) {
      status.textContent = errorMessage(error);
    } finally {
      remove.disabled = false;
      remove.textContent = 'Delete';
      card.confirmDelete = false;
    }
  });
  return card;
}

function updateCard(card, item, revision) {
  card.dataset.planKey = item.key;
  const form = card.querySelector('form');
  if (card.dirty) {
    if (card.baseRevision !== revision) {
      card.querySelector('.plan-form-status').textContent = 'Plan changed elsewhere; draft preserved. Saving will require reconciliation.';
    }
    return;
  }
  card.baseRevision = revision;
  card.querySelector('h3').textContent = item.key;
  setFormValues(form, item);
}

function initializeControls() {
  const create = document.getElementById('plan-create-form');
  if (create.dataset.initialized === 'true') return;
  create.dataset.initialized = 'true';
  create.editVersion = 0;
  create.addEventListener('input', () => { create.editVersion += 1; });
  create.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submittedVersion = create.editVersion;
    const submit = create.querySelector('[type="submit"]');
    submit.disabled = true;
    const status = document.getElementById('plan-create-status');
    status.textContent = 'Creating…';
    try {
      const model = await mutation('/api/plan/items', 'POST', {
        baseRevision: latestModel.revision, item: formItem(create),
      });
      if (create.editVersion === submittedVersion) {
        create.reset();
        status.textContent = 'Created.';
      } else {
        status.textContent = 'Created earlier draft; newer input is not saved.';
      }
      modelHandler?.(model);
    } catch (error) {
      status.textContent = errorMessage(error);
    } finally {
      submit.disabled = false;
    }
  });
  document.getElementById('plan-approval-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const status = document.getElementById('plan-approval-action-status');
    status.textContent = 'Recording human approval…';
    try {
      const model = await mutation('/api/plan/approve', 'POST', {
        baseRevision: latestModel.revision, approver: form.elements.approver.value,
      });
      status.textContent = 'Approval recorded.';
      modelHandler?.(model);
    } catch (error) {
      status.textContent = errorMessage(error);
    }
  });
  document.getElementById('plan-preview-button').addEventListener('click', async () => {
    const output = document.getElementById('plan-preview-content');
    output.textContent = 'Loading preview…';
    try {
      const preview = await request('/api/plan/preview');
      const lines = [`Revision: ${preview.revision}`, `Approval: ${preview.approvalStatus}`];
      for (const [index, operation] of (preview.operations || []).entries()) {
        const target = operation.parent ? ` parent=${operation.parent}` : operation.blockedBy ? ` blockedBy=${operation.blockedBy}` : '';
        lines.push(`${index + 1}. ${operation.action} ${operation.key}${target}`);
      }
      lines.push(`Publication: ${preview.publication}`);
      lines.push(`Host command after current approval: python3 tools/council_publish.py --apply --revision ${preview.revision}`);
      output.textContent = lines.join('\n');
    } catch (error) {
      output.textContent = `Preview unavailable: ${error.message}`;
    }
  });
}

export function renderPlan(model, actionToken = planningToken, onModel = modelHandler, onMutationStart = mutationStartHandler) {
  latestModel = model;
  planningToken = actionToken;
  modelHandler = onModel;
  mutationStartHandler = onMutationStart;
  initializeControls();
  const items = Array.isArray(model?.items) ? model.items : [];
  document.getElementById('plan-status').textContent = `${items.length} items · revision ${(model?.revision || '').slice(0, 12) || 'unknown'}`;
  const approval = model?.approval;
  const approvalStatus = model?.approvalStatus || 'not-approved';
  document.getElementById('plan-approval-status').textContent = approval
    ? `Approval: ${approvalStatus} · ${approval.approver} · ${approval.decidedAt}`
    : 'Approval: not-approved';
  const container = document.getElementById('plan-items');
  const nodes = items.map((item) => {
    let card = cards.get(item.key);
    if (!card) {
      card = createCard(item);
      card.baseRevision = model.revision;
      cards.set(item.key, card);
      setFormValues(card.querySelector('form'), item);
    }
    updateCard(card, item, model.revision);
    return card;
  });
  for (const [key, card] of cards) {
    if (!items.some((item) => item.key === key)) {
      if (card.dirty) {
        card.querySelector('.plan-form-status').textContent = 'Item deleted elsewhere; draft preserved. Reset to acknowledge deletion.';
        nodes.push(card);
      } else {
        cards.delete(key);
      }
    }
  }
  const current = Array.from(container.children);
  if (current.length !== nodes.length || current.some((node, index) => node !== nodes[index])) {
    container.replaceChildren(...nodes);
  }
  const errors = Array.isArray(model?.errors) ? model.errors : [];
  document.getElementById('plan-errors').replaceChildren(...errors.map((error) => element('li', error)));
}
