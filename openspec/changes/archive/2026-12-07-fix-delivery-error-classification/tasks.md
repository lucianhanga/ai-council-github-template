# Tasks

## 1. Delivery error classification

- [x] 1.1 Add a failing 403/Retry-After collector regression asserting rate-limited code and retry hint without changing existing 403-primary/429 cases; implement the predicate and verify focused collector tests.
- [x] 1.2 Add failing real-API regressions for malformed/non-object delivery config, generic malformed-runtime handling, bounded sanitized diagnostics, no network, and byte preservation; implement the separate config-invalid branch and verify focused dashboard tests.
- [x] 1.3 Update usage/current-state/roadmap documentation for #41/#42 and verify the documented behavior through focused tests.

## 2. Integration

- [x] 2.1 Run the full quality gate and strict OpenSpec validation, obtain independent review, and fix verified findings.
- [x] 2.2 Commit, open, and merge the PR after GitHub checks pass; close #41/#42 and remove merged branches/worktrees.

## Workflow follow-up

- Sync the ADDED delivery requirements and archive after integration.
- Keep #70 authenticated provider acceptance separate.
