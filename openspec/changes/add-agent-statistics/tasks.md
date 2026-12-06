# Tasks

## 1. Exact-run statistics and durations

- [x] 1.1 Add failing `tests/test_statistics.py` cases for exact identity, reused terminals, role/provider Unknown, separated health, CAO outage, valid durations, censoring, and explicit averages/coverage; run them before implementation.
- [x] 1.2 Implement `tools/council_statistics.py` current/past, health, and duration derivation; verify focused model tests and document the metric meanings.

## 2. Observed parallelism and capture

- [x] 2.1 Add failing capture/privacy/identity/atomic/idempotency and time-weighted parallelism tests for covered intervals, gaps, outages, and zero samples; run them before capture/derivation code.
- [x] 2.2 Implement bounded locked run observations, loopback CAO capture, and weighted parallelism with gaps/denominators; verify focused tests and document explicit capture.

## 3. Route and Statistics workspace

- [x] 3.1 Add failing route tests for CAO-only current reads, malformed records, no writes/GitHub, response bounds, and unrelated history preservation, then implement `GET /api/statistics` and verify the dashboard suite.
- [x] 3.2 Add failing real-Chrome coverage for navigation, current/past/health/role/provider cards and tables, duration censoring, parallelism SVG/table, unknown-not-zero, keyboard/mobile behavior, and independent failures; implement the native view and verify it.
- [x] 3.3 Update usage/architecture/current implementation/roadmap and exercise fixture capture, restart persistence, and live chart/table rendering without provider credentials.

## 4. Propagation and integration

- [x] 4.1 Add failing updater coverage and propagate only statistics utility/browser/test files; verify all project-owned runtime state and dirty worktrees survive.
- [x] 4.2 Run the full quality gate, strict OpenSpec validation, and independent review; fix verified findings and inspect the final Statistics view.
- [ ] 4.3 Commit, open, review, and merge the pull request linked to #36 after final GitHub checks pass.

## Workflow follow-up

- Archive the integrated change and sync the agent-statistics main spec.
- Do not claim final E2E until M4/M5 and all control-room increments are integrated.
