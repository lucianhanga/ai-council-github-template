import { renderOrientation } from './orientation.js';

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
    const heading = element('h4', finding.id);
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
  const heading = element('h3', reviewer.provider);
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

function artifactSection(review) {
  const details = element('details', '', 'artifact-details');
  details.append(element('summary', `Read reviewed artifact: ${review.artifact}`));
  const status = element('p', 'Open to load the exact reviewed content.', 'artifact-status');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  status.setAttribute('aria-atomic', 'true');
  const output = element('pre');
  output.setAttribute('role', 'region');
  output.setAttribute('aria-label', `Reviewed artifact ${review.artifact}`);
  output.tabIndex = 0;
  const code = element('code', '', 'artifact-content');
  output.append(code);
  details.append(status, output);
  let loading = false;
  let loaded = false;
  details.addEventListener('toggle', async () => {
    if (!details.open || loaded || loading) return;
    loading = true;
    status.textContent = 'Loading exact reviewed content…';
    try {
      const response = await fetch(`/api/review-artifact?review=${encodeURIComponent(review.reviewId)}`, {cache: 'no-store'});
      const payload = await response.json().catch(() => null);
      if (!response.ok) throw new Error(payload?.error || `Request failed (${response.status})`);
      if (!payload || typeof payload.content !== 'string'
          || payload.artifact !== review.artifact || payload.artifactHash !== review.artifactHash) {
        throw new Error('Artifact response did not match the requested review');
      }
      code.textContent = payload.content;
      status.textContent = `Exact reviewed content · SHA-256 ${payload.artifactHash}`;
      loaded = true;
    } catch (error) {
      code.textContent = '';
      status.textContent = `Artifact unavailable: ${error.message}`;
    } finally {
      loading = false;
    }
  });
  return details;
}

function reviewOutcome(review) {
  const reviewers = review.reviewers || [];
  const complete = reviewers.filter((reviewer) => reviewer.status === 'complete').length;
  const findings = reviewers.reduce((total, reviewer) => total + (reviewer.findings || []).length, 0);
  const synthesis = review.synthesis?.status || 'unknown';
  const resolution = review.resolution?.decision || 'resolution pending';
  return `${complete}/2 reviewers complete · ${findings} finding${findings === 1 ? '' : 's'} · synthesis ${synthesis} · ${resolution}`;
}

function reviewBody(review) {
  const body = element('div', '', 'stage-body');
  const details = element('dl', '', 'run-metadata');
  metadata(details, 'Artifact', review.artifact);
  metadata(details, 'SHA-256', review.artifactHash);
  metadata(details, 'Round', `${review.round} of 2 maximum`);
  metadata(details, 'Updated', review.updatedAt);
  body.append(details, artifactSection(review));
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
  const signature = JSON.stringify(review);
  let card = reviewNodes.get(review.reviewId);
  if (!card) {
    card = element('details', '', 'stage review-card');
    card.dataset.reviewId = review.reviewId;
    const summary = element('summary');
    summary.append(element('span', '', 'review-title'), element('span', '', 'status-chip'));
    card.append(summary, element('div'));
    reviewNodes.set(review.reviewId, card);
  }
  if (card.dataset.reviewSignature === signature) return card;
  card.dataset.reviewSignature = signature;
  card.dataset.reviewCurrent = String(Boolean(review.current));
  const title = card.querySelector('.review-title');
  title.replaceChildren(
    element('span', `${review.artifact} · round ${review.round}`, 'review-name'),
    element('span', reviewOutcome(review), 'review-summary'),
  );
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
  const active = document.activeElement;
  const activeCard = active?.closest('.review-card');
  const focus = activeCard ? {
    reviewId: activeCard.dataset.reviewId,
    artifact: Boolean(active.closest('.artifact-details')),
  } : null;
  const selection = window.getSelection();
  let savedSelection = null;
  if (selection.rangeCount) {
    const range = selection.getRangeAt(0);
    if (container.contains(range.commonAncestorContainer)) {
      savedSelection = {
        start: range.startContainer, startOffset: range.startOffset,
        end: range.endContainer, endOffset: range.endOffset,
      };
    }
  }
  const nodes = ordered.map(reviewCard);
  const currentNodes = Array.from(container.children);
  if (currentNodes.length !== nodes.length || currentNodes.some((node, index) => node !== nodes[index])) {
    for (const [index, node] of nodes.entries()) {
      const sibling = container.children[index];
      if (sibling !== node) container.insertBefore(node, sibling || null);
    }
  }
  if (focus) {
    const card = reviewNodes.get(focus.reviewId);
    const target = focus.artifact
      ? card?.querySelector('.artifact-details summary')
      : card?.querySelector(':scope > summary');
    target?.focus();
  }
  if (savedSelection && container.contains(savedSelection.start) && container.contains(savedSelection.end)) {
    const range = document.createRange();
    range.setStart(savedSelection.start, savedSelection.startOffset);
    range.setEnd(savedSelection.end, savedSelection.endOffset);
    selection.removeAllRanges();
    selection.addRange(range);
  }
  for (const [key, node] of reviewNodes) {
    if (!ordered.some((review) => review.reviewId === key)) {
      node.remove();
      reviewNodes.delete(key);
    }
  }
  const errors = Array.isArray(model?.errors) ? model.errors : [];
  document.getElementById('review-errors').replaceChildren(...errors.map((error) => element('li', error)));
  const currentReviews = reviews.filter((review) => review.current);
  const unresolved = currentReviews.some((review) => (
    review.synthesis?.status !== 'complete'
    || (review.reviewers || []).some((reviewer) => reviewer.status !== 'complete')
    || (review.escalation?.required && !review.resolution)
  ));
  renderOrientation(document.querySelector('#review-view [data-orientation-panel]'), {
    purpose: 'Inspect independent architecture evidence and explicit human resolution.',
    state: reviews.length ? `${current} current · ${historical} historical / stale` : 'No architecture reviews',
    attention: errors.length ? `${errors.length} review-record diagnostic(s).`
      : !reviews.length ? 'No architecture review is recorded.'
      : !currentReviews.length ? 'Only historical or stale reviews are available.'
      : unresolved ? 'The current architecture review is incomplete or needs human resolution.'
      : 'No unresolved review escalation is currently recorded.',
    nextAction: currentReviews.length ? 'Expand the current review to inspect exact findings and resolution before approving in Workflow.'
      : 'Return to Workflow to complete the architecture and independent review stages.',
    alert: errors.length > 0,
  });
}
