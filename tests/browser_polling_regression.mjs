import assert from 'node:assert/strict';
import { createBrowser } from './browser_cdp.mjs';

const browser = await createBrowser();
const { evaluate, navigate, waitFor } = browser;
const intervalTracker = `(() => {
  window.activeIntervals = new Set();
  const originalSetInterval = window.setInterval;
  const originalClearInterval = window.clearInterval;
  window.setInterval = (...args) => {
    const id = originalSetInterval(...args);
    window.activeIntervals.add(id);
    return id;
  };
  window.clearInterval = (id) => {
    window.activeIntervals.delete(id);
    return originalClearInterval(id);
  };
})()`;
try {
  await browser.send('Page.addScriptToEvaluateOnNewDocument', {source: intervalTracker});
  await navigate('#workflow');
  await waitFor(`document.getElementById('connection-status').textContent.startsWith('Updated')`, 'initial dashboard refresh');
  await evaluate(`(() => {
    window.e2eWorkflowCalls = 0;
    window.e2eWorkflow = {stages: [], handoffs: [], gates: [], checks: []};
    window.e2eWorkflowError = false;
    window.workflowActive = 0;
    window.workflowMaxActive = 0;
    window.workflowHoldActive = false;
    window.workflowRelease = null;
    window.abortedRoutes = {};
    window.caoHoldActive = true;
    window.caoOriginalFetch = window.fetch;
    window.fetch = (input, options = {}) => {
      const path = String(input);
      if (path === '/api/workflow') {
        window.e2eWorkflowCalls += 1;
        window.workflowActive += 1;
        window.workflowMaxActive = Math.max(window.workflowMaxActive, window.workflowActive);
        const response = window.e2eWorkflowError
          ? new Response(JSON.stringify({error: 'forced workflow failure'}), {status: 500, headers: {'Content-Type': 'application/json'}})
          : new Response(JSON.stringify(window.e2eWorkflow), {status: 200, headers: {'Content-Type': 'application/json'}});
        const readBody = response.json.bind(response);
        response.json = async () => {
          try {
            if (window.workflowHoldActive) {
              await new Promise((resolve, reject) => {
                window.workflowRelease = () => {
                  window.workflowRelease = null;
                  resolve();
                };
                options.signal?.addEventListener('abort', () => {
                  window.abortedRoutes[path] = options.signal.reason?.name || 'AbortError';
                  window.workflowRelease = null;
                  reject(options.signal.reason);
                }, {once: true});
              });
            }
            return await readBody();
          } finally {
            window.workflowActive -= 1;
          }
        };
        return Promise.resolve(response);
      }
      if (path === '/api/terminals/abc12345' && window.caoHoldActive) {
        window.caoHoldPendingRoute = path;
        return new Promise((resolve, reject) => {
          options.signal?.addEventListener('abort', () => {
            window.abortedRoutes[path] = options.signal.reason?.name || 'AbortError';
            window.caoHoldPendingRoute = null;
            window.caoHoldRelease = null;
            reject(options.signal.reason);
          }, {once: true});
          window.caoHoldRelease = () => {
            window.caoHoldPendingRoute = null;
            window.caoHoldRelease = null;
            resolve(new Response(JSON.stringify({
              id: 'abc12345', status: 'completed', provider: 'kimi_cli', session_name: 'cao-demo',
              session_incarnation_id: 'inc-1', status_generation: 7, output_generation: 3,
            }), {status: 200, headers: {'Content-Type': 'application/json'}}));
          };
        });
      }
      return window.caoOriginalFetch(input, options);
    };
  })()`);
  await evaluate(`window.e2eWorkflow.stages.push({id: 'D0', kind: 'discovery', status: 'done', owner: 'human', artifacts: [], dependsOn: []})`);
  await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 1`, 'initial workflow fixture');
  await waitFor(`typeof window.caoHoldRelease === 'function'`, 'held CAO terminal request');
  for (const [index, stage] of [
    {id: 'D1', kind: 'architecture', status: 'in-progress', owner: 'council', artifacts: [], dependsOn: ['D0']},
    {id: 'D2', kind: 'planning', status: 'pending', owner: 'council', artifacts: [], dependsOn: ['D1']},
  ].entries()) {
    await evaluate(`window.e2eWorkflow.stages.push(${JSON.stringify(stage)})`);
    await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === ${index + 2}`, `workflow advances while CAO is held: ${stage.id}`);
  }
  assert.ok(await evaluate(`window.e2eWorkflowCalls >= 3`));
  console.log('PASS workflow polling remains independent of pending CAO reads');

  await evaluate(`window.e2eWorkflowError = true`);
  await waitFor(`document.getElementById('workflow-status').textContent.includes('Current workflow error')`, 'independent workflow failure');
  assert.equal(await evaluate(`document.querySelectorAll('#workflow-stages .workflow-node').length`), 3);
  await evaluate(`window.e2eWorkflowError = false`);
  await waitFor(`document.getElementById('workflow-status').textContent === ''`, 'workflow error recovery');
  console.log('PASS workflow errors preserve last valid state and recover');

  await evaluate(`(() => {
    window.caoHoldRelease = null;
    window.workflowRelease = null;
    window.caoHoldActive = true;
    window.workflowHoldActive = true;
  })()`);
  await waitFor(`typeof window.caoHoldRelease === 'function' && typeof window.workflowRelease === 'function'`, 'CAO and Workflow requests pending before hide');
  await evaluate(`(() => {
    Object.defineProperty(document, 'hidden', {value: true, configurable: true});
    Object.defineProperty(document, 'visibilityState', {value: 'hidden', configurable: true});
    document.dispatchEvent(new Event('visibilitychange'));
  })()`);
  await waitFor(`window.activeIntervals.size === 1 && window.abortedRoutes['/api/terminals/abc12345'] === 'AbortError' && window.abortedRoutes['/api/workflow'] === 'AbortError'`, 'hide cancels both requests with caller abort and leaves only idle Activity wakeup');
  const beforeResume = await evaluate(`window.e2eWorkflowCalls`);
  await evaluate(`(() => {
    Object.defineProperty(document, 'hidden', {value: false, configurable: true});
    Object.defineProperty(document, 'visibilityState', {value: 'visible', configurable: true});
    document.dispatchEvent(new Event('visibilitychange'));
    document.dispatchEvent(new Event('visibilitychange'));
  })()`);
  await waitFor(`typeof window.workflowRelease === 'function' && typeof window.caoHoldRelease === 'function'`, 'pending requests after resume');
  assert.equal(await evaluate(`window.e2eWorkflowCalls`), beforeResume + 1);
  assert.equal(await evaluate(`window.workflowMaxActive`), 1);
  await evaluate(`(() => {
    window.workflowHoldActive = false;
    window.caoHoldActive = false;
    if (window.workflowRelease) window.workflowRelease();
    if (window.caoHoldRelease) window.caoHoldRelease();
  })()`);
  await evaluate(`window.e2eWorkflow.stages.push({id: 'D3', kind: 'implementation', status: 'pending', owner: 'council', artifacts: [], dependsOn: ['D2']})`);
  await waitFor(`document.querySelectorAll('#workflow-stages .workflow-node').length === 4 && window.activeIntervals.size === 11`, 'rendering resumes without duplicate schedules');
  console.log('PASS visibility recovery cancels caller requests without overlap or duplicate schedules');

  const background = await createBrowser({hidden: true});
  try {
    await background.send('Page.addScriptToEvaluateOnNewDocument', {source: intervalTracker});
    await background.navigate('index.html#workflow');
    await background.waitFor(`window.activeIntervals && window.activeIntervals.size === 1`, 'background startup leaves only idle Activity wakeup');
    await background.evaluate(`(() => {
      Object.defineProperty(document, 'hidden', {value: false, configurable: true});
      Object.defineProperty(document, 'visibilityState', {value: 'visible', configurable: true});
      document.dispatchEvent(new Event('visibilitychange'));
      document.dispatchEvent(new Event('visibilitychange'));
    })()`);
    await background.waitFor(`window.activeIntervals.size === 11`, 'background startup resumes without duplicate schedules');
    console.log('PASS background startup does not start hidden polling');
  } finally {
    await background.close();
  }
} finally {
  await evaluate(`(() => {
    window.caoHoldActive = false;
    window.workflowHoldActive = false;
    if (typeof window.caoHoldRelease === 'function') window.caoHoldRelease();
    if (typeof window.workflowRelease === 'function') window.workflowRelease();
    if (window.caoOriginalFetch) window.fetch = window.caoOriginalFetch;
    Object.defineProperty(document, 'hidden', {value: true, configurable: true});
    Object.defineProperty(document, 'visibilityState', {value: 'hidden', configurable: true});
    document.dispatchEvent(new Event('visibilitychange'));
  })()`).catch(() => {});
  for (let attempt = 0; attempt < 50 && browser.inFlightRoutes.size; attempt += 1) {
    await browser.sleep(50);
  }
  await browser.close();
}
