import { renderOrientation } from './orientation.js';

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function valueOrUnknown(value) {
  return value === null || value === undefined ? 'unknown' : value;
}

function formatSeconds(value) {
  return value === null || value === undefined ? 'unknown' : `${value}s`;
}

function renderMapping(id, mapping, firstLabel) {
  const body = document.querySelector(`#${id} tbody`);
  const entries = Object.entries(mapping || {});
  body.replaceChildren(...entries.map(([name, count]) => {
    const row = element('tr');
    row.append(element('th', name), element('td', String(count)));
    row.querySelector('th').scope = 'row';
    return row;
  }));
  if (!entries.length) body.append(element('tr', 'unknown'));
}

function svgNode(tag, attributes = {}) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  return node;
}

function parallelismChart(series) {
  const svg = svgNode('svg', {
    id: 'parallelism-chart', class: 'history-chart', viewBox: '0 0 800 260',
    role: 'img', 'aria-labelledby': 'parallelism-chart-title parallelism-chart-description',
  });
  const title = svgNode('title', {id: 'parallelism-chart-title'});
  title.textContent = 'Observed parallelism over time';
  const description = svgNode('desc', {id: 'parallelism-chart-description'});
  description.textContent = 'Processing run count at each explicit observation. Missing samples and gaps are not zero activity.';
  svg.append(title, description);
  if (!series.length) {
    const text = svgNode('text', {x: 30, y: 50, fill: '#9aacbd'});
    text.textContent = 'No run observations; parallelism is unknown.';
    svg.append(text);
    return svg;
  }
  const maximum = Math.max(1, ...series.map((point) => point.processing));
  const points = series.map((point, index) => {
    const x = series.length === 1 ? 400 : 60 + index * 700 / (series.length - 1);
    const y = 205 - point.processing / maximum * 170;
    return `${x},${y}`;
  });
  svg.append(svgNode('polyline', {points: points.join(' '), fill: 'none', stroke: '#8ee6c2', 'stroke-width': 4}));
  for (const [index, point] of series.entries()) {
    const [x, y] = points[index].split(',');
    const circle = svgNode('circle', {cx: x, cy: y, r: 6, fill: '#8ee6c2'});
    const pointTitle = svgNode('title');
    pointTitle.textContent = `${point.observedAt}: ${point.processing} processing`;
    circle.append(pointTitle);
    svg.append(circle);
  }
  return svg;
}

function parallelismTable(series) {
  const body = document.querySelector('#parallelism-table tbody');
  body.replaceChildren(...series.map((point) => {
    const row = element('tr');
    row.append(element('td', point.observedAt), element('td', String(point.processing)));
    return row;
  }));
}

export function renderStatistics(model) {
  const current = valueOrUnknown(model?.current);
  const past = valueOrUnknown(model?.past);
  document.getElementById('statistics-status').textContent = `${current} current · ${past} past / not current · exact-run identities`;
  renderMapping('provider-table', model?.providers, 'Provider');
  renderMapping('role-table', model?.roles, 'Role');
  renderMapping('health-table', model?.health, 'Health');
  const durations = model?.durations || {};
  document.getElementById('duration-summary').textContent = `Average observed: ${formatSeconds(durations.averageObservedSeconds)} · completed average: ${formatSeconds(durations.averageCompletedSeconds)} · ${valueOrUnknown(durations.covered)} covered · ${valueOrUnknown(durations.censored)} censored · cutoff ${valueOrUnknown(durations.cutoff)}`;
  const parallelism = model?.parallelism || {};
  const series = Array.isArray(parallelism.series) ? parallelism.series : [];
  document.getElementById('parallelism-chart-container').replaceChildren(parallelismChart(series));
  parallelismTable(series);
  document.getElementById('parallelism-summary').textContent = `Average processing: ${valueOrUnknown(parallelism.averageProcessing)} · covered seconds: ${valueOrUnknown(parallelism.coveredSeconds)} · gaps: ${Array.isArray(parallelism.gaps) ? parallelism.gaps.length : 'unknown'}`;
  document.getElementById('delivery-summary').textContent = `Frozen delivery throughput: ${valueOrUnknown(model?.delivery?.throughput)} · velocity: ${valueOrUnknown(model?.delivery?.velocity)} · complete coverage: ${valueOrUnknown(model?.delivery?.coverageComplete)}`;
  document.getElementById('pr-ci-status').textContent = `PR/CI: ${model?.prCi?.status || 'unavailable'} · ${model?.prCi?.reason || 'No verified evidence source'}`;
  document.getElementById('usage-status').textContent = `Provider usage/cost: ${model?.usage?.status || 'unavailable'} · ${model?.usage?.reason || 'No verified evidence source'}`;
  const errors = Array.isArray(model?.errors) ? model.errors : [];
  document.getElementById('statistics-errors').replaceChildren(...errors.map((error) => element('li', error)));
  renderOrientation(document.querySelector('#statistics-view [data-orientation-panel]'), {
    purpose: 'Inspect exact-run statistics without agent rankings or invented zero values.',
    state: `${current} current · ${past} past / not current`,
    attention: errors.length ? `${errors.length} statistics diagnostic(s).`
      : 'PR/CI and provider usage evidence are unavailable or unknown; missing evidence is not zero.',
    nextAction: 'Inspect exact-run coverage below, or open Agents or Activity for current work.',
    alert: errors.length > 0,
  });
}
