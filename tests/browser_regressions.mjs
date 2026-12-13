import assert from 'node:assert/strict';

import { createBrowser } from './browser_cdp.mjs';

const browser = await createBrowser();
const { evaluate, navigate, waitFor, waitForNextRequest, waitForNextResponse, sleep, send } = browser;
const upstream = process.env.UPSTREAM_URL;
async function control(payload) {
  const response = await fetch(`${upstream}/control`, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  });
  assert.equal(response.status, 200);
}
async function posts() {
  return fetch(`${upstream}/control`).then((response) => response.json()).then((state) => state.posts);
}

await navigate('#agents');
await waitFor(`document.getElementById('agents-status').textContent.includes('1 current')`, 'initial current agent readiness');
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
  await waitForNextRequest('/api/terminals/abc12345/output');
  await waitFor(`${expected}.test(document.querySelector('#terminals [data-role="output-state"]').textContent)`, 'CAO output mode update');
  state = await evaluate(`document.querySelector('#terminals [data-role="output-state"]').textContent`);
  assert.match(state, expected);
}
await control({state: {output_mode: 'unknown-mode', output_text: 'received but unclassified'}});
await waitFor(`document.querySelector('#terminals [data-role="output-state"]').textContent.includes('received, but its mode and completeness are unknown')`, 'unknown output mode update');
state = await evaluate(`({label: document.querySelector('#terminals [data-role="output-state"]').textContent, output: document.querySelector('#terminals pre code').textContent})`);
assert.match(state.label, /received, but its mode and completeness are unknown/);
assert.equal(state.output, 'received but unclassified');

await control({state: {output_mode: 'last', output_text: 'cached answer'}});
await waitFor(`document.querySelector('#terminals pre code').textContent === 'cached answer'`, 'cacheable output');
await control({fail_output: true});
await waitFor(`document.querySelector('#terminals [data-role="output-state"]').textContent.includes('showing the last successful read')`, 'cached output after read failure');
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

await navigate('#progress');
await waitFor(`document.getElementById('delivery-status').textContent.length > 0`, 'initial delivery render');
await evaluate(`(() => {
  window.deliveryMutations = {delivery: 0, backlog: 0};
  window.deliveryObservers = [
    ['delivery', document.getElementById('delivery-status')],
    ['backlog', document.getElementById('backlog-status')],
  ].map(([key, node]) => {
    const observer = new MutationObserver((records) => { window.deliveryMutations[key] += records.length; });
    observer.observe(node, {childList: true, characterData: true, subtree: true});
    return observer;
  });
})()`);
// Deliberate negative observation: unchanged content must not announce a mutation.
await sleep(6500);
state = await evaluate(`window.deliveryMutations`);
assert.equal(state.delivery, 0);
assert.equal(state.backlog, 0);
await evaluate(`(() => {
  window.deliveryOriginalFetch = window.fetch;
  window.fetch = (input, options) => String(input).includes('/api/delivery')
    ? Promise.reject(new Error('fresh acceptance outage'))
    : window.deliveryOriginalFetch(input, options);
})()`);
await waitFor(`document.getElementById('delivery-status').textContent.includes('error')`, 'fresh delivery error');
state = await evaluate(`({mutations: window.deliveryMutations, text: document.getElementById('delivery-status').textContent})`);
assert.ok(state.mutations.delivery > 0);
const failureMutations = state.mutations.delivery;
// Deliberate negative observation: an unchanged failure must not be re-announced.
await sleep(3800);
assert.equal(await evaluate(`window.deliveryMutations.delivery`), failureMutations);
await evaluate(`window.fetch = window.deliveryOriginalFetch`);
await waitFor(`!document.getElementById('delivery-status').textContent.includes('error')`, 'delivery recovery announcement');
assert.ok(await evaluate(`window.deliveryMutations.delivery`) > failureMutations);
await evaluate(`window.deliveryObservers.forEach((observer) => observer.disconnect())`);
console.log('PASS delivery live regions announce only meaningful transitions');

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
assert.deepEqual(state.navigation, ['workflow', 'plan', 'progress', 'history', 'backlog', 'agents', 'activity', 'review', 'statistics']);
assert.match(state.status, /1 current/);
assert.match(state.status, /1 historical/);
assert.equal(state.current, 1);
assert.equal(state.historical, 1);
assert.match(state.finding, /<img src=x onerror=alert\(1\)>/);
assert.equal(state.hostileNodes, 0);
assert.match(state.synthesis, /incomplete/);
assert.match(state.escalation, /required/i);
assert.equal(await evaluate(`document.querySelector('[data-review-current="false"] .finding-evidence').textContent.includes('browser evidence')`), true);
state = await evaluate(`document.querySelector('[data-review-current="true"] summary').textContent`);
assert.match(state, /1\/2 reviewers complete/);
assert.match(state, /1 finding/);
assert.match(state, /synthesis incomplete/);
assert.match(state, /resolution pending/);

await evaluate(`(() => {
  const summary = document.querySelector('#review-list .review-card summary');
  summary.closest('details').open = false;
  summary.focus();
})()`);
await send('Input.dispatchKeyEvent', {type: 'keyDown', key: ' ', code: 'Space', windowsVirtualKeyCode: 32, text: ' '});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: ' ', code: 'Space', windowsVirtualKeyCode: 32});
assert.equal(await evaluate(`document.querySelector('#review-list .review-card').open`), true);
await waitForNextResponse('/api/reviews');
await waitFor(`document.activeElement === document.querySelector('#review-list .review-card summary')`, 'review focus after polling');
assert.equal(await evaluate(`document.activeElement === document.querySelector('#review-list .review-card summary')`), true);
assert.equal(await evaluate(`document.querySelector('#review-list .review-card').open`), true);
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');

await evaluate(`(() => {
  const card = document.querySelector('[data-review-current="true"]');
  window.reviewStableBody = card.querySelector(':scope > div');
  const target = card.querySelector('.finding-evidence');
  const range = document.createRange();
  range.selectNodeContents(target);
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
  window.reviewExpectedSelection = selection.toString();
})()`);
await waitForNextResponse('/api/reviews');
await waitFor(`document.querySelector('[data-review-current="true"] > div') === window.reviewStableBody`, 'review body remains stable');
assert.equal(await evaluate(`document.querySelector('[data-review-current="true"] > div') === window.reviewStableBody`), true);
assert.equal(await evaluate(`window.getSelection().toString()`), await evaluate('window.reviewExpectedSelection'));
await evaluate(`(() => {
  const summary = document.querySelector('[data-review-current="true"] .artifact-details summary');
  summary.focus();
})()`);
await send('Input.dispatchKeyEvent', {type: 'keyDown', key: ' ', code: 'Space', windowsVirtualKeyCode: 32, text: ' '});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: ' ', code: 'Space', windowsVirtualKeyCode: 32});
await waitFor(`document.querySelector('[data-review-current="true"] .artifact-content')?.textContent.includes('Browser architecture fixture')`, 'on-demand artifact content');
assert.equal(await evaluate(`document.querySelector('[data-review-current="true"] .reviewer-card > h3') !== null`), true);
assert.equal(await evaluate(`document.querySelector('[data-review-current="true"] .finding-card > h4') !== null`), true);
assert.equal(await evaluate(`parseFloat(getComputedStyle(document.querySelector('[data-review-current="true"] .reviewer-card > h3')).marginBlockStart)`), 0);
assert.equal(await evaluate(`parseFloat(getComputedStyle(document.querySelector('[data-review-current="true"] .finding-card > h4')).marginBlockStart)`), 0);
assert.equal(await evaluate(`document.querySelectorAll('[data-review-current="true"] .artifact-details img, [data-review-current="true"] .artifact-details a').length`), 0);
assert.match(await evaluate(`document.querySelector('[data-review-current="true"] .artifact-content').textContent`), /<img src=x onerror=alert\(1\)>/);
assert.match(await evaluate(`document.querySelector('[data-review-current="true"] .artifact-content').textContent`), /<a href="https:\/\/example.invalid">literal links<\/a>/);
assert.equal(await evaluate(`document.querySelector('[data-review-current="true"] .artifact-status').getAttribute('role')`), 'status');
assert.equal(await evaluate(`document.querySelector('[data-review-current="true"] .artifact-status').getAttribute('aria-live')`), 'polite');
assert.equal(await evaluate(`document.querySelector('[data-review-current="true"] .artifact-status').getAttribute('aria-atomic')`), 'true');
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
await evaluate(`document.querySelector('[data-review-current="false"] .artifact-details').open = true`);
await waitFor(`document.querySelector('[data-review-current="false"] .artifact-status')?.textContent.includes('stale')`, 'stale artifact error');
await waitForNextResponse('/api/reviews');
await waitFor(`document.querySelector('[data-review-current="true"] .artifact-details').open`, 'current artifact remains open after polling');
assert.equal(await evaluate(`document.querySelector('[data-review-current="true"] .artifact-details').open`), true);
assert.match(await evaluate(`document.querySelector('[data-review-current="true"] .artifact-content').textContent`), /Browser architecture fixture/);
console.log('PASS artifact inspection and stable review polling');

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
await evaluate(`(() => {
  window.artifactOriginalFetch = window.fetch;
  window.artifactCalls = 0;
  window.artifactResponses = [
    '{bad',
    '{}',
    JSON.stringify({artifact: 'docs/architecture/current.md', artifactHash: '0'.repeat(64), content: 'wrong identity'}),
    JSON.stringify({artifact: 'docs/architecture/current.md', artifactHash: 'b'.repeat(64), content: 'Recovered exact artifact'}),
  ];
  window.fetch = (input, options) => String(input).includes('/api/review-artifact')
    ? Promise.resolve(new Response(window.artifactResponses[window.artifactCalls++], {status: 200, headers: {'Content-Type': 'application/json'}}))
    : window.artifactOriginalFetch(input, options);
  document.querySelector('#review-list .artifact-details').open = true;
})()`);
for (const expected of ['unavailable', 'unavailable', 'unavailable', 'Recovered exact artifact']) {
  if (expected === 'unavailable') {
    await waitFor(`document.querySelector('#review-list .artifact-status').textContent.includes('unavailable')`, 'invalid artifact response error');
  } else {
    await waitFor(`document.querySelector('#review-list .artifact-content').textContent.includes('Recovered exact artifact')`, 'valid artifact retry');
  }
  const status = await evaluate(`document.querySelector('#review-list .artifact-status').textContent`);
  assert.doesNotMatch(status, /SHA-256 undefined/);
  await evaluate(`document.querySelector('#review-list .artifact-details').open = false`);
  await evaluate(`document.querySelector('#review-list .artifact-details').open = true`);
}
assert.equal(await evaluate('window.artifactCalls'), 4);
await evaluate(`window.fetch = window.artifactOriginalFetch`);
console.log('PASS malformed artifact responses fail closed and retry');
state = await evaluate(`document.getElementById('review-list').textContent`);
assert.match(state, /Claude minority position/);
assert.match(state, /Codex majority position/);
assert.match(state, /Material storage disagreement/);
assert.match(state, /human-owner/);
assert.match(state, /changes-required/);
assert.match(state, /Resolve storage ownership/);
state = await evaluate(`document.querySelector('#review-list .review-card summary').textContent`);
assert.match(state, /2\/2 reviewers complete/);
assert.match(state, /2 findings/);
assert.match(state, /synthesis complete/);
assert.match(state, /changes-required/);
console.log('PASS architecture review view');

await evaluate(`(async () => {
  const { renderReviews } = await import('/review.js');
  window.reviewA = {
    schema: 1, reviewId: 'a'.repeat(64), artifact: 'docs/architecture/current.md',
    artifactHash: 'b'.repeat(64), round: 2, current: true,
    createdAt: '2026-12-05T12:00:00Z', updatedAt: '2026-12-05T12:10:00Z',
    reviewers: [
      {provider: 'claude_code', runId: 'c'.repeat(64), status: 'complete', findings: [{id: 'shared', severity: 'high', evidence: 'Claude minority position', location: 'docs/architecture/current.md:3'}]},
      {provider: 'codex', runId: 'd'.repeat(64), status: 'complete', findings: [{id: 'other', severity: 'medium', evidence: 'Codex majority position', location: 'docs/architecture/current.md:3'}]},
    ],
    synthesis: {provider: 'kimi_cli', runId: 'e'.repeat(64), status: 'complete', agreement: [], disagreement: [], unresolved: []},
    escalation: {required: false, reason: '', status: 'none'}, resolution: null,
  };
  window.reviewB = {
    ...window.reviewA,
    reviewId: 'f'.repeat(64), artifact: 'docs/architecture/other.md',
    createdAt: '2026-12-04T12:00:00Z', updatedAt: '2026-12-04T12:10:00Z',
  };
  renderReviews({schema: 1, errors: [], reviews: [window.reviewA, window.reviewB]});
  const card = document.querySelector('[data-review-id="${'a'.repeat(64)}"]');
  window.reviewReorderedBody = card.querySelector(':scope > div');
  const range = document.createRange();
  range.selectNodeContents(card.querySelector('.finding-evidence'));
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
  window.reviewReorderedSelection = selection.toString();
  card.querySelector(':scope > summary').focus();
  window.reviewB = {...window.reviewB, updatedAt: '2026-12-06T12:10:00Z'};
  renderReviews({schema: 1, errors: [], reviews: [window.reviewA, window.reviewB]});
})()`);
assert.equal(await evaluate(`document.querySelector('[data-review-id="${'a'.repeat(64)}"] > div') === window.reviewReorderedBody`), true);
assert.equal(await evaluate(`document.querySelector('[data-review-id="${'a'.repeat(64)}"] > summary') === document.activeElement`), true);
assert.equal(await evaluate(`window.getSelection().toString()`), await evaluate('window.reviewReorderedSelection'));
await evaluate(`(async () => {
  const { renderReviews } = await import('/review.js');
  renderReviews({schema: 1, errors: [], reviews: [window.reviewA]});
})()`);
await waitFor(`document.querySelector('[data-review-id="${'a'.repeat(64)}"] > summary') === document.activeElement`, 'review focus restored after removal');
assert.equal(await evaluate(`document.querySelector('[data-review-id="${'a'.repeat(64)}"] > div') === window.reviewReorderedBody`), true);
assert.equal(await evaluate(`document.querySelector('[data-review-id="${'a'.repeat(64)}"] > summary') === document.activeElement`), true);
assert.equal(await evaluate(`window.getSelection().toString()`), await evaluate('window.reviewReorderedSelection'));
console.log('PASS review reorder and removal preserve reading context');

await evaluate(`(() => {
  window.reviewOriginalFetch = window.fetch;
  window.fetch = (input, options) => String(input).includes('/api/reviews')
    ? Promise.reject(new Error('forced review read failure'))
    : window.reviewOriginalFetch(input, options);
})()`);
await waitFor(`document.getElementById('review-status').textContent.toLowerCase().includes('unavailable')`, 'review failure is isolated');
state = await evaluate(`({review: document.getElementById('review-status').textContent, agents: document.getElementById('agents-status').textContent})`);
assert.match(state.review, /unavailable/i);
assert.match(state.agents, /1 current/);
await evaluate(`window.fetch = window.reviewOriginalFetch`);
await waitFor(`!document.getElementById('review-status').textContent.toLowerCase().includes('unavailable')`, 'review polling recovery');
assert.doesNotMatch(await evaluate(`document.getElementById('review-status').textContent`), /unavailable/i);
console.log('PASS review polling isolation');

await control({fail_sessions: true});
await waitFor(`document.getElementById('agents-status').textContent.includes('identities unverified')`, 'total CAO outage');
state = await evaluate(`document.getElementById('agents-status').textContent`);
assert.match(state, /identities unverified/);
assert.match(state, /0 current/);
console.log('PASS total CAO outage marks identities unverified');
await control({fail_sessions: false});
await waitFor(`document.getElementById('agents-status').textContent.includes('1 current')`, 'CAO recovery after session outage');
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /1 current/);

await control({fail_terminal: true});
await waitFor(`document.getElementById('agents-status').textContent.includes('identities unverified')`, 'partial CAO outage');
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /identities unverified/);
console.log('PASS partial CAO outage does not publish stale identity');
await control({fail_terminal: false});
await waitFor(`document.getElementById('agents-status').textContent.includes('1 current')`, 'CAO recovery after terminal outage');

await navigate('#workflow');
await control({mode: '409'});
await evaluate(`(() => {
  const text = document.querySelector('#terminals textarea');
  text.value = 'ambiguous upstream response';
  text.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('#terminals form').requestSubmit();
})()`);
await waitFor(`document.querySelector('#terminals .form-status').dataset.state === 'uncertain'`, 'uncertain upstream response');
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
// Deliberate negative observation: an unacknowledged uncertain result must not retry.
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
await waitFor(`document.querySelector('#terminals .form-status').dataset.state === 'accepted'`, 'accepted reconciled retry');
assert.equal(await evaluate(`document.querySelector('#terminals .form-status').dataset.state`), 'accepted');
assert.equal(await posts(), 2);
console.log('PASS reconciliation gates retry until explicitly acknowledged');

try {
await evaluate(`(async () => {
  window.activityOriginalFetch = window.fetch;
  window.activityIdentity = {id: 'abc12345', sessionName: 'cao-demo', session_incarnation_id: 'inc-1', provider: 'kimi_cli', worktree: '/workspace', status: 'processing'};
  window.activityBase64 = (bytes) => {
    let binary = '';
    for (const byte of bytes) binary += String.fromCharCode(byte);
    return btoa(binary);
  };
  window.activityEncode = (text) => window.activityBase64(new TextEncoder().encode(text));
  window.activityChunks = [window.activityEncode('Hello 🚀'), window.activityEncode('<img src=x onerror=alert(1)> next')];
  window.activityRangeCalls = [];
  window.activityHold = '';
  window.fetch = (input, options = {}) => {
    const path = String(input);
    const {worktree, working_directory, ...requestedIdentity} = window.activityIdentity;
    if (path === '/api/sessions') {
      return new Promise((resolve, reject) => {
        window.activityMainRelease = () => {
          window.activityMainRelease = null;
          resolve(new Response('[]', {status: 200, headers: {'Content-Type': 'application/json'}}));
        };
        options.signal?.addEventListener('abort', () => {
          window.activityMainRelease = null;
          reject(options.signal.reason);
        }, {once: true});
      });
    }
    if (path === '/api/terminals/abc12345/working-directory') {
      return Promise.resolve(new Response(JSON.stringify({working_directory: window.activityIdentity.worktree}), {status: 200}));
    }
    if (path === '/api/terminals/abc12345') {
      const response = () => new Response(JSON.stringify(requestedIdentity), {status: 200});
      if (window.activityHold === 'terminal') return new Promise((resolve) => { window.activityReleaseTerminal = () => resolve(response()); });
      return Promise.resolve(response());
    }
    if (path.startsWith('/api/terminals/abc12345/output/range')) {
      window.activityRangeCalls.push(path);
      const data = window.activityChunks.shift() || '';
      const offset = Number(new URLSearchParams(path.split('?')[1]).get('offset'));
      const response = () => new Response(JSON.stringify({terminal_id: 'abc12345', offset, bytesRead: atob(data).length, size: offset + atob(data).length, dataBase64: data}), {status: 200});
      if (window.activityOnRange) window.activityOnRange();
      if (window.activityHold === 'range') return new Promise((resolve) => { window.activityReleaseRange = () => resolve(response()); });
      return Promise.resolve(response());
    }
    return window.activityOriginalFetch(input, options);
  };
  const { renderActivity, openActivityTerminal } = await import('/activity.js');
  window.activityRender = renderActivity;
  window.activityOpen = openActivityTerminal;
  renderActivity([window.activityIdentity]);
})()`);
await waitFor(`typeof window.activityMainRelease === 'function'`, 'application CAO polling paused for direct Activity fixtures');
await navigate('#activity');
state = await evaluate(`({href: document.getElementById('activity-workflow-link').getAttribute('href'), text: document.getElementById('activity-workflow-link').textContent})`);
assert.equal(state.href, '#workflow');
assert.match(state.text, /lifecycle events and follow-up communication states/);
await evaluate(`(() => {
  const details = document.querySelector('[data-activity-id="abc12345"]');
  details.querySelector('summary').focus();
  details.open = true;
  details.dispatchEvent(new Event('toggle'));
})()`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"] pre')?.textContent.includes('Hello 🚀')`, 'first live output chunk');
assert.match(await evaluate(`document.querySelector('[data-activity-id="abc12345"] .activity-state').textContent`), /processing/i);
assert.match(await evaluate(`document.getElementById('activity-view').textContent`), /not token counts/i);
await evaluate(`(() => {
  window.activityHold = 'terminal';
  window.activityRangeCallsBeforePause = window.activityRangeCalls.length;
  window.activityOpen('abc12345');
})()`);
await waitFor(`typeof window.activityReleaseTerminal === 'function'`, 'delayed terminal read before pause');
await evaluate(`(() => {
  document.querySelector('[data-activity-id="abc12345"] .activity-pause').click();
  window.activityReleaseTerminal();
})()`);
assert.equal(await evaluate(`document.querySelector('[data-activity-id="abc12345"] .activity-pause').getAttribute('aria-pressed')`), 'true');
// Deliberate negative observation: paused output must not trigger a range read.
await sleep(400);
assert.equal(await evaluate(`document.querySelector('[data-activity-id="abc12345"] pre').textContent.includes('next')`), false);
assert.equal(await evaluate(`window.activityRangeCalls.length`), await evaluate(`window.activityRangeCallsBeforePause`));
await evaluate(`(() => {
  window.activityHold = '';
  window.activityReleaseTerminal = null;
  document.querySelector('[data-activity-id="abc12345"] .activity-pause').click();
})()`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"] pre')?.textContent.includes('next')`, 'resume catches up output');
assert.equal(await evaluate(`document.querySelectorAll('[data-activity-id="abc12345"] img').length`), 0);
for (const selector of ['.activity-pause', '.activity-follow', 'pre']) {
  await evaluate(`(() => {
    const card = document.querySelector('[data-activity-id="abc12345"]');
    const control = card.querySelector(${JSON.stringify(selector)});
    control.focus();
    if (${JSON.stringify(selector)} === 'pre') {
      const range = document.createRange();
      range.setStart(control.firstChild, 0);
      range.setEnd(control.firstChild, 5);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    window.activityRender([window.activityIdentity]);
  })()`);
  assert.equal(await evaluate(`document.activeElement === document.querySelector('[data-activity-id="abc12345"] ${selector}')`), true);
  if (selector === 'pre') assert.equal(await evaluate(`window.getSelection().toString()`), 'Hello');
}
await evaluate(`window.activityChunks = [window.activityEncode(' appended')]`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"] pre')?.textContent.includes('appended')`, 'append during output selection');
assert.equal(await evaluate(`window.getSelection().toString()`), 'Hello');
assert.equal(await evaluate(`document.activeElement === document.querySelector('[data-activity-id="abc12345"] pre')`), true);
console.log('PASS activity focus and selection survive unchanged and appended refreshes');

await evaluate(`(() => {
  window.activityHold = 'range';
  window.activityChunks = [window.activityEncode('stale old incarnation')];
  window.activityOpen('abc12345');
})()`);
await waitFor(`typeof window.activityReleaseRange === 'function'`, 'delayed old output response');
await evaluate(`(() => {
  window.activityIdentity = {...window.activityIdentity, session_incarnation_id: 'inc-2'};
  window.activityChunks = [window.activityEncode('new incarnation')];
  window.activityRender([window.activityIdentity]);
  document.querySelector('[data-activity-id="abc12345"] .activity-pause').click();
  window.activityReleaseRange();
})()`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"]').dataset.identity.includes('inc-2')`, 'replacement identity rendered');
state = await evaluate(`({text: document.querySelector('[data-activity-id="abc12345"] pre').textContent, identity: document.querySelector('[data-activity-id="abc12345"]').dataset.identity})`);
assert.doesNotMatch(state.text, /stale old incarnation/);
assert.match(state.identity, /inc-2/);
await evaluate(`(() => {
  window.activityHold = '';
  window.activityReleaseRange = null;
  document.querySelector('[data-activity-id="abc12345"] .activity-pause').click();
})()`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"] pre')?.textContent === 'new incarnation'`, 'replacement resets live output');
assert.doesNotMatch(await evaluate(`document.querySelector('[data-activity-id="abc12345"] pre').textContent`), /Hello/);
console.log('PASS delayed old response cannot overwrite replacement');

await evaluate(`(() => {
  window.activityHold = 'terminal';
  window.activityChunks = [window.activityEncode('stale unavailable output')];
  window.activityOpen('abc12345');
})()`);
await waitFor(`typeof window.activityReleaseTerminal === 'function'`, 'delayed unavailable terminal response');
await evaluate(`(() => {
  window.activityRender([]);
  window.activityReleaseTerminal();
})()`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"]').textContent.toLowerCase().includes('unavailable')`, 'delayed unavailable terminal');
state = await evaluate(`document.querySelector('[data-activity-id="abc12345"]').textContent`);
assert.match(state, /unavailable/i);
assert.doesNotMatch(state, /stale unavailable output/);
await evaluate(`(() => { window.activityHold = ''; window.activityReleaseTerminal = null; })()`);
console.log('PASS delayed response cannot clear unavailable state');

for (const character of ['é', '€', '🚀']) {
  await evaluate(`(() => {
    const prefix = new TextEncoder().encode('a'.repeat(16383));
    const suffix = new TextEncoder().encode(${JSON.stringify(character)} + 'Z');
    const bytes = new Uint8Array(prefix.length + suffix.length);
    bytes.set(prefix);
    bytes.set(suffix, prefix.length);
    window.activityIdentity = {...window.activityIdentity, session_incarnation_id: 'utf8-' + ${JSON.stringify(character)}};
    window.activityChunks = [window.activityBase64(bytes.slice(0, 16384)), window.activityBase64(bytes.slice(16384))];
    window.activityRangeCalls = [];
    window.activityRender([window.activityIdentity]);
    window.activityOpen('abc12345');
  })()`);
  await waitFor(`document.querySelector('[data-activity-id="abc12345"] pre')?.textContent.endsWith(${JSON.stringify(character + 'Z')})`, 'split UTF-8 character ' + character);
  state = await evaluate(`({text: document.querySelector('[data-activity-id="abc12345"] pre').textContent, calls: window.activityRangeCalls})`);
  assert.equal(state.text.includes('\uFFFD'), false);
  assert.ok(state.calls.some((path) => path.includes('offset=16384')));
  assert.ok(state.calls.every((path) => !path.includes('offset=16386')));
}
console.log('PASS split 2-, 3-, and 4-byte UTF-8 characters preserve exact cursors');

await evaluate(`(() => {
  window.activityIdentity = {...window.activityIdentity, sessionName: 'cao-demo', session_incarnation_id: 'race-old', provider: 'kimi_cli', worktree: '/workspace'};
  window.activityChunks = [window.activityEncode('server-side replacement bytes')];
  window.activityOnRange = () => {
    window.activityIdentity = {...window.activityIdentity, session_incarnation_id: 'race-new'};
  };
  window.activityRender([window.activityIdentity]);
  window.activityOpen('abc12345');
})()`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"]').textContent.toLowerCase().includes('terminal identity changed')`, 'identity change after range response');
state = await evaluate(`document.querySelector('[data-activity-id="abc12345"]').textContent`);
assert.doesNotMatch(state, /server-side replacement bytes/);
assert.match(state, /identity changed|race-new/i);
await evaluate(`(() => {
  window.activityOnRange = null;
  window.activityRender([window.activityIdentity]);
})()`);
console.log('PASS server identity is revalidated after every byte-range response');

await evaluate(`(() => {
  window.activityIdentity = {...window.activityIdentity, sessionName: '', session_incarnation_id: '', provider: '', worktree: '/workspace'};
  window.activityChunks = [window.activityEncode('must not be read')];
  window.activityRangeCalls = [];
  window.activityRender([window.activityIdentity]);
  window.activityOpen('abc12345');
})()`);
// Deliberate negative observation: incomplete identity must not trigger an output read.
await sleep(400);
assert.equal(await evaluate(`window.activityRangeCalls.length`), 0);
assert.match(await evaluate(`document.querySelector('[data-activity-id="abc12345"] .activity-state').textContent`), /incomplete terminal identity/i);
console.log('PASS incomplete terminal identity fails closed before reading output');

await evaluate(`(async () => {
  const {activityCacheStats} = await import('/activity.js');
  window.activityCacheStats = activityCacheStats;
  for (let index = 0; index < 25; index += 1) {
    const terminal = {
      id: index.toString(16).padStart(8, '0'), sessionName: 'cao-cache-' + index,
      session_incarnation_id: 'cache-' + index, provider: 'kimi_cli', worktree: '/workspace', status: 'completed',
    };
    window.activityRender([terminal]);
    window.activityRender([]);
  }
})()`);
state = await evaluate(`({cards: document.querySelectorAll('.activity-card').length, cache: window.activityCacheStats()})`);
assert.ok(state.cards <= 20, JSON.stringify(state));
assert.ok(state.cache.identities <= 20, JSON.stringify(state));
assert.ok(state.cache.characters <= 1000000, JSON.stringify(state));
console.log('PASS activity DOM, identities, and retained characters have global bounds');

await evaluate(`(() => {
  window.activityIdentity = {id: 'abc12345', sessionName: 'cao-demo', session_incarnation_id: 'follow-final', provider: 'kimi_cli', worktree: '/workspace', status: 'processing'};
  window.activityChunks = [window.activityEncode('scroll-line\\n'.repeat(100))];
  window.activityRender([window.activityIdentity]);
  window.activityOpen('abc12345');
})()`);
await waitFor(`document.querySelector('[data-activity-id="abc12345"] pre')?.textContent.endsWith('scroll-line\\n')`, 'scrollable live output');
await evaluate(`(() => {
  const pane = document.querySelector('[data-activity-id="abc12345"] pre');
  pane.scrollTop = 0;
  pane.dispatchEvent(new Event('scroll'));
})()`);
assert.equal(await evaluate(`document.querySelector('[data-activity-id="abc12345"] .activity-follow').checked`), false);
await evaluate(`document.querySelector('[data-activity-id="abc12345"] .activity-follow').click()`);
assert.equal(await evaluate(`document.querySelector('[data-activity-id="abc12345"] .activity-follow').checked`), true);
assert.equal(await evaluate(`(() => { const pane = document.querySelector('[data-activity-id="abc12345"] pre'); return pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 8; })()`), true);
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
console.log('PASS live activity chunks, pause/resume, follow scrolling, identity replacement, and accessibility');
await evaluate(`window.fetch = window.activityOriginalFetch`);
} finally {
  await evaluate(`(() => {
    window.activityHold = '';
    if (window.activityReleaseTerminal) window.activityReleaseTerminal();
    if (window.activityReleaseRange) window.activityReleaseRange();
    if (window.activityMainRelease) window.activityMainRelease();
    if (window.activityOriginalFetch) window.fetch = window.activityOriginalFetch;
  })()`).catch(() => {});
}
await navigate('#workflow');

try {
await evaluate(`(() => {
  window.lifecycleOriginalFetch = window.fetch;
  window.e2eBootstrapModel = {schema: 1, stage: 'not-started', status: 'not-started', error: null, name: '', artifacts: {}, sessions: {}, runs: {}};
  window.e2eJobs = [];
  window.e2eLifecyclePosts = [];
  window.e2eNext = {issue: 'owner/repo#42', key: 'DOC-001', change: 'add-feature', revision: 'abc', title: 'Feature', reviewEligible: false, implementationRunId: null};
  window.e2eJob = (type, status, stage) => ({
    schema: 1, jobId: '1'.repeat(32), type, status, stage,
    evidence: {reviewId: 'a'.repeat(64), approver: 'human', rationale: 'Reviewed exact evidence'},
    idempotencyKey: 'run-0001', error: null,
    createdAt: '2026-12-09T12:00:00Z', updatedAt: '2026-12-09T12:00:00Z',
    events: [
      {at: '2026-12-09T12:00:00Z', status: 'accepted', stage: 'initiated', kind: 'submission'},
      {at: '2026-12-09T12:00:01Z', status, stage, kind: 'transition', evidenceRef: 'runId:' + 'b'.repeat(64)},
    ],
  });
  window.fetch = (input, options = {}) => {
    const path = String(input);
    if (path === '/api/bootstrap') return Promise.resolve(new Response(JSON.stringify(window.e2eBootstrapModel), {status: 200}));
    if (path === '/api/lifecycle/next') return Promise.resolve(new Response(JSON.stringify(window.e2eNext), {status: 200}));
    if (path === '/api/lifecycle/automation' && options.method === 'POST') {
      const request = JSON.parse(options.body);
      window.e2eLifecyclePosts.push(request);
      const job = window.e2eJob(request.action, 'completed', 'launched');
      if (request.action === 'implement') {
        job.evidence.runId = 'b'.repeat(64);
        window.e2eNext = {...window.e2eNext, reviewEligible: true, implementationRunId: job.evidence.runId};
      }
      window.e2eJobs = [job];
      return Promise.resolve(new Response(JSON.stringify(job), {status: 202}));
    }
    if (path === '/api/lifecycle/jobs' && (!options.method || options.method === 'GET')) {
      return Promise.resolve(new Response(JSON.stringify({schema: 1, jobs: window.e2eJobs}), {status: 200}));
    }
    if (path === '/api/lifecycle/jobs' && options.method === 'POST') {
      const request = JSON.parse(options.body);
      window.e2eLifecyclePosts.push(request);
      const job = window.e2eJob('bootstrap-' + request.action, 'accepted', 'initiated');
      window.e2eJobs = [job];
      if (request.action === 'run') {
        window.e2eBootstrapModel = {
          ...window.e2eBootstrapModel, name: request.payload.name,
          stage: 'awaiting-approval', status: 'waiting-approval', reviewId: 'a'.repeat(64),
        };
        job.status = 'waiting-approval';
        job.stage = 'awaiting-approval';
      } else {
        window.e2eBootstrapModel = {...window.e2eBootstrapModel, stage: 'complete', status: 'complete'};
        job.status = 'completed';
        job.stage = 'complete';
      }
      return Promise.resolve(new Response(JSON.stringify(job), {status: 202}));
    }
    return window.lifecycleOriginalFetch(input, options);
  };
})()`);
await waitFor(`!document.getElementById('bootstrap-run-form').hidden`, 'bootstrap run form');
await evaluate(`(() => {
  document.getElementById('bootstrap-run-name').value = 'Post-it Wall';
  document.getElementById('bootstrap-run-description').value = 'A local visual note wall';
  document.getElementById('bootstrap-run-form').requestSubmit();
})()`);
await waitFor(`document.getElementById('lifecycle-action-status').textContent.includes('Accepted')`, 'bootstrap UI start accepted');
await waitFor(`!document.getElementById('bootstrap-approve-form').hidden`, 'bootstrap approval form');
await evaluate(`(() => {
  document.getElementById('bootstrap-approver').value = 'human';
  document.getElementById('bootstrap-rationale').value = 'Reviewed exact evidence';
  document.getElementById('bootstrap-approve-form').requestSubmit();
})()`);
await waitFor(`document.getElementById('lifecycle-jobs').textContent.includes('completed')`, 'bootstrap UI approval completed');
state = await evaluate(`({
  posts: window.e2eLifecyclePosts.map((entry) => entry.action),
  reviewId: window.e2eLifecyclePosts[1]?.payload.reviewId,
  runFormHidden: document.getElementById('bootstrap-run-form').hidden,
  jobs: document.getElementById('lifecycle-jobs').textContent,
})`);
assert.deepEqual(state.posts, ['run', 'approve']);
assert.equal(state.reviewId, 'a'.repeat(64));
assert.equal(state.runFormHidden, true);
assert.match(state.jobs, /completed/);
console.log('PASS complete bootstrap UI lifecycle');
await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details summary').focus()`);
await send('Input.dispatchKeyEvent', {type: 'keyDown', key: ' ', code: 'Space', windowsVirtualKeyCode: 32, text: ' '});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: ' ', code: 'Space', windowsVirtualKeyCode: 32});
assert.equal(await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details').open`), true);
assert.match(await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details').textContent`), /submission/);
assert.match(await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details').textContent`), /transition/);
assert.match(await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details').textContent`), /runId:bbbb/);
assert.doesNotMatch(await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details').textContent`), /Reviewed exact evidence/);
await evaluate(`(async () => {
  window.e2eJobs[0] = {
    ...window.e2eJobs[0],
    updatedAt: '2026-12-09T12:00:02Z',
    events: [...window.e2eJobs[0].events, {at: '2026-12-09T12:00:02Z', status: 'completed', stage: 'complete', kind: 'recovery'}],
  };
  const { renderLifecycleJobs } = await import('/lifecycle.js');
  renderLifecycleJobs({schema: 1, jobs: window.e2eJobs});
})()`);
assert.equal(await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details').open`), true);
assert.equal(await evaluate(`document.activeElement === document.querySelector('#lifecycle-jobs .lifecycle-job details summary')`), true);
assert.match(await evaluate(`document.querySelector('#lifecycle-jobs .lifecycle-job details').textContent`), /recovery/);
console.log('PASS accessible lifecycle event history preserves open focus during updates');
await evaluate(`(async () => {
  const recovery = window.e2eJob('bootstrap-run', 'uncertain', 'synthesis');
  recovery.jobId = '2'.repeat(32);
  recovery.worker = 'dashboard';
  recovery.idempotencyKey = 'original-run-0001';
  recovery.requestEvidence = {name: 'Post-it Wall', descriptionHash: 'c'.repeat(64)};
  window.e2eJobs = [recovery];
  const { renderLifecycleJobs } = await import('/lifecycle.js');
  renderLifecycleJobs({schema: 1, jobs: window.e2eJobs});
  document.getElementById('bootstrap-resume-button').click();
})()`);
await waitFor(`window.e2eLifecyclePosts.length === 3`, 'bootstrap exact recovery submission');
state = await evaluate(`window.e2eLifecyclePosts[2]`);
assert.equal(state.action, 'resume');
assert.equal(state.idempotencyKey, 'original-run-0001');
assert.equal(state.payload.recoveryJobId, '2'.repeat(32));
assert.equal(state.payload.recoveryKey, 'original-run-0001');
assert.deepEqual(state.payload.recoveryEvidence, {name: 'Post-it Wall', descriptionHash: 'c'.repeat(64)});
console.log('PASS bootstrap exact recovery UI lifecycle');
await navigate('#plan');
await waitFor(`document.getElementById('next-eligible').textContent.includes('owner/repo#42')`, 'next eligible issue');
assert.equal(await evaluate(`document.querySelector('#automation-form button[value="review"]').disabled`), true);
assert.match(await evaluate(`document.getElementById('next-eligible').textContent`), /exact implementation run/i);
await evaluate(`document.querySelector('#automation-form button[value="implement"]').click()`);
await waitFor(`document.getElementById('automation-action-status').textContent.includes('implement')`, 'implementation accepted');
await waitFor(`!document.querySelector('#automation-form button[value="review"]').disabled`, 'review eligibility after implementation');
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
await evaluate(`document.querySelector('#automation-form button[value="review"]').focus()`);
await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, text: '\r'});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
await waitFor(`document.getElementById('automation-action-status').textContent.includes('review')`, 'review accepted through keyboard');
state = await evaluate(`window.e2eLifecyclePosts.slice(-2).map((entry) => ({action: entry.action, issue: entry.issue, change: entry.change}))`);
assert.deepEqual(state, [
  {action: 'implement', issue: 'owner/repo#42', change: 'add-feature'},
  {action: 'review', issue: 'owner/repo#42', change: 'add-feature'},
]);
console.log('PASS implementation and review UI lifecycle');
await evaluate(`window.fetch = window.lifecycleOriginalFetch`);
} finally {
  await evaluate(`if (window.lifecycleOriginalFetch) window.fetch = window.lifecycleOriginalFetch`).catch(() => {});
}

await waitFor(`document.getElementById('bootstrap-status')?.textContent.includes('awaiting-approval')`, 'bootstrap status card');
assert.match(await evaluate(`document.getElementById('bootstrap-status').textContent`), /waiting-approval/);
assert.doesNotMatch(await evaluate(`document.getElementById('bootstrap-card').textContent`), /Hidden product description/);
assert.equal(await evaluate(`document.getElementById('bootstrap-review-link').hidden`), false);
assert.equal(await evaluate(`document.getElementById('bootstrap-review-link').href.endsWith('#review')`), true);
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
console.log('PASS bootstrap status card');

await navigate('#workflow');
try {
await evaluate(`(() => {
  window.e2eOriginalFetch = window.fetch;
  window.e2eWorkflowCalls = 0;
  window.e2eWorkflow = {
    stages: [
      {id: 'D0', kind: 'discovery', status: 'done', owner: 'human', artifacts: [], dependsOn: []},
      {id: 'D1', kind: 'architecture', status: 'in-progress', owner: 'council', artifacts: [], dependsOn: ['D0']},
    ],
    handoffs: [], gates: [], checks: [],
  };
  window.fetch = (input, options) => {
    if (String(input).includes('/api/workflow')) {
      window.e2eWorkflowCalls += 1;
      return Promise.resolve(new Response(JSON.stringify(window.e2eWorkflow), {status: 200, headers: {'Content-Type': 'application/json'}}));
    }
    return window.e2eOriginalFetch(input, options);
  };
})()`);
await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 2`, 'workflow polling fixtures');
await evaluate(`(() => {
  const d0 = document.querySelector('[data-workflow-key="stage-D0"]');
  const d1 = document.querySelector('[data-workflow-key="stage-D1"]');
  d0.open = true;
  d1.open = true;
  d0.querySelector('summary').focus();
  window.e2eSurvivingNode = d0;
  window.e2eWorkflow.stages = [window.e2eWorkflow.stages[0]];
})()`);
await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 1`, 'workflow node removal');
assert.equal(await evaluate(`document.querySelector('[data-workflow-key="stage-D0"]') === window.e2eSurvivingNode`), true);
assert.equal(await evaluate(`window.e2eSurvivingNode.open`), true);
const workflowPoint = await evaluate(`(() => {
  const summary = document.querySelector('[data-workflow-key="stage-D0"] summary');
  summary.scrollIntoView();
  const rect = summary.getBoundingClientRect();
  return {x: rect.x + 8, y: rect.y + 8};
})()`);
await send('Input.dispatchMouseEvent', {type: 'mousePressed', ...workflowPoint, button: 'left', clickCount: 1});
await send('Input.dispatchMouseEvent', {type: 'mouseReleased', ...workflowPoint, button: 'left', clickCount: 1});
await evaluate(`document.querySelector('[data-workflow-key="stage-D0"]').open = true`);
await waitFor(`document.activeElement === window.e2eSurvivingNode.querySelector('summary')`, 'workflow surviving focus');
await evaluate(`window.e2eWorkflow.stages = [
  window.e2eWorkflow.stages[0],
  {id: 'D1', kind: 'architecture', status: 'in-progress', owner: 'council', artifacts: [], dependsOn: ['D0']},
]`);
await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 2`, 'workflow node re-addition');
assert.equal(await evaluate(`document.querySelector('[data-workflow-key="stage-D1"]').open`), false);
assert.equal(await evaluate(`document.querySelector('[data-workflow-key="stage-D0"]') === window.e2eSurvivingNode`), true);
assert.equal(await evaluate(`document.activeElement === window.e2eSurvivingNode.querySelector('summary')`), true);
console.log('PASS workflow pruning and surviving focus');

await evaluate(`(() => {
  window.caoHoldOriginalFetch = window.fetch;
  window.caoHoldActive = true;
  window.fetch = (input, options) => {
    if (String(input) === '/api/terminals/abc12345' && window.caoHoldActive) {
      return new Promise((resolve) => {
        window.caoHoldRelease = () => resolve(new Response(JSON.stringify({
          id: 'abc12345', status: 'completed', provider: 'kimi_cli', session_name: 'cao-demo',
          session_incarnation_id: 'follow-final', status_generation: 7, output_generation: 3,
        }), {status: 200, headers: {'Content-Type': 'application/json'}}));
      });
    }
    return window.caoHoldOriginalFetch(input, options);
  };
  window.e2eWorkflow.stages.push({id: 'D2', kind: 'planning', status: 'pending', owner: 'council', artifacts: [], dependsOn: ['D1']});
})()`);
await waitFor(`typeof window.caoHoldRelease === 'function'`, 'held CAO terminal request');
await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 3`, 'workflow first update while CAO terminal is pending');
await evaluate(`window.e2eWorkflow.stages.push({id: 'D3', kind: 'implementation', status: 'pending', owner: 'council', artifacts: [], dependsOn: ['D2']})`);
await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 4`, 'workflow second update while the same CAO terminal remains pending');
await evaluate(`(() => {
  window.caoHoldActive = false;
  window.caoHoldRelease();
  window.fetch = window.caoHoldOriginalFetch;
  window.e2eWorkflow.stages = window.e2eWorkflow.stages.slice(0, 2);
})()`);
await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 2`, 'workflow recovers after held CAO request');
await evaluate(`window.fetch = window.e2eOriginalFetch`);
console.log('PASS workflow polling remains independent of pending CAO reads');
} finally {
  await evaluate(`(() => {
    window.caoHoldActive = false;
    if (typeof window.caoHoldRelease === 'function') window.caoHoldRelease();
    if (window.e2eOriginalFetch) window.fetch = window.e2eOriginalFetch;
  })()`).catch(() => {});
}

await navigate('#plan');
state = await evaluate(`({
  navigation: [...document.querySelectorAll('[data-view]')].map((node) => node.dataset.view),
  createVisible: !document.getElementById('plan-create-form').hidden,
  empty: document.getElementById('plan-status').textContent,
})`);
assert.deepEqual(state.navigation, ['workflow', 'plan', 'progress', 'history', 'backlog', 'agents', 'activity', 'review', 'statistics']);
assert.equal(state.createVisible, true);
assert.match(state.empty, /0 items/);

await evaluate(`(() => {
  const form = document.getElementById('milestone-create-form');
  form.elements.key.value = 'RELEASE-001';
  form.elements.title.value = 'Walking skeleton';
  form.elements.description.value = 'First usable slice';
  form.elements.dueOn.value = '2026-12-31';
  form.requestSubmit();
})()`);
await waitFor(`document.querySelectorAll('[data-milestone-key="RELEASE-001"]').length === 1`, 'milestone card');
assert.equal(await evaluate(`document.querySelector('[data-milestone-key="RELEASE-001"] [data-field="dueOn"]').value`), '2026-12-31');
await evaluate(`(() => {
  const card = document.querySelector('[data-milestone-key="RELEASE-001"]');
  card.querySelector('[data-field="title"]').value = 'MVP foundation';
  card.querySelector('[data-field="title"]').dispatchEvent(new Event('input', {bubbles: true}));
  card.querySelector('form').requestSubmit();
})()`);
await waitFor(`document.querySelector('[data-milestone-key="RELEASE-001"] .plan-form-status').textContent === 'Saved.'`, 'milestone edit');

await evaluate(`(() => {
  const form = document.getElementById('milestone-create-form');
  form.elements.key.value = 'RELEASE-002';
  form.elements.title.value = 'Disposable milestone';
  form.requestSubmit();
})()`);
await waitFor(`document.querySelector('[data-milestone-key="RELEASE-002"]')`, 'second milestone');
await evaluate(`document.querySelector('[data-milestone-key="RELEASE-002"] [data-action="delete"]').click()`);
assert.match(await evaluate(`document.querySelector('[data-milestone-key="RELEASE-002"] [data-action="delete"]').textContent`), /Confirm/);
await evaluate(`document.querySelector('[data-milestone-key="RELEASE-002"] [data-action="delete"]').click()`);
await waitFor(`!document.querySelector('[data-milestone-key="RELEASE-002"]')`, 'milestone delete');

await evaluate(`(() => {
  const form = document.getElementById('plan-create-form');
  form.elements.key.value = 'DOC-001';
  form.elements.title.value = 'Document manager skeleton';
  form.elements.description.value = 'Upload and retrieve one document';
  form.elements.kind.value = 'epic';
  form.elements.milestone.value = 'RELEASE-001';
  form.querySelector('[name="priority"]').value = 'high';
  form.requestSubmit();
})()`);
await waitFor(`document.querySelectorAll('.plan-card').length === 1`, 'first plan card');
await evaluate(`(() => {
  const form = document.getElementById('plan-create-form');
  form.elements.key.value = 'DOC-002';
  form.elements.title.value = 'Upload slice';
  form.elements.description.value = 'Implement the walking skeleton';
  form.elements.kind.value = 'feature';
  form.querySelector('[name="priority"]').value = 'urgent';
  form.elements.parent.value = 'DOC-001';
  form.elements.dependsOn.value = 'DOC-001';
  form.requestSubmit();
})()`);
await waitFor(`document.querySelectorAll('.plan-card').length === 2`, 'dependent plan card');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="milestone"]').value`), 'RELEASE-001');
await evaluate(`(() => {
  const card = document.querySelector('[data-milestone-key="RELEASE-001"]');
  card.querySelector('[data-action="delete"]').click();
  card.querySelector('[data-action="delete"]').click();
})()`);
await waitFor(`document.querySelector('[data-milestone-key="RELEASE-001"] .plan-form-status').textContent.includes('assigned')`, 'assigned milestone deletion refusal');

await evaluate(`(() => {
  const card = document.querySelector('[data-milestone-key="RELEASE-001"]');
  const input = card.querySelector('[data-field="description"]');
  input.value = 'Unsaved milestone draft';
  input.dispatchEvent(new Event('input', {bubbles: true}));
})()`);
await evaluate(`(async () => {
  const config = await fetch('/api/dashboard/config').then((response) => response.json());
  const plan = await fetch('/api/plan').then((response) => response.json());
  await fetch('/api/plan/milestones/RELEASE-001', {
    method: 'PATCH', headers: {'Content-Type': 'application/json', 'X-Council-Token': config.actionToken},
    body: JSON.stringify({baseRevision: plan.revision, milestone: {
      key: 'RELEASE-001', title: 'Remote milestone title', description: 'Remote description', dueOn: '', state: 'open',
    }}),
  });
})()`);
await waitFor(`document.querySelector('[data-milestone-key="RELEASE-001"] .plan-form-status').textContent.toLowerCase().includes('changed elsewhere')`, 'remote milestone edit is observed');
assert.equal(await evaluate(`document.querySelector('[data-milestone-key="RELEASE-001"] [data-field="description"]').value`), 'Unsaved milestone draft');
assert.match(await evaluate(`document.querySelector('[data-milestone-key="RELEASE-001"] .plan-form-status').textContent`), /changed elsewhere/i);
await evaluate(`document.querySelector('[data-milestone-key="RELEASE-001"] [data-action="reset"]').click()`);
assert.equal(await evaluate(`document.querySelector('[data-milestone-key="RELEASE-001"] [data-field="description"]').value`), 'Remote description');

await evaluate(`(() => {
  const card = document.querySelector('[data-plan-key="DOC-001"]');
  const input = card.querySelector('[data-field="dependsOn"]');
  input.value = 'DOC-002';
  input.dispatchEvent(new Event('input', {bubbles: true}));
  card.querySelector('.plan-editor').requestSubmit();
})()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent.includes('cycle')`, 'cycle refusal');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="dependsOn"]').value`), 'DOC-002');
await evaluate(`(() => {
  const card = document.querySelector('[data-plan-key="DOC-001"]');
  const input = card.querySelector('[data-field="dependsOn"]');
  input.value = '';
  input.dispatchEvent(new Event('input', {bubbles: true}));
  card.querySelector('.plan-editor').requestSubmit();
})()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent.includes('Saved')`, 'valid save');

await evaluate(`(() => {
  window.staleGetStarted = false;
  window.staleGetFinished = false;
  window.staleGetOriginalFetch = window.fetch;
  window.fetch = (input, options) => {
    if (String(input) === '/api/plan') {
      window.staleGetStarted = true;
      return new Promise((resolve) => setTimeout(() => resolve(window.staleGetOriginalFetch(input, options)), 800))
        .finally(() => { window.staleGetFinished = true; });
    }
    return window.staleGetOriginalFetch(input, options);
  };
})()`);
await waitFor(`window.staleGetStarted === true`, 'delayed plan read');
await evaluate(`(() => {
  const input = document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]');
  input.value = 'Newest revision after delayed read';
  input.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('[data-plan-key="DOC-001"] .plan-editor').requestSubmit();
})()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent === 'Saved.'`, 'save during delayed read');
await waitFor(`window.staleGetFinished === true && document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]').value === 'Newest revision after delayed read'`, 'delayed read cannot replace newer draft');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]').value`), 'Newest revision after delayed read');
await evaluate(`window.fetch = window.staleGetOriginalFetch`);

await evaluate(`(() => {
  window.saveOriginalFetch = window.fetch;
  window.saveStarted = false;
  window.fetch = (input, options) => {
    if (String(input).endsWith('/api/plan/items/DOC-001') && options?.method === 'PATCH') {
      window.saveStarted = true;
      return new Promise((resolve) => setTimeout(() => resolve(window.saveOriginalFetch(input, options)), 600));
    }
    return window.saveOriginalFetch(input, options);
  };
  const input = document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]');
  input.value = 'Earlier submitted title';
  input.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('[data-plan-key="DOC-001"] .plan-editor').requestSubmit();
})()`);
await waitFor(`window.saveStarted === true`, 'delayed save has started');
await evaluate(`(() => {
  const input = document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]');
  input.value = 'Unsaved local draft';
  input.dispatchEvent(new Event('input', {bubbles: true}));
})()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent.includes('newer')`, 'newer input survives delayed save');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]').value`), 'Unsaved local draft');
await evaluate(`window.fetch = window.saveOriginalFetch`);
await evaluate(`(async () => {
  const config = await fetch('/api/dashboard/config').then((response) => response.json());
  const plan = await fetch('/api/plan').then((response) => response.json());
  await fetch('/api/plan/items', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Council-Token': config.actionToken},
    body: JSON.stringify({baseRevision: plan.revision, item: {
      key: 'DOC-003', title: 'External edit', description: '', kind: 'task', priority: 'low', parent: '', dependsOn: [],
    }}),
  });
})()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent.toLowerCase().includes('changed elsewhere')`, 'external plan edit is observed');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]').value`), 'Unsaved local draft');
assert.match(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent`), /changed elsewhere/i);
await evaluate(`document.querySelector('[data-plan-key="DOC-001"] .plan-editor').requestSubmit()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent.includes('Conflict')`, 'stale editor conflict');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]').value`), 'Unsaved local draft');
await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-action="reset"]').click()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]').value === 'Earlier submitted title'`, 'draft reset');

await evaluate(`(() => {
  const input = document.querySelector('[data-plan-key="DOC-003"] [data-field="title"]');
  input.value = 'Deleted elsewhere draft';
  input.dispatchEvent(new Event('input', {bubbles: true}));
})()`);
await evaluate(`(async () => {
  const config = await fetch('/api/dashboard/config').then((response) => response.json());
  const plan = await fetch('/api/plan').then((response) => response.json());
  await fetch('/api/plan/items/DOC-003', {
    method: 'DELETE', headers: {'Content-Type': 'application/json', 'X-Council-Token': config.actionToken},
    body: JSON.stringify({baseRevision: plan.revision}),
  });
})()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-003"] .plan-form-status')?.textContent.includes('deleted elsewhere')`, 'dirty card survives remote deletion');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-003"] [data-field="title"]').value`), 'Deleted elsewhere draft');
await evaluate(`document.querySelector('[data-plan-key="DOC-003"] [data-action="reset"]').click()`);
await waitFor(`!document.querySelector('[data-plan-key="DOC-003"]')`, 'acknowledge remote deletion');

await evaluate(`(() => {
  window.createOriginalFetch = window.fetch;
  window.createStarted = false;
  window.fetch = (input, options) => {
    if (String(input).endsWith('/api/plan/items') && options?.method === 'POST') {
      window.createStarted = true;
      return new Promise((resolve) => setTimeout(() => resolve(window.createOriginalFetch(input, options)), 600));
    }
    return window.createOriginalFetch(input, options);
  };
  const form = document.getElementById('plan-create-form');
  form.elements.key.value = 'DOC-003';
  form.elements.title.value = 'Earlier create title';
  form.elements.description.value = '';
  form.elements.kind.value = 'task';
  form.querySelector('[name="priority"]').value = 'low';
  form.elements.parent.value = '';
  form.elements.dependsOn.value = '';
  form.requestSubmit();
})()`);
await waitFor(`window.createStarted === true`, 'delayed create has started');
await evaluate(`(() => {
  const input = document.getElementById('plan-create-form').elements.title;
  input.value = 'Newer create draft';
  input.dispatchEvent(new Event('input', {bubbles: true}));
})()`);
await waitFor(`document.getElementById('plan-create-status').textContent.includes('newer')`, 'newer create input survives response');
assert.equal(await evaluate(`document.getElementById('plan-create-form').elements.title.value`), 'Newer create draft');
await evaluate(`window.fetch = window.createOriginalFetch`);

await evaluate(`(() => {
  const form = document.getElementById('plan-approval-form');
  form.elements.approver.value = 'human-owner';
  form.requestSubmit();
})()`);
await waitFor(`document.getElementById('plan-approval-status').textContent.includes('approved')`, 'human approval');
await evaluate(`(() => {
  window.hostOriginalFetch = window.fetch;
  window.hostPosts = [];
  window.hostJobs = [];
  window.hostJobCounter = 0;
  window.fetch = (input, options = {}) => {
    if (String(input) === '/api/lifecycle/jobs' && (!options.method || options.method === 'GET')) {
      return Promise.resolve(new Response(JSON.stringify({schema: 1, jobs: window.hostJobs}), {status: 200}));
    }
    if (String(input) === '/api/lifecycle/host') {
      const request = JSON.parse(options.body);
      window.hostPosts.push(request);
      const evidence = request.action === 'publish'
        ? {status: 'complete'}
        : request.action === 'pr-create'
          ? {number: '83', url: 'https://github.com/owner/repo/pull/83', state: 'OPEN', headSha: 'a'.repeat(40), runId: 'c'.repeat(64)}
          : request.action === 'pr-checks'
            ? {state: 'green', headSha: 'a'.repeat(40)}
            : {number: '83', url: 'https://github.com/owner/repo/pull/83', state: 'MERGED'};
      const job = {
        schema: 1, jobId: (++window.hostJobCounter).toString(16).padStart(32, '0'), type: 'host-' + request.action,
        status: 'completed', stage: 'complete', evidence, idempotencyKey: request.idempotencyKey, error: null,
        createdAt: '2026-12-09T12:00:00Z', updatedAt: '2026-12-09T12:00:00Z',
      };
      window.hostJobs.push(job);
      return Promise.resolve(new Response(JSON.stringify({...job, status: 'accepted', stage: 'initiated', evidence: {}}), {status: 202}));
    }
    return window.hostOriginalFetch(input, options);
  };
})()`);
await waitFor(`!document.getElementById('publish-plan-button').disabled`, 'approved plan publication eligibility');
await evaluate(`document.getElementById('publish-plan-button').click()`);
await waitFor(`document.getElementById('publication-status').textContent.includes('complete')`, 'plan publication');
await evaluate(`(() => {
  document.getElementById('pr-branch').value = 'feature/example';
  document.getElementById('pr-base').value = 'main';
  document.getElementById('pr-title-field').value = 'Feature example';
  document.getElementById('pr-body').value = 'Verified evidence';
  document.getElementById('pr-run-id').value = 'c'.repeat(64);
  document.getElementById('pr-number').value = '';
  document.getElementById('pr-head-sha').value = '';
  document.querySelector('#pr-form button[value="pr-create"]').click();
})()`);
await waitFor(`document.getElementById('publication-status').textContent.includes('OPEN')`, 'PR creation');
assert.equal(await evaluate(`document.querySelector('#pr-form button[value="pr-merge"]').disabled`), false);
await evaluate(`(() => {
  document.getElementById('pr-title-field').value = '';
  document.querySelector('#pr-form button[value="pr-merge"]').click();
})()`);
await waitFor(`document.getElementById('publication-status').textContent.includes('MERGED')`, 'PR merge');
state = await evaluate(`window.hostPosts.map((entry) => entry.action)`);
assert.deepEqual(state, ['publish', 'pr-create', 'pr-checks', 'pr-merge']);
console.log('PASS publication and PR UI lifecycle');
await evaluate(`(async () => {
  const form = document.getElementById('pr-form');
  form.dataset.dirty = 'false';
  form.elements.number.value = '';
  form.elements.headSha.value = '';
  document.getElementById('publication-status').textContent = '';
  const { renderLifecycleJobs } = await import('/lifecycle.js');
  renderLifecycleJobs({schema: 1, jobs: window.hostJobs});
})()`);
await waitFor(`document.getElementById('pr-number').value === '83' && document.getElementById('pr-head-sha').value === 'a'.repeat(40)`, 'restore completed PR evidence');
assert.equal(await evaluate(`document.getElementById('pr-run-id').value`), 'c'.repeat(64));
assert.equal(await evaluate(`document.getElementById('publication-status').textContent.length > 0`), true);
console.log('PASS durable host evidence restoration');
await evaluate(`window.fetch = window.hostOriginalFetch`);
await evaluate(`(() => {
  const card = document.querySelector('[data-plan-key="DOC-001"]');
  const input = card.querySelector('[data-field="title"]');
  input.value = '<img src=x onerror=alert(1)> approved title edit';
  input.dispatchEvent(new Event('input', {bubbles: true}));
  card.querySelector('.plan-editor').requestSubmit();
})()`);
await waitFor(`document.getElementById('plan-approval-status').textContent.includes('stale')`, 'stale approval');
assert.equal(await evaluate(`document.querySelectorAll('#plan-view img, #plan-view a').length`), 0);
assert.match(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="title"]').value`), /<img/);

await evaluate(`document.getElementById('plan-preview-button').click()`);
await waitFor(`document.getElementById('plan-preview-content').textContent.includes('set-blocked-by')`, 'publication preview');
state = await evaluate(`document.getElementById('plan-preview-content').textContent`);
assert.match(state, /create-milestone RELEASE-001/);
assert.match(state, /create-issue DOC-001 milestone=RELEASE-001/);
assert.match(state, /create-issue/);
assert.match(state, /DOC-002/);
assert.match(state, /not-attempted/);
assert.doesNotMatch(state, /published successfully/i);

await evaluate(`document.querySelector('[data-plan-key="DOC-003"] [data-action="delete"]').click()`);
assert.match(await evaluate(`document.querySelector('[data-plan-key="DOC-003"] [data-action="delete"]').textContent`), /Confirm/);
await evaluate(`document.querySelector('[data-plan-key="DOC-003"] [data-action="delete"]').click()`);
await waitFor(`document.querySelectorAll('.plan-card').length === 2`, 'confirmed delete');

await evaluate(`(() => {
  const card = document.querySelector('[data-plan-key="DOC-001"]');
  const select = card.querySelector('[data-field="milestone"]');
  select.value = 'RELEASE-001';
  select.dispatchEvent(new Event('input', {bubbles: true}));
})()`);
await evaluate(`(async () => {
  const config = await fetch('/api/dashboard/config').then((response) => response.json());
  const plan = await fetch('/api/plan').then((response) => response.json());
  const item = plan.items.find((candidate) => candidate.key === 'DOC-001');
  item.milestone = '';
  await fetch('/api/plan/items/DOC-001', {
    method: 'PATCH', headers: {'Content-Type': 'application/json', 'X-Council-Token': config.actionToken},
    body: JSON.stringify({baseRevision: plan.revision, item}),
  });
  const changed = await fetch('/api/plan').then((response) => response.json());
  await fetch('/api/plan/milestones/RELEASE-001', {
    method: 'DELETE', headers: {'Content-Type': 'application/json', 'X-Council-Token': config.actionToken},
    body: JSON.stringify({baseRevision: changed.revision}),
  });
})()`);
await waitFor(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent.toLowerCase().includes('changed elsewhere')`, 'deleted milestone is observed without overwriting local choice');
assert.equal(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="milestone"]').value`), 'RELEASE-001');
assert.match(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] [data-field="milestone"]').selectedOptions[0].textContent`), /deleted|unavailable/i);
assert.match(await evaluate(`document.querySelector('[data-plan-key="DOC-001"] .plan-form-status').textContent`), /changed elsewhere/i);

await evaluate(`document.getElementById('plan-create-form').elements.key.focus()`);
await send('Input.dispatchKeyEvent', {type: 'rawKeyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
assert.equal(await evaluate(`document.activeElement.dataset.field || document.activeElement.name`), 'title');
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
console.log('PASS planning workspace');

await evaluate(`(() => {
  window.planOriginalFetch = window.fetch;
  window.fetch = (input, options) => String(input).split('?')[0].endsWith('/api/plan')
    ? Promise.reject(new Error('forced planning outage'))
    : window.planOriginalFetch(input, options);
})()`);
await waitFor(`document.getElementById('plan-status').textContent.includes('unavailable')`, 'planning outage');
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /current/);
await evaluate(`window.fetch = window.planOriginalFetch`);
await waitFor(`!document.getElementById('plan-status').textContent.includes('unavailable')`, 'planning recovery');
console.log('PASS planning polling isolation');

await evaluate(`(() => {
  window.bootstrapOriginalFetch = window.fetch;
  window.fetch = (input, options) => String(input) === '/api/bootstrap'
    ? Promise.reject(new Error('forced bootstrap outage'))
    : window.bootstrapOriginalFetch(input, options);
})()`);
await waitFor(`document.getElementById('bootstrap-status').textContent.includes('unavailable')`, 'bootstrap outage');
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /current/);
await evaluate(`window.fetch = window.bootstrapOriginalFetch`);
await waitFor(`document.getElementById('bootstrap-status').textContent.includes('awaiting-approval')`, 'bootstrap recovery');
console.log('PASS bootstrap polling isolation');

await navigate('#history');
await waitFor(`document.querySelectorAll('#history-table tbody tr').length === 2`, 'history table');
state = await evaluate(`({
  status: document.getElementById('history-status').textContent,
  title: document.getElementById('history-chart-title')?.textContent,
  description: document.getElementById('history-chart-description')?.textContent,
  role: document.getElementById('history-chart')?.getAttribute('role'),
  table: document.getElementById('history-table').textContent,
  events: document.getElementById('history-events').textContent,
  links: document.querySelectorAll('#history-view a').length,
})`);
assert.match(state.status, /1 throughput/);
assert.match(state.status, /baseline available/i);
assert.match(state.title, /Burndown/);
assert.match(state.description, /remaining/);
assert.equal(state.role, 'img');
assert.match(state.table, /2026-01-02/);
assert.match(state.events, /reopened item-b/);
assert.match(state.events, /added item-c/);
assert.equal(state.links, 0);
await evaluate(`(async () => {
  const { renderHistory } = await import('/history.js');
  renderHistory({series: [], events: [], errors: ['malformed storage']});
})()`);
assert.match(await evaluate(`document.getElementById('history-status').textContent`), /unknown throughput/);
assert.match(await evaluate(`document.getElementById('history-status').textContent`), /unknown time gaps/);
await navigate('#workflow');
await navigate('#history');

await evaluate(`(() => {
  const select = document.getElementById('history-mode');
  select.value = 'burnup';
  select.dispatchEvent(new Event('change', {bubbles: true}));
})()`);
assert.match(await evaluate(`document.getElementById('history-chart-description').textContent`), /Burn-up/);
await evaluate(`(() => {
  const select = document.getElementById('history-iteration');
  select.value = 'iter-1';
  select.dispatchEvent(new Event('change', {bubbles: true}));
  select.focus();
})()`);
await waitForNextResponse('/api/history');
await waitFor(`document.activeElement.id === 'history-iteration'`, 'history selection focus survives polling');
assert.equal(await evaluate(`document.activeElement.id`), 'history-iteration');
assert.equal(await evaluate(`document.getElementById('history-iteration').value`), 'iter-1');
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
console.log('PASS history workspace');

await evaluate(`(() => {
  window.historyOriginalFetch = window.fetch;
  window.fetch = (input, options) => String(input).startsWith('/api/history')
    ? Promise.reject(new Error('forced history outage'))
    : window.historyOriginalFetch(input, options);
})()`);
await waitFor(`document.getElementById('history-status').textContent.includes('unavailable')`, 'history outage');
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /current/);
await evaluate(`window.fetch = window.historyOriginalFetch`);
await waitFor(`!document.getElementById('history-status').textContent.includes('unavailable')`, 'history recovery');
console.log('PASS history polling isolation');

await navigate('#statistics');
await waitFor(`document.querySelectorAll('#parallelism-table tbody tr').length === 2`, 'statistics parallelism table');
state = await evaluate(`({
  status: document.getElementById('statistics-status').textContent,
  providers: document.getElementById('provider-table').textContent,
  roles: document.getElementById('role-table').textContent,
  health: document.getElementById('health-table').textContent,
  durations: document.getElementById('duration-summary').textContent,
  chartTitle: document.getElementById('parallelism-chart-title')?.textContent,
  chartRole: document.getElementById('parallelism-chart')?.getAttribute('role'),
  prCi: document.getElementById('pr-ci-status').textContent,
  usage: document.getElementById('usage-status').textContent,
  links: document.querySelectorAll('#statistics-view a').length,
})`);
assert.match(state.status, /1 current/);
assert.match(state.status, /4 past/);
assert.match(state.providers, /kimi_cli/);
assert.match(state.roles, /implementer/);
assert.match(state.health, /completed/);
assert.match(state.durations, /300/);
assert.match(state.durations, /0 censored/);
assert.match(state.chartTitle, /parallelism/i);
assert.equal(state.chartRole, 'img');
assert.match(state.prCi, /unavailable/);
assert.match(state.usage, /unavailable/);
assert.equal(state.links, 0);
await evaluate(`(async () => {
  const { renderStatistics } = await import('/statistics.js');
  renderStatistics({});
})()`);
assert.match(await evaluate(`document.getElementById('statistics-status').textContent`), /unknown current/);
assert.doesNotMatch(await evaluate(`document.getElementById('duration-summary').textContent`), /unknowns/);
await navigate('#review');
await navigate('#statistics');
await evaluate(`document.getElementById('parallelism-table').focus()`);
assert.equal(await evaluate(`document.activeElement.id`), 'parallelism-table');
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
console.log('PASS statistics workspace');

await evaluate(`(() => {
  window.statisticsOriginalFetch = window.fetch;
  window.fetch = (input, options) => String(input) === '/api/statistics'
    ? Promise.reject(new Error('forced statistics outage'))
    : window.statisticsOriginalFetch(input, options);
})()`);
await waitFor(`document.getElementById('statistics-status').textContent.includes('unavailable')`, 'statistics outage');
assert.match(await evaluate(`document.getElementById('agents-status').textContent`), /current/);
await evaluate(`window.fetch = window.statisticsOriginalFetch`);
await waitFor(`!document.getElementById('statistics-status').textContent.includes('unavailable')`, 'statistics recovery');
console.log('PASS statistics polling isolation');

await browser.close();
