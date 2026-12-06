import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const application = process.env.DOCUMENT_MANAGER_URL;
const debugPort = process.env.CHROME_DEBUG_PORT;
let target;
for (let attempt = 0; attempt < 200; attempt++) {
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
async function waitFor(expression, description = expression) {
  for (let attempt = 0; attempt < 80; attempt++) {
    if (await evaluate(expression)) return;
    await sleep(100);
  }
  throw new Error(`Timed out waiting for ${description}: ${await evaluate('document.body?.textContent')}`);
}
async function selectFile(filename) {
  const document = await send('DOM.getDocument');
  const input = await send('DOM.querySelector', {nodeId: document.root.nodeId, selector: '#document-input'});
  await send('DOM.setFileInputFiles', {nodeId: input.nodeId, files: [filename]});
}

await send('Page.enable');
await send('Browser.setDownloadBehavior', {behavior: 'allow', downloadPath: process.env.DOWNLOAD_DIR});
const loaded = new Promise((resolve) => listeners.set('Page.loadEventFired', [resolve]));
await send('Page.navigate', {url: application});
await Promise.race([loaded, sleep(5000).then(() => { throw new Error('Document manager load timeout'); })]);
await waitFor(`document.getElementById('document-form') && document.getElementById('document-status').textContent.includes('0 documents')`, 'empty document library');
await selectFile(process.env.UPLOAD_FILE);
await evaluate(`document.getElementById('document-form').requestSubmit()`);
await waitFor(`document.querySelectorAll('#document-list .document-card').length === 1`, 'uploaded document card');
assert.match(await evaluate(`document.getElementById('document-status').textContent`), /Uploaded/);
assert.match(await evaluate(`document.querySelector('#document-list .document-card').textContent`), /résumé <private>\.txt/);
assert.equal(await evaluate(`document.querySelectorAll('#document-list img').length`), 0);
const href = await evaluate(`document.querySelector('#document-list .document-card a').href`);
assert.match(href, /\/api\/documents\/[0-9a-f-]{36}\/content$/);
await evaluate(`document.querySelector('#document-list .document-card a').click()`);
let downloaded;
for (let attempt = 0; attempt < 80; attempt++) {
  const files = fs.existsSync(process.env.DOWNLOAD_DIR) ? fs.readdirSync(process.env.DOWNLOAD_DIR).filter((name) => !name.endsWith('.crdownload')) : [];
  if (files.length) {
    downloaded = path.join(process.env.DOWNLOAD_DIR, files[0]);
    break;
  }
  await sleep(100);
}
assert.ok(downloaded, 'browser did not download the selected document');
assert.deepEqual(fs.readFileSync(downloaded), Buffer.from([...Buffer.from('browser exact bytes'), 0]));

await selectFile(process.env.EMPTY_FILE);
await evaluate(`document.getElementById('document-form').requestSubmit()`);
await waitFor(`document.getElementById('document-status').textContent.includes('nonempty')`, 'empty upload rejection');
assert.equal(await evaluate(`document.querySelectorAll('#document-list .document-card').length`), 1);
assert.equal(await evaluate(`document.querySelector('#document-list .document-card a').href`), href);

await evaluate(`(() => {
  window.originalDocumentFetch = window.fetch;
  window.fetch = async (input, options) => {
    if (String(input).startsWith('/api/documents?') && options?.method === 'POST') {
      await new Promise((resolve) => setTimeout(resolve, 500));
      return window.originalDocumentFetch(input, options);
    }
    if (String(input) === '/api/documents') throw new Error('injected list refresh outage');
    return window.originalDocumentFetch(input, options);
  };
})()`);
await selectFile(process.env.UPLOAD_FILE);
await evaluate(`document.getElementById('document-form').requestSubmit()`);
await sleep(50);
await selectFile(process.env.EMPTY_FILE);
await waitFor(`document.getElementById('document-status').textContent.includes('list refresh failed')`, 'accepted upload with failed refresh');
assert.match(await evaluate(`document.getElementById('document-status').textContent`), /^Uploaded/);
assert.doesNotMatch(await evaluate(`document.getElementById('document-status').textContent`), /^Upload failed/);
assert.equal(await evaluate(`document.getElementById('document-input').files[0].name`), 'empty.txt');
assert.equal(await evaluate(`document.getElementById('document-status').textContent.includes('newer')`), true);
assert.equal(await evaluate(`window.originalDocumentFetch('/api/documents').then((response) => response.json()).then((model) => model.documents.length)`), 2);
await evaluate(`window.fetch = window.originalDocumentFetch`);
await send('Page.navigate', {url: application});
await waitFor(`document.querySelectorAll('#document-list .document-card').length === 2`, 'accepted document reconciled after refresh outage');

await evaluate(`(() => {
  window.originalDocumentFetch = window.fetch;
  window.fetch = async (input, options) => {
    if (String(input).startsWith('/api/documents?') && options?.method === 'POST') {
      const response = await window.originalDocumentFetch(input, options);
      await response.arrayBuffer();
      throw new TypeError('injected lost response after acceptance');
    }
    return window.originalDocumentFetch(input, options);
  };
})()`);
await selectFile(process.env.UPLOAD_FILE);
await evaluate(`document.getElementById('document-form').requestSubmit()`);
await waitFor(`document.getElementById('document-status').textContent.includes('outcome uncertain')`, 'uncertain upload after lost response');
assert.doesNotMatch(await evaluate(`document.getElementById('document-status').textContent`), /^Upload failed/);
assert.match(await evaluate(`document.getElementById('document-status').textContent`), /reconcile before retrying/i);
assert.equal(await evaluate(`window.originalDocumentFetch('/api/documents').then((response) => response.json()).then((model) => model.documents.length)`), 3);
await evaluate(`window.fetch = window.originalDocumentFetch`);

await evaluate(`document.getElementById('document-input').focus()`);
await send('Input.dispatchKeyEvent', {type: 'rawKeyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
assert.equal(await evaluate(`document.activeElement.id`), 'upload-button');
assert.notEqual(await evaluate(`getComputedStyle(document.getElementById('upload-button')).outlineStyle`), 'none');
await send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
assert.equal(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth`), true);
await send('Emulation.clearDeviceMetricsOverride');
console.log('PASS document manager browser');
socket.close();
