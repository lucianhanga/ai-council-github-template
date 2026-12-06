# Tasks

## 1. Authority and fixed transport

- [x] 1.1 Add failing `tests/test_publish.py` cases for default no-write behavior, stale/missing approval, credential file permissions/path/value separation, fixed hosts/routes, redirects, and bounded responses; run them before implementation.
- [x] 1.2 Implement credential loading, approved-plan gating, fixed bounded GitHub transport, and dry-run CLI; verify focused tests and document the authority boundary.

## 2. Reconciled idempotent publication

- [x] 2.1 Add failing fake-transport tests for duplicate detection, remote human edits/closed issues, ordered create/parent/blocker/project operations, exact response validation, and journal schemas; run them before publication logic.
- [x] 2.2 Implement stable-key reconciliation, native issue/relationship publication, optional project insertion, and bounded atomic journals; verify all fake-transport tests pass.
- [x] 2.3 Add failing interruption/retry/uncertain-response and concurrent-run tests, then implement recovery behavior; verify no duplicate create or false success and document reconciliation.

## 3. Operator integration

- [x] 3.1 Add failing browser/static coverage for the exact host command and no-browser-publish boundary, then implement the Plan preview text and verify real Chrome.
- [x] 3.2 Update usage, architecture, current implementation, and roadmap; verify the documented dry-run command on a disposable approved plan with no credentials.
- [x] 3.3 Add failing updater preservation coverage, then propagate only publisher/test files while preserving plans, journals, credentials, and dirty worktrees.

## 4. Acceptance and integration

- [x] 4.1 Run the full quality gate, strict OpenSpec validation, and independent review; resolve verified findings and disclose whether a separately credentialed live-write smoke was possible.
- [x] 4.2 Commit, open, review, and merge the pull request linked to #17 after final GitHub checks pass.

## Workflow follow-up

- After integration, archive the change and sync the approved-publication main spec.
- Track milestone modeling/publication separately if required; do not infer milestones from unrelated issue titles.
