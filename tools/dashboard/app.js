const state = { actionToken: '', terminals: new Map(), timer: null, request: null };

const byId = (id) => document.getElementById(id);

async function fetchJSON(path, options = {}) {
  const response = await fetch(path, { cache: 'no-store', ...options });
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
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
  outputLabel.textContent = 'Latest output (tail only)';
  const output = document.createElement('pre');
  output.setAttribute('role', 'region');
  output.setAttribute('aria-label', `Output from ${raw.description || raw.id}`);
  output.tabIndex = 0;
  const code = document.createElement('code');
  output.append(code);
  body.append(outputLabel, output);

  const form = document.createElement('form');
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
  form.append(label, submit, formStatus);
  form.addEventListener('submit', (event) => sendFollowup(event, raw.id, textarea, submit, formStatus));
  body.append(form);
  details.append(body);
  return details;
}

async function sendFollowup(event, terminalId, textarea, submit, status) {
  event.preventDefault();
  const message = textarea.value.trim();
  if (!message) return;
  submit.disabled = true;
  status.textContent = 'Sending…';
  try {
    await fetchJSON(`/api/terminals/${terminalId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain', 'X-Council-Token': state.actionToken },
      body: message,
    });
    status.textContent = 'Follow-up delivered.';
    textarea.value = '';
  } catch {
    status.textContent = 'Follow-up failed. Try again.';
  } finally {
    submit.disabled = false;
  }
}

function updateTerminal(raw) {
  let details = state.terminals.get(raw.id);
  if (!details) {
    details = createTerminal(raw);
    state.terminals.set(raw.id, details);
    byId('terminals').append(details);
  }
  details.querySelector('[data-role="status"]').textContent = raw.status || 'unknown';
  details.querySelector('pre code').textContent = raw.output || 'No output yet.';
}

async function refresh() {
  if (state.request) return;
  state.request = new AbortController();
  try {
    const sessions = await fetchJSON('/api/sessions', { signal: state.request.signal });
    const seen = new Set();
    for (const session of sessions) {
      const terminals = await fetchJSON(`/api/sessions/${encodeURIComponent(session.name)}/terminals`, { signal: state.request.signal });
      for (const terminal of terminals) {
        const current = await fetchJSON(`/api/terminals/${terminal.id}`, { signal: state.request.signal });
        let output = '';
        try {
          const result = await fetchJSON(`/api/terminals/${terminal.id}/output?mode=last`, { signal: state.request.signal });
          output = result.output || '';
        } catch {
          output = 'Output is not available yet.';
        }
        seen.add(terminal.id);
        updateTerminal({ ...terminal, ...current, output });
      }
    }
    byId('empty-state').hidden = seen.size > 0;
    setConnection(`Updated ${new Date().toLocaleTimeString()}`);
  } catch (error) {
    if (error.name !== 'AbortError') setConnection('CAO is unavailable. Retrying…', true);
  } finally {
    state.request = null;
  }
}

async function start() {
  const config = await fetchJSON('/api/dashboard/config');
  state.actionToken = config.actionToken;
  await refresh();
  state.timer = window.setInterval(refresh, 3000);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      window.clearInterval(state.timer);
      state.timer = null;
      state.request?.abort();
    } else {
      refresh();
      state.timer = window.setInterval(refresh, 3000);
    }
  });
}

start().catch(() => setConnection('Dashboard initialization failed.', true));
