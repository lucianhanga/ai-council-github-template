export async function createBrowser({hidden = false} = {}) {
  const dashboard = process.env.DASHBOARD_URL;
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
  const inFlightRoutes = new Map();
  const requestCounts = new Map();
  const responseCounts = new Map();
  const pageErrors = [];
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(event.data);
    if (message.id) {
      const entry = pending.get(message.id);
      if (!entry) return;
      pending.delete(message.id);
      if (message.error) entry.reject(new Error(JSON.stringify(message.error)));
      else entry.resolve(message.result);
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      pageErrors.push(message.params.exceptionDetails?.text || 'Browser exception');
    }
    if (message.method === 'Network.requestWillBeSent') {
      const route = new URL(message.params.request.url).pathname;
      inFlightRoutes.set(message.params.requestId, route);
      requestCounts.set(route, (requestCounts.get(route) || 0) + 1);
    }
    if (message.method === 'Network.loadingFinished' || message.method === 'Network.loadingFailed') {
      const route = inFlightRoutes.get(message.params.requestId);
      if (route) responseCounts.set(route, (responseCounts.get(route) || 0) + 1);
      inFlightRoutes.delete(message.params.requestId);
    }
    for (const resolve of listeners.get(message.method) || []) resolve(message.params);
    listeners.delete(message.method);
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
  async function waitFor(expression, description = expression) {
    for (let attempt = 0; attempt < 300; attempt++) {
      if (await evaluate(expression)) return;
      await sleep(100);
    }
    const diagnostic = await evaluate(`({
      location: location.href,
      readyState: document.readyState,
      connection: document.getElementById('connection-status')?.textContent,
      workflow: document.getElementById('workflow-status')?.textContent,
      workflowNodes: document.querySelectorAll('#workflow-stages .workflow-node').length,
      workflowCalls: window.e2eWorkflowCalls,
      workflowFixture: window.e2eWorkflow ? Object.fromEntries(Object.entries(window.e2eWorkflow).map(([key, value]) => [key, Array.isArray(value) ? value.length : typeof value])) : null,
      agents: document.getElementById('agents-status')?.textContent,
      bootstrap: document.getElementById('bootstrap-status')?.textContent,
      create: document.getElementById('plan-create-status')?.textContent,
      plan: document.getElementById('plan-status')?.textContent,
      initialized: document.getElementById('plan-create-form')?.dataset.initialized,
      cards: document.querySelectorAll('.plan-card').length,
      visibility: document.visibilityState,
      hidden: document.hidden,
      history: document.getElementById('history-status')?.textContent,
      historyErrors: document.getElementById('history-errors')?.textContent,
      historyTable: document.getElementById('history-table')?.textContent,
      activityCards: document.querySelectorAll('.activity-card').length,
      activityRangeCalls: window.activityRangeCalls,
      fixturePendingRoute: window.caoHoldPendingRoute || null,
      activeIntervalCount: window.activeIntervals?.size,
    })`);
    diagnostic.inFlightRoutes = [...new Set(inFlightRoutes.values())];
    diagnostic.configRequests = requestCount('/api/dashboard/config');
    diagnostic.configResponses = responseCount('/api/dashboard/config');
    diagnostic.pageErrors = [...pageErrors];
    throw new Error(`Timed out waiting for ${description}: ${JSON.stringify(diagnostic)}`);
  }
  await send('Page.enable');
  await send('Page.addScriptToEvaluateOnNewDocument', {source: `
    Object.defineProperty(document, 'hidden', {value: ${JSON.stringify(hidden)}, configurable: true});
    Object.defineProperty(document, 'visibilityState', {value: ${JSON.stringify(hidden ? 'hidden' : 'visible')}, configurable: true});
  `});
  await send('Page.bringToFront');
  await send('Runtime.enable');
  await send('Network.enable');
  const requestCount = (route) => requestCounts.get(route) || 0;
  async function waitForRequest(route, previous) {
    for (let attempt = 0; attempt < 300; attempt++) {
      if (requestCount(route) > previous) return;
      await sleep(100);
    }
    await waitFor('false', `request to ${route}`);
  }
  const responseCount = (route) => responseCounts.get(route) || 0;
  async function waitForResponse(route, previous) {
    for (let attempt = 0; attempt < 300; attempt++) {
      if (responseCount(route) > previous) return;
      await sleep(100);
    }
    await waitFor('false', `response from ${route}`);
  }
  return { evaluate, navigate, waitFor, waitForRequest, waitForNextRequest: (route) => waitForRequest(route, requestCount(route)), waitForResponse, waitForNextResponse: (route) => waitForResponse(route, responseCount(route)), requestCount, responseCount, sleep, send, inFlightRoutes, close: async () => {
    await fetch(`http://127.0.0.1:${debugPort}/json/close/${target.id}`).catch(() => {});
    socket.close();
  } };
}
