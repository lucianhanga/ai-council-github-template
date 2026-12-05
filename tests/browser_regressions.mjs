import assert from 'node:assert/strict';

const dashboard = process.env.DASHBOARD_URL;
const upstream = process.env.UPSTREAM_URL;
const debugPort = process.env.CHROME_DEBUG_PORT;
let target;
for (let attempt = 0; attempt < 400; attempt++) {
  try {
    target = await fetch(`http://127.0.0.1:${debugPort}/json/new?about:blank`, { method: 'PUT' }).then((response) => response.json());
    break;
  } catch {
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
}
if (!target) throw new Error('Chrome DevTools endpoint did not become ready');
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, { once: true });
  socket.addEventListener('error', reject, { once: true });
});
let nextId = 0;
const pending = new Map();
const listeners = new Map();
socket.addEventListener('message', (event) => {
  const message = JSON.parse(event.data);
  if (message.id) {
    const entry = pending.get(message.id);
    if (!entry) return;
    pending.delete(message.id);
    if (message.error) entry.reject(new Error(JSON.stringify(message.error)));
    else entry.resolve(message.result);
  } else {
    for (const resolve of listeners.get(message.method) || []) resolve(message.params);
    listeners.delete(message.method);
  }
});
function send(method, params = {}) {
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function evaluate(expression) {
  const response = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (response.exceptionDetails) throw new Error(JSON.stringify(response.exceptionDetails));
  return response.result.value;
}
async function navigate(hash) {
  const url = `${dashboard}/${hash}`;
  const sameDocument = await evaluate(`location.href.split('#')[0] === ${JSON.stringify(url.split('#')[0])}`);
  if (sameDocument) {
    await send('Page.navigate', { url });
    await sleep(500);
    return;
  }
  const loaded = new Promise((resolve) => listeners.set('Page.loadEventFired', [resolve]));
  await send('Page.navigate', { url });
  await Promise.race([loaded, sleep(5000).then(() => { throw new Error('Browser regression page load timeout'); })]);
  await sleep(700);
}
async function control(payload) {
  const response = await fetch(`${upstream}/control`, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  });
  assert.equal(response.status, 200);
}
async function posts() {
  return fetch(`${upstream}/control`).then((response) => response.json()).then((state) => state.posts);
}

await send('Page.enable');
await send('Runtime.enable');
await navigate('#agents');
let state = await evaluate(`({status: document.getElementById('agents-status').textContent, text: document.getElementById('current-runs').textContent})`);
assert.match(state.status, /1 current/);
assert.match(state.text, /Latest response extracted by CAO; not a complete transcript\./);
console.log('PASS output availability and current identity');

for (const [mode, output, expected] of [
  ['last', '[PARTIAL RESPONSE]\npartial answer', /partial \(CAO marker\)/],
  ['last', '[NO RESPONSE]\nno answer', /No response detected by CAO/],
  ['full', 'rolling text', /rolling buffer; older output may be truncated/],
  ['full', '[PARTIAL RESPONSE]\nliteral rolling text', /rolling buffer; older output may be truncated/],
]) {
  await control({state: {output_mode: mode, output_text: output}});
  await sleep(3800);
  state = await evaluate(`document.querySelector('#terminals [data-role="output-state"]').textContent`);
  assert.match(state, expected);
}
await control({state: {output_mode: 'unknown-mode', output_text: 'received but unclassified'}});
await sleep(3800);
state = await evaluate(`({label: document.querySelector('#terminals [data-role="output-state"]').textContent, output: document.querySelector('#terminals pre code').textContent})`);
assert.match(state.label, /received, but its mode and completeness are unknown/);
assert.equal(state.output, 'received but unclassified');

await control({state: {output_mode: 'last', output_text: 'cached answer'}});
await sleep(3800);
await control({fail_output: true});
await sleep(3800);
state = await evaluate(`({label: document.querySelector('#terminals [data-role="output-state"]').textContent, output: document.querySelector('#terminals pre code').textContent})`);
assert.match(state.label, /showing the last successful read/);
assert.equal(state.output, 'cached answer');
await control({fail_output: false});
console.log('PASS CAO mode, marker scope, unknown mode, and cached-output labels');

await evaluate(`(async () => {
  const { renderDelivery } = await import('/delivery.js');
  renderDelivery({
    complete: true, freshness: 'fresh',
    project: {title: 'Delivery', url: 'https://github.com/users/login/projects/21'},
    iteration: null,
    counts: {total: 1, todo: 1, inProgress: 0, review: 0, blocked: 0, done: 0, unmapped: 0},
    items: [{itemId: 'item-1', number: 42, title: 'Linked issue', url: 'https://github.com/owner/name/issues/42', status: 'todo', statusName: 'Todo', iterationId: null, priority: null, estimate: null, parentUrl: null, blockedBy: [], issueState: 'OPEN', group: 'unscheduled'}],
    coverage: {}, errors: [], attention: [],
  }, {});
})()`);
state = await evaluate(`({
  agentTarget: document.querySelector('#current-runs a')?.target,
  agentRel: document.querySelector('#current-runs a')?.rel,
  delivery: [...document.querySelectorAll('#delivery-project a, #backlog-groups a')].map((link) => ({target: link.target, rel: link.rel})),
})`);
assert.equal(state.agentTarget, '_blank');
assert.ok(state.agentRel.includes('noopener') && state.agentRel.includes('noreferrer'));
assert.ok(state.delivery.length >= 2);
for (const link of state.delivery) {
  assert.equal(link.target, '_blank');
  assert.ok(link.rel.includes('noopener') && link.rel.includes('noreferrer'));
}
console.log('PASS GitHub links open new tab with opener/referrer protection');

await navigate('#review');
state = await evaluate(`({
  navigation: [...document.querySelectorAll('[data-view]')].map((node) => node.dataset.view),
  status: document.getElementById('review-status').textContent,
  current: document.querySelectorAll('[data-review-current="true"]').length,
  historical: document.querySelectorAll('[data-review-current="false"]').length,
  finding: document.querySelector('[data-review-current="true"] .finding-evidence')?.textContent,
  hostileNodes: document.querySelectorAll('#review-view img, #review-view a').length,
  synthesis: document.querySelector('[data-review-current="true"] .review-synthesis')?.textContent,
  escalation: document.querySelector('[data-review-current="true"] .review-escalation')?.textContent,
})`);
assert.deepEqual(state.navigation, ['workflow', 'progress', 'backlog', 'agents', 'review']);
assert.match(state.status, /1 current/);
assert.match(state.status, /1 historical/);
assert.equal(state.current, 1);
assert.equal(state.historical, 1);
assert.match(state.finding, /<img src=x onerror=alert\(1\)>/);
assert.equal(state.hostileNodes, 0);
assert.match(state.synthesis, /incomplete/);
assert.match(state.escalation, /required/i);
assert.equal(await evaluate(`document.querySelector('[data-review-current="false"] .finding-evidence').textContent.includes('browser evidence')`), true);

await evaluate(`(() => {
  const summary = document.querySelector('#review-list .review-card summary');
  summary.closest('details').open = false;
  summary.focus();
})()`);
await send('Input.dispatchKeyEvent', {type: 'keyDown', key: ' ', code: 'Space', windowsVirtualKeyCode: 32, text: ' '});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: ' ', code: 'Space', windowsVirtualKeyCode: 32});
assert.equal(await evaluate(`document.querySelector('#review-list .review-card').open`), true);
await sleep(3800);
assert.equal(await evaluate(`document.activeElement === document.querySelector('#review-list .review-card summary')`), true);
assert.equal(await evaluate(`document.querySelector('#review-list .review-card').open`), true);
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');

await evaluate(`(async () => {
  const { renderReviews } = await import('/review.js');
  renderReviews({schema: 1, errors: [], reviews: [{
    schema: 1, reviewId: 'a'.repeat(64), artifact: 'docs/architecture/current.md',
    artifactHash: 'b'.repeat(64), round: 2, current: true,
    createdAt: '2026-12-05T12:00:00Z', updatedAt: '2026-12-05T12:10:00Z',
    reviewers: [
      {provider: 'claude_code', runId: 'c'.repeat(64), status: 'complete', findings: [{id: 'shared', severity: 'high', evidence: 'Claude minority position', location: 'docs/architecture/current.md:3'}]},
      {provider: 'codex', runId: 'd'.repeat(64), status: 'complete', findings: [{id: 'other', severity: 'medium', evidence: 'Codex majority position', location: 'docs/architecture/current.md:3'}]},
    ],
    synthesis: {provider: 'kimi_cli', runId: 'e'.repeat(64), status: 'complete', agreement: [], disagreement: [{summary: 'Material storage disagreement', references: [{provider: 'claude_code', findingId: 'shared'}, {provider: 'codex', findingId: 'other'}]}], unresolved: []},
    escalation: {required: true, reason: 'Material disagreement', status: 'resolved'},
    resolution: {approver: 'human-owner', decision: 'changes-required', rationale: 'Resolve storage ownership before implementation', resolvedAt: '2026-12-05T12:20:00Z'},
  }]});
})()`);
state = await evaluate(`document.getElementById('review-list').textContent`);
assert.match(state, /Claude minority position/);
assert.match(state, /Codex majority position/);
assert.match(state, /Material storage disagreement/);
assert.match(state, /human-owner/);
assert.match(state, /changes-required/);
assert.match(state, /Resolve storage ownership/);
console.log('PASS architecture review view');

await evaluate(`(() => {
  window.reviewOriginalFetch = window.fetch;
  window.fetch = (input, options) => String(input).includes('/api/reviews')
    ? Promise.reject(new Error('forced review read failure'))
    : window.reviewOriginalFetch(input, options);
})()`);
await sleep(3800);
state = await evaluate(`({review: document.getElementById('review-status').textContent, agents: document.getElementById('agents-status').textContent})`);
assert.match(state.review, /unavailable/i);
assert.match(state.agents, /1 current/);
await evaluate(`window.fetch = window.reviewOriginalFetch`);
await sleep(3800);
assert.doesNotMatch(await evaluate(`document.getElementById('review-status').textContent`), /unavailable/i);
console.log('PASS review polling isolation');

await control({fail_sessions: true});
await sleep(3800);
state = await evaluate(`document.getElementById('agents-status').textContent`);
assert.match(state, /identities unverified/);
assert.match(state, /0 current/);
console.log('PASS total CAO outage marks identities unverified');
await control({fail_sessions: false});
await sleep(3800);
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /1 current/);

await control({fail_terminal: true});
await sleep(3800);
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /identities unverified/);
console.log('PASS partial CAO outage does not publish stale identity');
await control({fail_terminal: false});
await sleep(3800);

await navigate('#workflow');
await control({mode: '409'});
await evaluate(`(() => {
  const text = document.querySelector('#terminals textarea');
  text.value = 'ambiguous upstream response';
  text.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('#terminals form').requestSubmit();
})()`);
await sleep(600);
state = await evaluate(`({state: document.querySelector('#terminals .form-status').dataset.state, disabled: document.querySelector('#terminals button').disabled})`);
assert.equal(state.state, 'uncertain');
assert.equal(state.disabled, true);
assert.equal(await posts(), 1);
console.log('PASS upstream 4xx after dispatch is uncertain, not refused');

await evaluate(`(() => {
  const text = document.querySelector('#terminals textarea');
  text.value = 'edited after uncertainty';
  text.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('#terminals form').requestSubmit();
})()`);
await sleep(300);
assert.equal(await evaluate(`document.querySelector('#terminals .form-status').dataset.state`), 'uncertain');
assert.equal(await posts(), 1);
await evaluate(`(() => {
  const checkbox = document.querySelector('#terminals input[name="reconcile"]');
  checkbox.checked = true;
  checkbox.dispatchEvent(new Event('change', {bubbles: true}));
})()`);
assert.equal(await evaluate(`document.querySelector('#terminals button').disabled`), false);
await control({mode: 'normal'});
await evaluate(`document.querySelector('#terminals form').requestSubmit()`);
await sleep(600);
assert.equal(await evaluate(`document.querySelector('#terminals .form-status').dataset.state`), 'accepted');
assert.equal(await posts(), 2);
console.log('PASS reconciliation gates retry until explicitly acknowledged');

await fetch(`http://127.0.0.1:${debugPort}/json/close/${target.id}`);
socket.close();
