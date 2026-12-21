import { renderOrientation } from './orientation.js';

let latestModel = null;
let chartMode = 'burndown';
let iterationHandler = null;
let selectedIteration = 'all';

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function svgNode(tag, attributes = {}) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  return node;
}

function chart(series, mode) {
  const svg = svgNode('svg', {
    viewBox: '0 0 800 280', role: 'img', 'aria-labelledby': 'history-chart-title history-chart-description',
    class: 'history-chart', id: 'history-chart',
  });
  const title = svgNode('title', {id: 'history-chart-title'});
  title.textContent = mode === 'burndown' ? 'Burndown: remaining issue count' : 'Burn-up: done and total scope';
  const description = svgNode('desc', {id: 'history-chart-description'});
  description.textContent = mode === 'burndown'
    ? 'Burndown chart of remaining issue counts at each complete observation; gaps are not zero activity.'
    : 'Burn-up chart comparing done issue counts with total scope at each complete observation.';
  svg.append(title, description);
  if (!series.length) {
    const text = svgNode('text', {x: 30, y: 50, fill: '#9aacbd'});
    text.textContent = 'No observations available; no zero-valued history is inferred.';
    svg.append(text);
    return svg;
  }
  const values = mode === 'burndown'
    ? [{'name': 'remaining', 'color': '#f3c77b', 'points': series.map((point) => point.remaining)}]
    : [
      {'name': 'total scope', 'color': '#71c9d4', 'points': series.map((point) => point.total)},
      {'name': 'done', 'color': '#8ee6c2', 'points': series.map((point) => point.done)},
    ];
  const maximum = Math.max(1, ...values.flatMap((value) => value.points));
  for (let index = 0; index <= 4; index++) {
    const y = 25 + index * 45;
    svg.append(svgNode('line', {x1: 60, x2: 770, y1: y, y2: y, stroke: '#34495c'}));
    const label = svgNode('text', {x: 5, y: y + 5, fill: '#9aacbd', 'font-size': 13});
    label.textContent = String(Math.round(maximum * (4 - index) / 4));
    svg.append(label);
  }
  for (const value of values) {
    const points = value.points.map((count, index) => {
      const x = series.length === 1 ? 415 : 60 + index * 710 / (series.length - 1);
      const y = 205 - count / maximum * 180;
      return `${x},${y}`;
    });
    svg.append(svgNode('polyline', {points: points.join(' '), fill: 'none', stroke: value.color, 'stroke-width': 4}));
    for (const [index, count] of value.points.entries()) {
      const x = series.length === 1 ? 415 : 60 + index * 710 / (series.length - 1);
      const y = 205 - count / maximum * 180;
      const circle = svgNode('circle', {cx: x, cy: y, r: 5, fill: value.color});
      const pointTitle = svgNode('title');
      pointTitle.textContent = `${series[index].observedAt}: ${value.name} ${count}`;
      circle.append(pointTitle);
      svg.append(circle);
    }
  }
  return svg;
}

function renderTable(series) {
  const body = document.querySelector('#history-table tbody');
  body.replaceChildren(...series.map((point) => {
    const row = element('tr');
    for (const value of [point.observedAt, point.total, point.done, point.remaining]) {
      row.append(element('td', String(value)));
    }
    return row;
  }));
}

function renderControls(model, onIteration) {
  const select = document.getElementById('history-iteration');
  const values = ['all', 'unscheduled', ...(model?.iterations || []).map((item) => item.id)];
  const current = Array.from(select.options).map((option) => option.value);
  if (current.join(',') !== values.join(',')) {
    select.replaceChildren(...values.map((value) => {
      const metadata = (model?.iterations || []).find((item) => item.id === value);
      const option = element('option', metadata ? metadata.title : value === 'all' ? 'All work' : 'Unscheduled');
      option.value = value;
      return option;
    }));
  }
  select.value = selectedIteration;
  document.getElementById('history-mode').value = chartMode;
  iterationHandler = onIteration;
}

export function selectHistoryIteration(value) {
  selectedIteration = value;
  iterationHandler?.(value);
}

export function setHistoryMode(value) {
  chartMode = value === 'burnup' ? 'burnup' : 'burndown';
  renderHistory(latestModel);
}

export function renderHistory(model, onIteration = iterationHandler, iteration = selectedIteration) {
  latestModel = model;
  selectedIteration = iteration;
  renderControls(model, onIteration);
  const series = Array.isArray(model?.series) ? model.series : [];
  document.getElementById('history-chart-container').replaceChildren(chart(series, chartMode));
  renderTable(series);
  const metrics = model?.metrics || {};
  const baseline = model?.baseline?.missing ? 'baseline missing' : model?.baseline ? 'baseline available' : 'baseline unknown';
  const velocity = metrics.velocity === null || metrics.velocity === undefined ? 'unknown' : `${metrics.velocity}/day provisional`;
  const throughput = Number.isFinite(metrics.throughput) ? metrics.throughput : 'unknown';
  const gaps = Array.isArray(model?.coverage?.gaps) ? model.coverage.gaps.length : 'unknown';
  document.getElementById('history-status').textContent = `${throughput} throughput · velocity ${velocity} · ${baseline} · ${gaps} time gaps`;
  document.getElementById('history-events').replaceChildren(...(model?.events || []).map((event) => element('li', event.summary)));
  const points = model?.points || {};
  document.getElementById('history-points').textContent = points.available
    ? 'Numeric points are available with complete configured coverage.'
    : `Points unavailable: ${points.reason || 'numeric mapping or coverage is unavailable'}`;
  const errors = Array.isArray(model?.errors) ? model.errors : [];
  document.getElementById('history-errors').replaceChildren(...errors.map((error) => element('li', error)));
  const incompleteCoverage = model?.baseline?.missing || (Array.isArray(model?.coverage?.gaps) && model.coverage.gaps.length > 0);
  renderOrientation(document.querySelector('#history-view [data-orientation-panel]'), {
    purpose: 'Understand delivery history from explicit complete observations.',
    state: series.length ? `${series.length} complete observations · ${baseline}` : 'No complete observations',
    attention: errors.length ? `${errors.length} history diagnostic(s).`
      : !series.length ? 'No complete delivery history is available; zero activity is not inferred.'
      : incompleteCoverage ? 'History has a missing baseline or time gaps; those intervals are not zero activity.'
      : 'No current history diagnostics.',
    nextAction: series.length ? 'Choose an iteration or chart, then inspect the observation table and scope corrections.'
      : 'Capture a complete host snapshot before relying on throughput or velocity.',
    alert: errors.length > 0,
  });
}

document.getElementById('history-mode').addEventListener('change', (event) => setHistoryMode(event.target.value));
document.getElementById('history-iteration').addEventListener('change', (event) => selectHistoryIteration(event.target.value));
