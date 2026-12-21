import { renderOrientation } from './orientation.js';

const terminals = new Map();
const outputs = new Map();
const nodes = new Map();
const inFlight = new Set();
const MAX_OUTPUT_CHARACTERS = 1000000;
const MAX_ACTIVITY_IDENTITIES = 20;
let retentionNotice = false;
let timer = null;
let activityError = '';

function byId(id) {
  return document.getElementById(id);
}

function identity(terminal) {
  return JSON.stringify([
    terminal.id,
    terminal.sessionName || terminal.session_name || '',
    terminal.session_incarnation_id || '',
    terminal.provider || '',
    terminal.worktree || terminal.working_directory || '',
  ]);
}

function identityComplete(terminal) {
  return [
    terminal.id, terminal.sessionName || terminal.session_name,
    terminal.session_incarnation_id, terminal.provider,
    terminal.worktree || terminal.working_directory,
  ].every((value) => typeof value === 'string' && value.length > 0);
}

function make(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

function outputFor(terminal) {
  const key = identity(terminal);
  let output = outputs.get(key);
  if (!output) {
    output = {
      identity: key, offset: 0, text: '', paused: false, follow: true,
      error: '', truncated: false, decoder: new TextDecoder(),
    };
  }
  outputs.delete(key);
  outputs.set(key, output);
  return output;
}

function trimCaches() {
  let characters = 0;
  for (const output of outputs.values()) characters += output.text.length;
  while (outputs.size > MAX_ACTIVITY_IDENTITIES || characters > MAX_OUTPUT_CHARACTERS) {
    const [oldestKey, oldest] = outputs.entries().next().value;
    outputs.delete(oldestKey);
    characters -= oldest.text.length;
    for (const [terminalId, details] of nodes) {
      if (details.dataset.identity !== oldestKey) continue;
      details.remove();
      nodes.delete(terminalId);
    }
    retentionNotice = true;
  }
}

export function activityCacheStats() {
  let characters = 0;
  for (const output of outputs.values()) characters += output.text.length;
  return {identities: outputs.size, characters};
}

function cardOutput(details) {
  return outputs.get(details.dataset.identity);
}

function skipCsi(text, index) {
  while (index < text.length) {
    const code = text.charCodeAt(index);
    index += 1;
    if (code >= 0x40 && code <= 0x7e) break;
  }
  return index;
}

function skipControlString(text, index, belTerminates = false) {
  while (index < text.length) {
    const code = text.charCodeAt(index);
    if ((belTerminates && code === 0x07) || code === 0x9c) return index + 1;
    if (code === 0x1b && text.charCodeAt(index + 1) === 0x5c) return index + 2;
    index += 1;
  }
  return index;
}

function skipEscape(text, index) {
  index += 1;
  while (index < text.length && text.charCodeAt(index) >= 0x20 && text.charCodeAt(index) <= 0x2f) index += 1;
  return index < text.length ? index + 1 : index;
}

export function sanitizeTerminalText(input) {
  const text = String(input).replace(/\r\n/g, '\n');
  const lines = [[]];
  let index = 0;
  while (index < text.length) {
    const code = text.charCodeAt(index);
    if (code === 0x1b) {
      const following = text.charCodeAt(index + 1);
      if (following === 0x5b) index = skipCsi(text, index + 2);
      else if (following === 0x5d) index = skipControlString(text, index + 2, true);
      else if ([0x50, 0x58, 0x5e, 0x5f].includes(following)) index = skipControlString(text, index + 2);
      else index = skipEscape(text, index);
      continue;
    }
    if (code === 0x9b) {
      index = skipCsi(text, index + 1);
      continue;
    }
    if ([0x90, 0x98, 0x9d, 0x9e, 0x9f].includes(code)) {
      index = skipControlString(text, index + 1, code === 0x9d);
      continue;
    }
    if (code === 0x0a) {
      lines.push([]);
      index += 1;
      continue;
    }
    if (code === 0x0d) {
      lines[lines.length - 1] = [];
      index += 1;
      continue;
    }
    if (code === 0x08) {
      lines[lines.length - 1].pop();
      index += 1;
      continue;
    }
    if (code === 0x09) {
      lines[lines.length - 1].push('\t');
      index += 1;
      continue;
    }
    if (code < 0x20 || (code >= 0x7f && code <= 0x9f)) {
      index += 1;
      continue;
    }
    const character = String.fromCodePoint(text.codePointAt(index));
    lines[lines.length - 1].push(character);
    index += character.length;
  }
  return lines.map((line) => line.join('')).join('\n');
}

function statusText(terminal, output) {
  if (output.error) return output.error;
  if (output.paused) return 'Paused; cached output is preserved.';
  if (output.truncated) return 'Live output continues; browser retention limit reached.';
  return `Live output · ${terminal.status || 'unknown'} · chunks are not token counts.`;
}

function renderOutput(pane, text) {
  if (pane._rawOutputText === text) return;
  pane._rawOutputText = text;
  const rendered = sanitizeTerminalText(text);
  if (pane._outputText === rendered) return;
  if (pane._outputText && rendered.startsWith(pane._outputText)) {
    pane.append(document.createTextNode(rendered.slice(pane._outputText.length)));
  } else {
    pane.textContent = rendered || 'No verified output chunks yet.';
  }
  pane._outputText = rendered;
}

function updateCard(details, terminal) {
  const output = outputFor(terminal);
  if (!identityComplete(terminal)) output.error = 'Incomplete terminal identity; output reads are refused.';
  details._terminal = terminal;
  details.dataset.identity = identity(terminal);
  setText(details.querySelector('summary'), `${terminal.provider || 'unknown'} · ${terminal.sessionName || terminal.session_name || 'unknown'} · ${terminal.status || 'unknown'}`);
  const metadata = details.querySelector('dl');
  const values = [
    ['Terminal', terminal.id], ['Session', terminal.sessionName || terminal.session_name],
    ['Incarnation', terminal.session_incarnation_id], ['Worktree', terminal.worktree || terminal.working_directory],
  ].filter(([, value]) => value);
  const signature = JSON.stringify(values);
  if (metadata.dataset.identity !== signature) {
    metadata.replaceChildren();
    for (const [label, value] of values) metadata.append(make('dt', label), make('dd', String(value)));
    metadata.dataset.identity = signature;
  }
  renderOutput(details.querySelector('pre'), output.text);
  setText(details.querySelector('.activity-state'), statusText(terminal, output));
  const pause = details.querySelector('.activity-pause');
  setText(pause, output.paused ? 'Resume live output' : 'Pause live output');
  pause.setAttribute('aria-pressed', String(output.paused));
  details.querySelector('.activity-follow').checked = output.follow;
}

async function readTerminal(terminalId) {
  const [response, directoryResponse] = await Promise.all([
    fetch(`/api/terminals/${terminalId}`),
    fetch(`/api/terminals/${terminalId}/working-directory`),
  ]);
  const [current, directory] = await Promise.all([
    response.json().catch(() => ({})),
    directoryResponse.json().catch(() => ({})),
  ]);
  if (!response.ok) throw new Error(current.error || 'Terminal state is unavailable');
  if (!directoryResponse.ok || typeof directory.working_directory !== 'string' || !directory.working_directory) {
    throw new Error(directory.error || 'Terminal working directory is unavailable');
  }
  if ((current.worktree && current.worktree !== directory.working_directory)
      || (current.working_directory && current.working_directory !== directory.working_directory)) {
    throw new Error('Terminal working-directory evidence is inconsistent');
  }
  return {...current, worktree: directory.working_directory, working_directory: directory.working_directory};
}

function currentRequest(details, key, generation) {
  if (details._generation !== generation || details.dataset.identity !== key) return null;
  const terminal = terminals.get(details.dataset.activityId);
  const output = outputs.get(key);
  if (!terminal || !output || identity(terminal) !== key) return null;
  return {terminal, output};
}

async function poll(details) {
  const terminalId = details.dataset.activityId;
  const key = details.dataset.identity;
  const generation = details._generation;
  const initial = currentRequest(details, key, generation);
  if (!initial || initial.output.paused || !identityComplete(initial.terminal) || inFlight.has(key) || document.hidden || byId('activity-view').hidden || !details.open) return;
  inFlight.add(key);
  try {
    const current = await readTerminal(terminalId);
    let state = currentRequest(details, key, generation);
    if (!state || state.output.paused || document.hidden || byId('activity-view').hidden || !details.open) return;
    if (identity(current) !== key) {
      state.output.error = 'Terminal identity changed; output was not appended.';
      updateCard(details, state.terminal);
      return;
    }
    const response = await fetch(`/api/terminals/${terminalId}/output/range?offset=${state.output.offset}&length=16384`);
    state = currentRequest(details, key, generation);
    if (!state) return;
    const payload = await response.json().catch(() => ({}));
    state = currentRequest(details, key, generation);
    if (!state || document.hidden || state.output.paused) return;
    if (!response.ok || payload.terminal_id !== terminalId || payload.offset !== state.output.offset
        || typeof payload.dataBase64 !== 'string' || !Number.isInteger(payload.bytesRead)
        || !Number.isInteger(payload.size) || payload.size < 0
        || payload.bytesRead < 0 || payload.bytesRead > 16384
        || payload.offset + payload.bytesRead > payload.size) {
      throw new Error(payload.error || 'Output range is unavailable');
    }
    const verified = await readTerminal(terminalId);
    state = currentRequest(details, key, generation);
    if (!state || document.hidden || state.output.paused) return;
    if (identity(verified) !== key) {
      state.output.error = 'Terminal identity changed; output was not appended.';
      updateCard(details, state.terminal);
      return;
    }
    const binary = atob(payload.dataBase64);
    const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
    if (payload.bytesRead !== bytes.length) throw new Error('Output byte count does not match its payload');
    const wasFollowing = state.output.follow;
    const pane = details.querySelector('pre');
    const atBottom = pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 8;
    const decoded = state.output.decoder.decode(bytes, {stream: true});
    if (decoded) {
      state.output.text += decoded;
      if (state.output.text.length > MAX_OUTPUT_CHARACTERS) {
        state.output.text = state.output.text.slice(-MAX_OUTPUT_CHARACTERS);
        state.output.truncated = true;
      }
    }
    state.output.offset += payload.bytesRead;
    state.output.error = '';
    updateCard(details, state.terminal);
    trimCaches();
    if (decoded && wasFollowing && atBottom && details.isConnected) pane.scrollTop = pane.scrollHeight;
  } catch (error) {
    const state = currentRequest(details, key, generation);
    if (!state) return;
    state.output.error = `Output unavailable or truncated; cached chunks are historical and incomplete. ${error.message}`;
    updateCard(details, state.terminal);
  } finally {
    inFlight.delete(key);
  }
}

function pollOpen() {
  for (const details of nodes.values()) void poll(details);
}

function createCard(terminal) {
  const details = make('details', '', 'issue-card activity-card');
  details.dataset.activityId = terminal.id;
  details.dataset.identity = identity(terminal);
  details._generation = 0;
  details._unavailable = false;
  const summary = make('summary');
  summary.dataset.activityFocus = terminal.id;
  const metadata = make('dl', '', 'run-metadata');
  const state = make('p', '', 'activity-state');
  const pause = make('button', 'Pause live output', 'activity-pause');
  pause.type = 'button';
  pause.setAttribute('aria-pressed', 'false');
  const followLabel = make('label', '', 'activity-follow-label');
  const follow = make('input', '', 'activity-follow');
  follow.type = 'checkbox';
  follow.checked = true;
  followLabel.append(follow, document.createTextNode(' Follow latest output'));
  const pane = make('pre', '', 'activity-output');
  pane.tabIndex = 0;
  pane._outputText = null;
  pane.setAttribute('role', 'region');
  pane.setAttribute('aria-label', `Live output for ${terminal.id}`);
  details.append(summary, metadata, state, pause, followLabel, pane);
  details.addEventListener('toggle', () => void poll(details));
  pause.addEventListener('click', () => {
    const output = cardOutput(details);
    if (!output) return;
    output.paused = !output.paused;
    updateCard(details, details._terminal);
    if (!output.paused) void poll(details);
  });
  follow.addEventListener('change', () => {
    const output = cardOutput(details);
    if (!output) return;
    output.follow = follow.checked;
    if (output.follow) pane.scrollTop = pane.scrollHeight;
  });
  pane.addEventListener('scroll', () => {
    const output = cardOutput(details);
    if (!output) return;
    output.follow = pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 8;
    follow.checked = output.follow;
  });
  return details;
}

function renderActivityOrientation() {
  const outputIssues = [...outputs.values()].filter((output) => output.error).length;
  renderOrientation(document.querySelector('#activity-view [data-orientation-panel]'), {
    purpose: 'Inspect cleaned live provider output and exact run state.',
    state: `${terminals.size} current terminal${terminals.size === 1 ? '' : 's'} · ${Math.max(0, nodes.size - terminals.size)} cached / unavailable`,
    attention: activityError || (outputIssues ? `${outputIssues} terminal output stream(s) are unavailable, truncated, or historical.`
      : terminals.size ? 'No current activity diagnostics.' : 'No current terminal activity.'),
    nextAction: activityError ? 'Restore the CAO connection; cached output remains historical and other views stay available.'
      : terminals.size ? 'Expand an agent to inspect cleaned output, pause updates, or follow the latest text.'
      : 'Start or resume work from Workflow or Plan to see current provider activity.',
    alert: Boolean(activityError || outputIssues),
  });
}

export function renderActivity(currentTerminals) {
  activityError = '';
  terminals.clear();
  for (const terminal of currentTerminals || []) terminals.set(terminal.id, terminal);
  const container = byId('activity-agents');
  const focused = document.activeElement;
  const restoreFocus = container.contains(focused);
  const cards = [];
  for (const terminal of terminals.values()) {
    const key = identity(terminal);
    let details = nodes.get(terminal.id);
    if (!details) {
      details = createCard(terminal);
      nodes.set(terminal.id, details);
    } else if (details.dataset.identity !== key || details._unavailable) {
      details._generation += 1;
    }
    details._unavailable = false;
    updateCard(details, terminal);
    cards.push(details);
  }
  for (const [terminalId, details] of nodes) {
    if (terminals.has(terminalId)) continue;
    if (!details._unavailable) {
      details._generation += 1;
      details._unavailable = true;
      const output = cardOutput(details);
      if (output) output.error = 'Terminal is unavailable; cached chunks are historical and incomplete.';
      updateCard(details, details._terminal || {id: terminalId});
    }
    cards.push(details);
  }
  cards.forEach((card, index) => {
    const current = container.children[index];
    if (current !== card) container.insertBefore(card, current || null);
  });
  while (container.children.length > cards.length) container.lastElementChild.remove();
  trimCaches();
  if (restoreFocus && focused.isConnected && document.activeElement !== focused) focused.focus({preventScroll: true});
  byId('activity-empty').hidden = container.children.length > 0;
  const retention = retentionNotice ? ' Oldest activity was evicted at the global retention limit.' : '';
  setText(byId('activity-status'), `${terminals.size} current · output chunks are not token counts or a guaranteed complete transcript.${retention}`);
  renderActivityOrientation();
}

export function openActivityTerminal(terminalId) {
  const details = nodes.get(terminalId);
  if (!details) return;
  details.open = true;
  void poll(details);
}

export function setActivityError(message) {
  activityError = message;
  setText(byId('activity-status'), message);
  renderActivityOrientation();
}

export function initActivity() {
  if (timer) return;
  timer = window.setInterval(pollOpen, 1000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) pollOpen();
  });
}
