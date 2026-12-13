# Design

## Context

Workflow retrieval currently runs at the start of a guarded function that then reads CAO sessions, terminals, and output sequentially. The shared in-flight guard is released only after that entire chain finishes. Nine independent dashboard intervals also have duplicated visibility restart logic. The extended Chrome/CDP test uses fixed sleeps and manually restored global fetch mocks, so a delayed earlier request can hide the actual failure layer.

See proposal.md for motivation and the `workflow-observability` delta for observable requirements.

## Goals / Non-Goals

**Goals:**

- Independent, non-overlapping Workflow polling regardless of CAO read state.
- Bounded requests, cancellation on hide, and one schedule after resume.
- Observable request/render synchronization and guaranteed fixture cleanup.
- Diagnostics that identify the stalled route without exposing credentials or provider text.
- Preserve the current UI, APIs, permissions, and test-runner dependency footprint.

**Non-Goals:**

- No Playwright/Puppeteer migration, new package, API route, browser credential, or dashboard feature.
- No longer timeouts, disabled assertions, automatic provider retries, or changed merge policy.
- No rewrite of unrelated delivery/history/statistics behavior.

## Decisions

### Separate Workflow from the CAO activity chain

Add a dedicated Workflow in-flight controller and interval. Remove Workflow retrieval from the CAO refresh chain while retaining the existing renderer and error handling. Initial startup invokes both independently. Visibility changes cancel and restart each schedule without duplication.

Alternative: leave one shared guard and make the test wait longer. Rejected because the product-level suppression remains.

### Bound each fetch with composed cancellation

`fetchJSON` composes the caller's signal with a fixed 10-second request deadline using `AbortSignal.any` and `AbortSignal.timeout`. This preserves caller cancellation and turns a stalled request into an explicit existing-view error. Each scheduler still prevents overlap. Timeout errors are not treated as successful fresh data.

Alternative: manual timer per request. Rejected because the standard signal composition is simpler and has clearer ownership.

### Keep Chrome/CDP, but synchronize on observable events

Retain the existing `waitFor` helper and use request counters, response completion, rendered node counts, and current form/revision state instead of sleeps used for readiness. Deliberate negative checks may retain a bounded observation window after their triggering event, with a comment explaining that choice.

Wrap fetch mock scopes in guaranteed restoration helpers. Track in-flight request URLs through CDP Network events and include route names, visibility, and fixture counters on timeout; never include authorization headers or response bodies.

Alternatives: adopt Playwright solely for auto-waiting, or replace the full test framework. Rejected as unnecessary dependency and migration scope; the same request/readiness principles are implemented directly.

### Prove independence and recovery

Add focused scenarios that hold a CAO terminal read open while Workflow repeatedly renders, cancel it on hide, and verify exactly one active Workflow request and schedule after resume. Repeat the full extended browser test after the Activity/lifecycle fixtures and the dirty-plan remote-edit scenario.

## Risks / Trade-offs

- More scheduler state → use one shared schedule helper to avoid duplicated timer bugs.
- Fixed request deadline can abort slow valid reads → preserve stale/error state and permit the next explicit poll; do not retry within the same operation.
- Mock helpers can hide assertion scope → retain named scenarios and exact counters.
- Intermittent defects may remain elsewhere → diagnostics identify route ownership and no success is claimed without repeated green runs.

## Migration Plan

Deploy through the normal protected PR and quality gate. Rollback restores the previous scheduler and tests without data or API migration. No provider/session or repository state is changed by the fix itself.
