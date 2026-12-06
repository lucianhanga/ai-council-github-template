# Tasks

## 1. Observation capture and retention

- [x] 1.1 Add failing `tests/test_history.py` cases for complete-only capture, exact privacy/schema fields, deterministic identity, idempotency, file modes, locking, malformed/symlink inputs, and collection bounds; run them before implementation.
- [x] 1.2 Implement `tools/council_history.py` capture and locked atomic storage, integrate successful host sync with explicit history errors, and verify focused tests.
- [x] 1.3 Add failing 90-day/expired, maximum-count, explicit purge, and byte-preservation tests, then implement retention inspection/purge and document the commands.

## 2. Historical model and API

- [x] 2.1 Add failing derivation tests for iteration selection, baseline/cutoff/gaps, burndown/burn-up, unique throughput, provisional velocity, additions/removals/reopens, iteration/estimate changes, and numeric-point coverage; run them before derivation code.
- [x] 2.2 Implement the bounded historical model and `GET /api/history` query allowlist; add failing route/no-network/invalid-record/response-bound tests before the route and verify the dashboard suite.

## 3. Accessible History workspace

- [x] 3.1 Add failing real-Chrome coverage for navigation/default preservation, iteration/chart controls, SVG title/description, equivalent table, scope/reopen/coverage text, keyboard/mobile behavior, and independent failure recovery; run it before UI implementation.
- [x] 3.2 Implement the native History view and independent polling using the approved theme; verify committed browser/syntax tests and document the operator workflow.
- [x] 3.3 Exercise live fixture capture, repeated capture, restart persistence, and explicit purge without GitHub credentials; record honest evidence in current-implementation/roadmap docs.

## 4. Propagation and integration

- [x] 4.1 Add failing updater coverage and propagate only utility/browser/test files; verify observations, snapshots, runtime state, documents, and dirty worktrees survive.
- [x] 4.2 Run the full quality gate, strict OpenSpec validation, and independent review; resolve verified findings and inspect the live chart/table.
- [x] 4.3 Commit, open, review, and merge the pull request linked to #35 after final GitHub checks pass.

## Workflow follow-up

- Archive the integrated change and sync the delivery-history main spec.
- Start CR4 only after CR2 and CR3 contracts are integrated; do not infer agent usage or subscription costs.
