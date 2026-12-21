import assert from 'node:assert/strict';
import { createBrowser } from './browser_cdp.mjs';

const browser = await createBrowser();
const { evaluate, navigate, send } = browser;
try {
  await navigate('#workflow');
  const views = ['workflow', 'plan', 'progress', 'history', 'backlog', 'agents', 'activity', 'review', 'statistics'];
  const count = await evaluate(`document.querySelectorAll('[data-orientation-panel]').length`);
  assert.equal(count, views.length, 'every dashboard view has one orientation panel');
  const expectations = {
    workflow: {purpose: /Browser App/, state: /Human approval/, attention: /approv/i, nextAction: /Open architecture review/},
    plan: {purpose: /local backlog/i, state: /0 work items/, attention: /no work items/i, nextAction: /Create a work item/},
    progress: {purpose: /GitHub delivery progress/i, state: /No complete snapshot/i, attention: /No complete GitHub snapshot/i, nextAction: /host delivery sync/i},
    history: {purpose: /delivery history/i, state: /2 complete observations/i, attention: /No current history diagnostics/i, nextAction: /Choose an iteration or chart/},
    backlog: {purpose: /eligible GitHub issues/i, state: /No complete snapshot/i, attention: /No complete GitHub snapshot/i, nextAction: /host delivery sync/},
    agents: {purpose: /exact agent runs/i, state: /1 current · 4 past/, attention: /verified/i, nextAction: /Open live activity/},
    activity: {purpose: /cleaned live provider output/i, state: /1 current terminal/, attention: /No current activity diagnostics/i, nextAction: /Expand an agent/},
    review: {purpose: /independent architecture evidence/i, state: /1 current · 1 historical/, attention: /incomplete|resolution/i, nextAction: /Expand the current review/},
    statistics: {purpose: /exact-run statistics/i, state: /1 current · 4 past/, attention: /unknown|unavailable/i, nextAction: /Inspect exact-run coverage/},
  };
  for (const view of views) {
    await navigate(`#${view}`);
    await browser.waitFor(`document.querySelector('#${view}-view [data-orientation="purpose"]')?.textContent.length > 0`, `${view} model-derived orientation`);
    const model = await evaluate(`(() => {
      const panel = document.querySelector('#${view}-view [data-orientation-panel]');
      const fields = Object.fromEntries([...panel.querySelectorAll('[data-orientation]')].map((node) => [node.dataset.orientation, node.textContent]));
      return {
        visible: panel.getBoundingClientRect().height > 0,
        fields,
        fieldSizes: [...panel.querySelectorAll('[data-orientation]')].map((node) => parseFloat(getComputedStyle(node).fontSize)),
        background: getComputedStyle(panel).backgroundColor,
      };
    })()`);
    assert.equal(model.visible, true, `${view} orientation is visible`);
    assert.deepEqual(Object.keys(model.fields), ['purpose', 'state', 'attention', 'nextAction']);
    for (const [field, expected] of Object.entries(expectations[view])) {
      assert.match(model.fields[field], expected, `${view} ${field} comes from its model`);
    }
    assert.doesNotMatch(Object.values(model.fields).join('\n'), /cao-[a-z0-9-]+|[a-f0-9]{32,}/i, `${view} does not depend on internal identifiers`);
    assert.ok(model.fieldSizes.every((size) => size >= 16), `${view} orientation text stays readable`);
    assert.equal(model.background, 'rgb(20, 33, 49)');
    await send('Emulation.setDeviceMetricsOverride', {width: 320, height: 780, deviceScaleFactor: 1, mobile: true});
    const fits = await evaluate(`({
      page: document.documentElement.scrollWidth <= window.innerWidth,
      fields: [...document.querySelectorAll('#${view}-view [data-orientation]')].every((node) => node.scrollWidth <= node.clientWidth + 1),
    })`);
    assert.equal(fits.page, true, `${view} has no horizontal page overflow at 320px`);
    assert.equal(fits.fields, true, `${view} orientation fields fit at 320px`);
    await send('Emulation.clearDeviceMetricsOverride');
  }
  await navigate('#workflow');
  await evaluate(`(() => {
    document.querySelector('.dashboard-nav a').focus();
    window.orientationMutations = 0;
    const panel = document.querySelector('#workflow-view [data-orientation-panel]');
    window.orientationObserver = new MutationObserver((records) => { window.orientationMutations += records.length; });
    window.orientationObserver.observe(panel, {attributes: true, childList: true, characterData: true, subtree: true});
  })()`);
  await browser.sleep(6500);
  assert.equal(await evaluate(`window.orientationMutations`), 0, 'unchanged polling does not re-announce orientation');
  assert.equal(await evaluate(`document.activeElement === document.querySelector('.dashboard-nav a')`), true, 'polling does not move keyboard focus');
  await evaluate(`window.orientationObserver.disconnect()`);
  await evaluate(`(async () => {
    const { renderOrientation } = await import('/orientation.js');
    renderOrientation(document.querySelector('#workflow-view [data-orientation-panel]'), {
      purpose: 'Long diagnostic wrapping',
      state: 'Current state with an exact diagnostic: cao-bootstrap-discovery-recovery-5027a0da2b3f',
      attention: 'Needs attention: inspect the exact diagnostic before continuing',
      nextAction: 'Choose the recommended recovery action without losing this evidence',
      alert: true,
    });
  })()`);
  await send('Emulation.setDeviceMetricsOverride', {width: 320, height: 780, deviceScaleFactor: 1, mobile: true});
  const mobile = await evaluate(`(() => {
    const fields = [...document.querySelectorAll('#workflow-view [data-orientation]')];
    return {
      pageWidth: document.documentElement.scrollWidth,
      viewport: window.innerWidth,
      fieldsFit: fields.every((node) => node.scrollWidth <= node.clientWidth + 1),
      wrapping: fields.every((node) => getComputedStyle(node).overflowWrap === 'anywhere'),
    };
  })()`);
  assert.ok(mobile.pageWidth <= mobile.viewport, '320px layout has no horizontal page overflow');
  assert.equal(mobile.fieldsFit, true, 'long diagnostics remain inside their fields');
  assert.equal(mobile.wrapping, true, 'long identifiers wrap anywhere');
  await evaluate(`document.querySelector('.dashboard-nav a').focus()`);
  const focus = await evaluate(`(() => {
    const link = document.querySelector('.dashboard-nav a');
    const style = getComputedStyle(link);
    return {visible: link.matches(':focus-visible'), outline: style.outlineStyle, width: parseFloat(style.outlineWidth)};
  })()`);
  assert.equal(focus.visible, true);
  assert.notEqual(focus.outline, 'none');
  assert.ok(focus.width >= 3);
  await send('Emulation.clearDeviceMetricsOverride');
  const colors = await evaluate(`(() => {
    const root = getComputedStyle(document.documentElement);
    return {mint: root.getPropertyValue('--mint').trim(), amber: root.getPropertyValue('--amber').trim()};
  })()`);
  assert.equal(colors.mint, '#8ee6c2');
  assert.equal(colors.amber, '#f3c77b');
  console.log('PASS shared operator orientation in real Chrome');

  await evaluate(`(async () => {
    const { renderBootstrapCurrentWork } = await import('/lifecycle.js');
    renderBootstrapCurrentWork({
      name: 'Post-It Wall', stage: 'discovery', status: 'uncertain', error: 'Provider polling timed out',
    });
  })()`);
  const bootstrap = await evaluate(`({
    stage: document.getElementById('bootstrap-current-stage').textContent,
    cause: document.getElementById('bootstrap-current-cause').textContent,
    diagnostic: document.getElementById('bootstrap-diagnostic').textContent,
    action: document.getElementById('bootstrap-next-action').textContent,
    stages: [...document.querySelectorAll('#bootstrap-stage-list li')].map((node) => ({text: node.textContent, state: node.dataset.state})),
  })`);
  assert.match(bootstrap.stage, /Discovery/);
  assert.match(bootstrap.stage, /Outcome uncertain/);
  assert.match(bootstrap.cause, /did not observe a final provider result/i);
  assert.equal(bootstrap.diagnostic, 'Provider polling timed out');
  assert.match(bootstrap.action, /Resume bootstrap/);
  assert.deepEqual(bootstrap.stages.map((stage) => stage.state), ['failed', 'pending', 'pending', 'pending', 'pending']);
  assert.match(bootstrap.stages[0].text, /Discovery/);
  assert.doesNotMatch(bootstrap.stages[1].text, /current|failed/i);
  await send('Emulation.setDeviceMetricsOverride', {width: 320, height: 780, deviceScaleFactor: 1, mobile: true});
  assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
  assert.equal(await evaluate(`document.getElementById('bootstrap-diagnostic-block').scrollWidth <= document.getElementById('bootstrap-diagnostic-block').clientWidth + 1`), true);
  await send('Emulation.clearDeviceMetricsOverride');
  console.log('PASS bootstrap current-work explanation in real Chrome');

  await evaluate(`(async () => {
    window.orientationJobs = Array.from({length: 7}, (_, index) => ({
      schema: 1, jobId: String(index + 1).repeat(32), type: 'bootstrap-run',
      status: index === 6 ? 'failed' : 'completed', stage: 'discovery',
      error: index === 6 ? 'latest exact failure' : null,
      createdAt: '2026-12-20T10:0' + index + ':00Z', updatedAt: '2026-12-20T10:0' + index + ':00Z',
      events: [{at: '2026-12-20T10:0' + index + ':00Z', status: 'accepted', stage: 'initiated', kind: 'submission'}],
    }));
    window.orientationOriginalFetch = window.fetch;
    window.orientationPolls = 0;
    window.fetch = (input, options) => {
      if (String(input) === '/api/lifecycle/jobs' && (!options?.method || options.method === 'GET')) {
        window.orientationPolls += 1;
        return Promise.resolve(new Response(JSON.stringify({schema: 1, jobs: window.orientationJobs}), {status: 200, headers: {'Content-Type': 'application/json'}}));
      }
      return window.orientationOriginalFetch(input, options);
    };
    const { renderLifecycleJobs } = await import('/lifecycle.js');
    renderLifecycleJobs({schema: 1, jobs: window.orientationJobs});
  })()`);
  const attempts = await evaluate(`({
    current: document.getElementById('current-lifecycle-job').textContent,
    currentVisible: !document.getElementById('current-attempt').hidden,
    recentOpen: document.getElementById('recent-attempts').open,
    recentSummary: document.querySelector('#recent-attempts > summary').textContent,
    currentCount: document.querySelectorAll('#current-lifecycle-job .lifecycle-job').length,
    recentCount: document.querySelectorAll('#recent-lifecycle-jobs .lifecycle-job').length,
    totalCount: document.querySelectorAll('#lifecycle-jobs .lifecycle-job').length,
  })`);
  assert.equal(attempts.currentVisible, true);
  assert.equal(attempts.currentCount, 1);
  assert.equal(attempts.recentCount, 4);
  assert.equal(attempts.totalCount, 5, 'bounded evidence retains only five jobs');
  assert.equal(attempts.recentOpen, false, 'older attempts start collapsed');
  assert.match(attempts.current, /failed/);
  assert.match(attempts.current, /latest exact failure/);
  assert.match(attempts.recentSummary, /Recent attempts \(4\)/);
  await evaluate(`(() => {
    const recent = document.getElementById('recent-attempts');
    recent.open = true;
    const history = document.querySelector('#recent-lifecycle-jobs .lifecycle-event-history');
    history.open = true;
    history.querySelector('summary').focus();
  })()`);
  await evaluate(`window.orientationBeforePoll = window.orientationPolls; window.orientationJobs[4].events.push({at: '2026-12-20T10:05:00Z', status: 'completed', stage: 'complete', kind: 'transition'})`);
  await browser.waitFor(`window.orientationPolls > window.orientationBeforePoll && [...document.querySelectorAll('#recent-lifecycle-jobs .lifecycle-event-history')].some((node) => node.textContent.includes('10:05:00') && node.textContent.includes('transition'))`, 'recent event polling update');
  const preserved = await evaluate(`({
    recentOpen: document.getElementById('recent-attempts').open,
    historyOpen: document.querySelector('#recent-lifecycle-jobs .lifecycle-event-history').open,
    focus: document.activeElement === document.querySelector('#recent-lifecycle-jobs .lifecycle-event-history summary'),
    eventCount: document.querySelectorAll('#recent-lifecycle-jobs .lifecycle-job')[1].querySelectorAll('ol li').length,
  })`);
  assert.deepEqual(preserved, {recentOpen: true, historyOpen: true, focus: true, eventCount: 2});
  await evaluate(`window.fetch = window.orientationOriginalFetch`);
  console.log('PASS current and recent lifecycle attempts preserve evidence and focus');

  await evaluate(`(() => {
    document.querySelector('.dashboard-nav a').focus();
    window.bootstrapOutageOriginalFetch = window.fetch;
    window.fetch = (input, options) => String(input) === '/api/bootstrap'
      ? Promise.reject(new Error('forced bootstrap orientation outage'))
      : window.bootstrapOutageOriginalFetch(input, options);
  })()`);
  await browser.waitFor(`document.querySelector('#workflow-view [data-orientation="state"]').textContent.includes('Last valid evidence stale')`, 'stale bootstrap orientation');
  const stale = await evaluate(`({
    state: document.querySelector('#workflow-view [data-orientation="state"]').textContent,
    attention: document.querySelector('#workflow-view [data-orientation="attention"]').textContent,
    action: document.querySelector('#workflow-view [data-orientation="nextAction"]').textContent,
    currentStage: document.getElementById('bootstrap-current-stage').textContent,
    role: document.querySelector('#workflow-view [data-orientation-panel]').getAttribute('role'),
  })`);
  assert.match(stale.state, /Last valid evidence stale/);
  assert.match(stale.attention, /could not be refreshed|unavailable/i);
  assert.match(stale.action, /revalidate|retry/i);
  assert.match(stale.currentStage, /Last valid evidence stale/);
  assert.equal(stale.role, 'alert');
  await evaluate(`(() => {
    window.staleOrientationMutations = 0;
    window.staleOrientationObserver = new MutationObserver((records) => { window.staleOrientationMutations += records.length; });
    window.staleOrientationObserver.observe(document.querySelector('#workflow-view [data-orientation-panel]'), {attributes: true, childList: true, characterData: true, subtree: true});
  })()`);
  await browser.sleep(3800);
  assert.equal(await evaluate(`window.staleOrientationMutations`), 0);
  assert.equal(await evaluate(`document.activeElement === document.querySelector('.dashboard-nav a')`), true);
  await evaluate(`window.staleOrientationObserver.disconnect(); window.fetch = window.bootstrapOutageOriginalFetch`);
  await browser.waitFor(`document.querySelector('#workflow-view [data-orientation="state"]').textContent.includes('Waiting for human approval')`, 'bootstrap orientation recovery');
  assert.equal(await evaluate(`document.querySelector('#workflow-view [data-orientation-panel]').getAttribute('role')`), 'status');
  console.log('PASS stale bootstrap orientation and recovery');

  const {identifier} = await send('Page.addScriptToEvaluateOnNewDocument', {source: `
    window.__originalBootstrapFetch = window.fetch;
    window.fetch = (input, options) => String(input) === '/api/bootstrap'
      ? Promise.reject(new Error('initial bootstrap read unavailable'))
      : window.__originalBootstrapFetch(input, options);
  `});
  await navigate('index.html#workflow');
  await browser.waitFor(`document.querySelector('#workflow-view [data-orientation="state"]')?.textContent.includes('Unknown state')`, 'initial bootstrap failure orientation');
  const initialFailure = await evaluate(`({
    purpose: document.querySelector('#workflow-view [data-orientation="purpose"]').textContent,
    attention: document.querySelector('#workflow-view [data-orientation="attention"]').textContent,
    action: document.querySelector('#workflow-view [data-orientation="nextAction"]').textContent,
  })`);
  assert.match(initialFailure.purpose, /Product bootstrap/);
  assert.match(initialFailure.attention, /unavailable|cannot be determined/i);
  assert.match(initialFailure.action, /retry|wait/i);
  await send('Page.removeScriptToEvaluateOnNewDocument', {identifier});
  console.log('PASS initial bootstrap failure orientation');
} finally {
  await send('Emulation.clearDeviceMetricsOverride').catch(() => {});
  await browser.close();
}
