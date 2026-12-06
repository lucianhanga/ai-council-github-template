# Design

## Context

See proposal.md. `renderWorkflow` already caches native `<details>` nodes by manifest key, updates current content, and restores focused summaries after order/membership changes. It does not delete stale keys. `renderDelivery`/`renderBacklog` already receive independent snapshots but assign status `textContent` unconditionally. Modern accessibility guidance warns that noisy live regions become screen-reader spam; the existing native disclosure/focus pattern remains appropriate.

## Goals / Non-Goals

**Goals:** precise cache pruning and meaningful live-region mutations with real-browser evidence.

**Non-Goals:** no rendering framework, ARIA live-region redesign, `moveBefore()` migration, changed polling interval, suppressed errors, or backend changes.

## Decisions

Build the current node list first, derive its key set, and delete every cached key absent from that set before reconciliation. Existing `replaceChildren` runs only when order/membership changed and continues to restore a surviving focused summary. A removed/re-added key is therefore a new collapsed disclosure; unrelated open/focused nodes are reused. No `moveBefore()` is needed because this change does not add reparenting behavior and existing fallback focus restoration remains necessary for Safari.

Use one local text setter for the two delivery status regions: assign only when the new string differs from `textContent`. This preserves initial population and actual fresh/stale/recovery transitions while producing no DOM mutation for identical polling text. Error collections and all other rendering remain unchanged.

Add browser regressions using the actual polling loop. A modified workflow response removes an open D1 node and later re-adds it; D0 remains the same open/focused node while D1 returns collapsed. MutationObserver counts on Progress/Backlog status stay at zero across unchanged polls, then increase on a fresh fetch failure and recovery.

## Risks / Trade-offs

- **Cache pruning could drop surviving nodes** → derive keys from the just-built current list and assert object identity/focus for a survivor.
- **Text comparison could suppress an error** → test initial failure and recovery transitions explicitly; only identical strings are skipped.
- **Observer timing could be flaky** → observe after initial status settles and span multiple real polling intervals.

## Migration Plan

1. Add the browser regressions and confirm current failures.
2. Apply the two focused JavaScript changes.
3. Run focused Chrome, full gate, strict OpenSpec, and independent review.
4. Merge through PR, close #25/#43, then sync/archive the two capability deltas.

## Open Questions

None.
