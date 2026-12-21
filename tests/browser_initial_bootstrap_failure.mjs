import assert from 'node:assert/strict';
import { createBrowser } from './browser_cdp.mjs';

const browser = await createBrowser();
const { evaluate, navigate, send } = browser;
try {
  await send('Page.addScriptToEvaluateOnNewDocument', {source: `
    window.__originalBootstrapFetch = window.fetch;
    window.fetch = (input, options) => String(input) === '/api/bootstrap'
      ? Promise.reject(new Error('initial bootstrap read unavailable'))
      : window.__originalBootstrapFetch(input, options);
  `});
  await navigate('#workflow');
  await browser.waitFor(`document.querySelector('#workflow-view [data-orientation="state"]')?.textContent.includes('Unknown state')`, 'initial bootstrap failure orientation');
  const initialFailure = await evaluate(`({
    purpose: document.querySelector('#workflow-view [data-orientation="purpose"]').textContent,
    attention: document.querySelector('#workflow-view [data-orientation="attention"]').textContent,
    action: document.querySelector('#workflow-view [data-orientation="nextAction"]').textContent,
    currentStage: document.getElementById('bootstrap-current-stage').textContent,
  })`);
  assert.match(initialFailure.purpose, /Product bootstrap/);
  assert.match(initialFailure.attention, /unavailable|cannot be determined/i);
  assert.match(initialFailure.action, /retry|wait/i);
  assert.match(initialFailure.currentStage, /Unknown state/);
  console.log('PASS initial bootstrap failure orientation');
} finally {
  await browser.close();
}
