# Proposal

## Why

The extended real-Chrome regression intermittently blocks PRs when the Workflow view stops polling after Activity/lifecycle scenarios. Workflow currently shares an in-flight guard with a sequential CAO request chain, while the test relies on fixed sleeps and manually restored fetch mocks. This creates avoidable timing failures and can leave one stalled CAO read suppressing unrelated workflow updates.

## What Changes

- Give Workflow polling its own guarded lifecycle so pending CAO activity requests cannot suppress it.
- Add bounded per-request cancellation and honest stale/error behavior without changing dashboard authority or the visual design.
- Replace timing-only browser assumptions with observable request/render conditions and guaranteed mock restoration.
- Add a regression that deliberately stalls a CAO request while Workflow continues to poll and render.
- Add diagnostics that distinguish an active request, stopped timer, hidden document, and fixture error; retain the existing dependency-free Chrome/CDP runner.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workflow-observability`: Workflow polling remains independent and recoverable when unrelated provider activity is slow, unavailable, hidden, or resumed.

## Impact

Affects `tools/dashboard/app.js`, `tests/browser_regressions.mjs`, and focused browser test diagnostics. No new package, service, credential path, API route, dashboard action, or provider permission is introduced. Issue #109 owns the defect and acceptance evidence.
