const reviewNodes = new Map();

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function metadata(list, label, value) {
  if (value === null || value === undefined || value === '') return;
  list.append(element('dt', label), element('dd', String(value)));
}

function findingList(findings) {
  const list = element('ul', '', 'finding-list');
  if (!findings.length) {
    list.append(element('li', 'No structured findings recorded.', 'empty-state'));
    return list;
  }
  for (const finding of findings) {
    const item = element('li', '', 'finding-card');
    const heading = element('h5', finding.id);
    heading.append(element('span', finding.severity, 'status-chip'));
    item.append(
      heading,
      element('p', finding.evidence, 'finding-evidence'),
      element('p', `Location: ${finding.location}`, 'finding-location'),
    );
    list.append(item);
  }
  return list;
}

function reviewerSection(reviewer) {
  const section = element('section', '', 'reviewer-card');
  const heading = element('h4', reviewer.provider);
  heading.append(element('span', reviewer.status, 'status-chip'));
  const details = element('dl', '', 'run-metadata');
  metadata(details, 'Exact run', reviewer.runId || 'Not assigned');
  section.append(heading, details, findingList(reviewer.findings || []));
  return section;
}

function synthesisGroup(title, entries) {
  const section = element('section', '', 'synthesis-group');
  section.append(element('h4', title));
  const list = element('ul', '', 'synthesis-list');
  if (!entries.length) {
    list.append(element('li', 'None recorded.', 'empty-state'));
  }
  for (const entry of entries) {
    const references = (entry.references || []).map((reference) => `${reference.provider}/${reference.findingId}`).join(', ');
    const item = element('li', entry.summary);
    if (references) item.append(element('p', `Finding references: ${references}`, 'finding-location'));
    list.append(item);
  }
  section.append(list);
  return section;
}

function reviewBody(review) {
  const body = element('div', '', 'stage-body');
  const details = element('dl', '', 'run-metadata');
  metadata(details, 'Artifact', review.artifact);
  metadata(details, 'SHA-256', review.artifactHash);
  metadata(details, 'Round', `${review.round} of 2 maximum`);
  metadata(details, 'Updated', review.updatedAt);
  body.append(details);
  const reviewers = element('div', '', 'reviewer-grid');
  reviewers.append(...(review.reviewers || []).map(reviewerSection));
  body.append(reviewers);
  const synthesis = review.synthesis || {};
  const synthesisSection = element('section', '', 'delivery-panel review-synthesis');
  const synthesisHeading = element('h3', 'Kimi synthesis');
  synthesisHeading.append(element('span', synthesis.status || 'unknown', 'status-chip'));
  const synthesisMetadata = element('dl', '', 'run-metadata');
  metadata(synthesisMetadata, 'Exact run', synthesis.runId || 'Not assigned');
  synthesisSection.append(
    synthesisHeading,
    synthesisMetadata,
    synthesisGroup('Agreement', synthesis.agreement || []),
    synthesisGroup('Disagreement', synthesis.disagreement || []),
    synthesisGroup('Unresolved findings', synthesis.unresolved || []),
  );
  body.append(synthesisSection);
  const escalation = review.escalation || {};
  body.append(element(
    'p',
    escalation.required
      ? `Human escalation required: ${escalation.reason || 'material issue'} (${escalation.status || 'pending'})`
      : 'Human escalation is not currently required.',
    'review-escalation',
  ));
  const resolution = element('section', '', 'delivery-panel review-resolution');
  resolution.append(element('h3', 'Human resolution'));
  if (review.resolution) {
    const values = element('dl', '', 'run-metadata');
    metadata(values, 'Approver', review.resolution.approver);
    metadata(values, 'Decision', review.resolution.decision);
    metadata(values, 'Resolved at', review.resolution.resolvedAt);
    resolution.append(values, element('p', review.resolution.rationale));
  } else {
    resolution.append(element('p', 'No human resolution recorded. Provider status is not approval.', 'empty-state'));
  }
  body.append(resolution);
  return body;
}

function reviewCard(review) {
  let card = reviewNodes.get(review.reviewId);
  if (!card) {
    card = element('details', '', 'stage review-card');
    card.dataset.reviewId = review.reviewId;
    const summary = element('summary');
    summary.append(element('span', '', 'review-title'), element('span', '', 'status-chip'));
    card.append(summary, element('div'));
    reviewNodes.set(review.reviewId, card);
  }
  card.dataset.reviewCurrent = String(Boolean(review.current));
  card.querySelector('.review-title').textContent = `${review.artifact} · round ${review.round}`;
  card.querySelector('summary .status-chip').textContent = review.current ? 'current revision' : 'historical / stale';
  card.querySelector(':scope > div').replaceChildren(reviewBody(review));
  return card;
}

export function renderReviews(model) {
  const reviews = Array.isArray(model?.reviews) ? model.reviews : [];
  const current = reviews.filter((review) => review.current).length;
  const historical = reviews.length - current;
  document.getElementById('review-status').textContent = reviews.length
    ? `${current} current · ${historical} historical / stale`
    : 'No architecture reviews recorded.';
  const ordered = [...reviews].sort((left, right) => (
    Number(right.current) - Number(left.current) || String(right.updatedAt).localeCompare(String(left.updatedAt))
  ));
  const container = document.getElementById('review-list');
  const nodes = ordered.map(reviewCard);
  const currentNodes = Array.from(container.children);
  if (currentNodes.length !== nodes.length || currentNodes.some((node, index) => node !== nodes[index])) {
    container.replaceChildren(...nodes);
  }
  for (const [key, node] of reviewNodes) {
    if (!ordered.some((review) => review.reviewId === key)) {
      node.remove();
      reviewNodes.delete(key);
    }
  }
  const errors = Array.isArray(model?.errors) ? model.errors : [];
  document.getElementById('review-errors').replaceChildren(...errors.map((error) => element('li', error)));
}
