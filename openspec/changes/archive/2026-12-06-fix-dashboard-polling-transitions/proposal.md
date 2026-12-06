# Proposal

## Why

Workflow polling retains removed manifest nodes in its browser cache, so re-added nodes can resurrect stale expansion state. Delivery polling also rewrites polite status text every three seconds even when nothing changed, creating needless screen-reader announcements. Issues #25 and #43 are small, related polling-transition corrections in the existing dashboard.

## What Changes

- Prune removed manifest keys from the Workflow node map while retaining surviving native disclosures and focused summaries; re-added nodes start from current manifest state.
- Update Progress and Backlog live-region text only on actual text transitions, while preserving fresh errors and state changes.
- Add real-Chrome regressions for removal/re-addition, surviving expansion/focus, unchanged polling mutations, and fresh error/recovery announcements.
- Update current-state/usage documentation and close #25/#43 after reviewed integration.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workflow-observability`: dynamic polling removes stale browser node state while preserving surviving interactions.
- `delivery-visibility`: accessible polling avoids unchanged live-region rewrites without hiding meaningful transitions.

## Impact

Modifies `tools/dashboard/app.js`, `tools/dashboard/delivery.js`, and the existing real-Chrome regression script. No new dependency, API, credential, runtime state, or external authority.
