import assert from 'node:assert/strict';

const dashboard = process.env.DASHBOARD_URL;
const upstream = process.env.UPSTREAM_URL;
const debugPort = process.env.CHROME_DEBUG_PORT;
const phase = process.env.ACCEPTANCE_PHASE;
let target;
for (let attempt = 0; attempt < 400; attempt++) {
  try {
    target = await fetch(`http://127.0.0.1:${debugPort}/json/new?about:blank`, {method: 'PUT'}).then((response) => response.json());
    break;
  } catch {
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
}
if (!target) throw new Error('Chrome DevTools endpoint did not become ready');
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, {once: true});
  socket.addEventListener('error', reject, {once: true});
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
    pending.set(id, {resolve, reject});
    socket.send(JSON.stringify({id, method, params}));
  });
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function evaluate(expression) {
  const response = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
  if (response.exceptionDetails) throw new Error(JSON.stringify(response.exceptionDetails));
  return response.result.value;
}
async function navigate(hash) {
  const url = `${dashboard}/${hash}`;
  const sameDocument = await evaluate(`location.href.split('#')[0] === ${JSON.stringify(url.split('#')[0])}`);
  if (sameDocument) {
    await send('Page.navigate', {url});
    await sleep(500);
    return;
  }
  const loaded = new Promise((resolve) => listeners.set('Page.loadEventFired', [resolve]));
  await send('Page.navigate', {url});
  await Promise.race([loaded, sleep(5000).then(() => { throw new Error(`Page load timeout: ${hash}`); })]);
  await sleep(500);
}
async function waitFor(expression, description = expression) {
  for (let attempt = 0; attempt < 300; attempt++) {
    if (await evaluate(expression)) return;
    await sleep(100);
  }
  const diagnostic = await evaluate(`({
    bootstrap: document.getElementById('bootstrap-status')?.textContent,
    workflow: document.getElementById('workflow-status')?.textContent,
    connection: document.getElementById('connection-status')?.textContent,
    readyState: document.readyState,
    visibility: document.visibilityState,
  })`);
  throw new Error(`Timed out waiting for ${description}: ${JSON.stringify(diagnostic)}`);
}
async function control(payload) {
  const response = await fetch(`${upstream}/control`, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  });
  assert.equal(response.status, 200);
}

await send('Page.enable');
await send('Page.addScriptToEvaluateOnNewDocument', {source: `
  Object.defineProperty(document, 'hidden', {value: false, configurable: true});
  Object.defineProperty(document, 'visibilityState', {value: 'visible', configurable: true});
`});
await send('Page.bringToFront');
await send('Runtime.enable');
await navigate('#workflow');
await waitFor(`document.getElementById('bootstrap-status')?.textContent.includes('synthesis')`, 'bootstrap synthesis state');
let state = await evaluate(`({
  bootstrap: document.getElementById('bootstrap-card').textContent,
  hostile: document.querySelectorAll('#bootstrap-card img').length,
  executed: window.__xss === 1,
  workflow: document.getElementById('workflow-status').textContent,
})`);
assert.match(state.bootstrap, /uncertain/);
assert.match(state.bootstrap, /Provider unavailable/);
assert.doesNotMatch(state.bootstrap, /Hidden product description/);
assert.equal(state.hostile, 0);
assert.equal(state.executed, false);
assert.doesNotMatch(state.workflow, /unavailable/i);

await navigate('#review');
await waitFor(`document.querySelectorAll('[data-review-current]').length === 2`, 'current and historical reviews');
state = await evaluate(`({
  status: document.getElementById('review-status').textContent,
  finding: document.querySelector('[data-review-current="true"] .finding-evidence').textContent,
  hostile: document.querySelectorAll('#review-view img').length,
  synthesis: document.querySelector('[data-review-current="true"] .review-synthesis').textContent,
  resolution: document.querySelector('[data-review-current="true"] .review-resolution')?.textContent || '',
})`);
assert.match(state.status, /1 current/);
assert.match(state.status, /1 historical/);
assert.match(state.finding, /<img src=x onerror=alert\(1\)>/);
assert.equal(state.hostile, 0);
assert.match(state.synthesis, /incomplete/);
assert.doesNotMatch(state.resolution, /approved/i);
await evaluate(`document.querySelector('#review-list .review-card summary').focus()`);
await send('Input.dispatchKeyEvent', {type: 'keyDown', key: ' ', code: 'Space', windowsVirtualKeyCode: 32, text: ' '});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: ' ', code: 'Space', windowsVirtualKeyCode: 32});
assert.equal(await evaluate(`document.activeElement === document.querySelector('#review-list .review-card summary')`), true);
assert.equal(await evaluate(`document.querySelector('#review-list .review-card').open`), true);

await navigate('#plan');
await waitFor(`document.querySelectorAll('#plan-items [data-plan-key]').length === 3`, 'three native plan items');
assert.match(await evaluate(`document.getElementById('plan-approval-status').textContent`), /not-approved/);
assert.equal(await evaluate(`document.querySelectorAll('#plan-view img').length`), 0);
await evaluate(`document.getElementById('plan-preview-button').click()`);
await waitFor(`document.getElementById('plan-preview-content').textContent.includes('set-blocked-by')`, 'native publication preview');
state = await evaluate(`document.getElementById('plan-preview-content').textContent`);
assert.match(state, /create-milestone/);
assert.match(state, /set-parent/);
assert.match(state, /not-attempted/);

await navigate('#agents');
await waitFor(`document.getElementById('agents-status').textContent.includes('1 current')`, 'exact current run');
assert.equal(await evaluate(`document.querySelector('#current-runs a').target`), '_blank');
assert.match(await evaluate(`document.querySelector('#current-runs a').rel`), /noopener/);
assert.match(await evaluate(`document.querySelector('#current-runs a').rel`), /noreferrer/);

await navigate('#progress');
await waitFor(`document.querySelectorAll('#delivery-project a').length > 0`, 'progress project link');
await navigate('#backlog');
await waitFor(`document.querySelectorAll('#backlog-groups a').length > 0`, 'backlog issue links');
state = await evaluate(`[...document.querySelectorAll('#delivery-project a, #backlog-groups a')].map((link) => ({target: link.target, rel: link.rel}))`);
assert.ok(state.length > 0);
for (const link of state) {
  assert.equal(link.target, '_blank');
  assert.match(link.rel, /noopener/);
  assert.match(link.rel, /noreferrer/);
}

await navigate('#history');
await waitFor(`document.querySelectorAll('#history-table tbody tr').length === 2`, 'history observations');
assert.match(await evaluate(`document.getElementById('history-status').textContent`), /baseline available/);
await navigate('#statistics');
await waitFor(`document.querySelectorAll('#parallelism-table tbody tr').length === 2`, 'statistics observations');
assert.match(await evaluate(`document.getElementById('statistics-status').textContent`), /current/);
assert.match(await evaluate(`document.getElementById('pr-ci-status').textContent`), /unavailable/i);
assert.match(await evaluate(`document.getElementById('usage-status').textContent`), /unavailable/i);

await control({fail_sessions: true});
await sleep(3800);
state = await evaluate(`({agents: document.getElementById('agents-status').textContent, review: document.getElementById('review-status').textContent})`);
assert.match(state.agents, /identities unverified/);
assert.match(state.review, /1 current/);
await control({fail_sessions: false});
await waitFor(`document.getElementById('agents-status').textContent.includes('1 current')`, 'CAO recovery');

await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
for (const view of ['workflow', 'plan', 'progress', 'history', 'backlog', 'agents', 'review', 'statistics']) {
  await navigate(`#${view}`);
  assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true, `mobile overflow in ${view}`);
}
await send('Emulation.clearDeviceMetricsOverride');
assert.equal(await evaluate(`window.__xss === 1`), false);
console.log(`PASS ${phase} cross-view acceptance`);
socket.close();
