# Tasks

## 1. Exact-run records and manual linking

- [x] 1.1 Add failing `tests/test_runs.py` cases for valid records, stale/reused incarnations, cross-repository/symlink paths, invalid issue/change/role fields, immutable identity, and atomic write failure; verify each failure is actionable and leaves existing records unchanged
- [x] 1.2 Implement `tools/council_runs.py` validation, CAO current-run read, hashed run identity, confined atomic `link` writes, and idempotent last-seen updates; verify all run tests and direct CLI startup pass
- [x] 1.3 Document the run schema and exact `link` command in README/usage guidance; verify `--help` and a validated disposable link work without exposing the CAO token

## 2. Confined run reads and accessible Agents view

- [x] 2.1 Add failing route/browser checks for current/past/unavailable identity derivation, malformed/oversized records, bounded output, no GET side effects, malicious text/links, and independent Workflow/CAO/delivery failures; verify the new route/view are absent before implementation
- [x] 2.2 Implement confined `GET /api/runs` and its validation/error states; verify route, Host, size, symlink, and no-mutation tests pass
- [x] 2.3 Implement native Agents navigation, current/past sections, exact metadata, manual-link guidance, and responsive/focus-preserving rendering; verify JavaScript syntax, dashboard tests, and real Chrome desktop/mobile/keyboard checks
- [x] 2.4 Update current-implementation/architecture guidance for implemented Agents behavior; verify examples match the running dashboard

## 3. Exact-run dialogue state machine

- [x] 3.1 Add failing browser/provider cases for draft, submitting, refused, accepted-not-observed, observed after output-generation advance, uncertain, unsupported Kimi answer, replacement-run refusal, and no automatic retry; verify drafts/messages survive failures
- [x] 3.2 Implement the dialogue state machine using existing server prechecks and exact dispatch/output-generation boundaries; verify focused and existing follow-up/security tests pass
- [x] 3.3 Document every user-visible dialogue state and record real Chrome accepted/observed/uncertain/provider evidence; verify no message text enters run records or controlled logs

## 4. Propagation, smoke, and integration

- [x] 4.1 Add failing updater tests for new shared files and preservation of run records/config/runtime/workflow/dirty worktrees, implement the managed-path additions, and verify adoption/dashboard suites pass
- [x] 4.2 Run the disposable exact-run smoke covering link, replacement, current/past, safe/uncertain dialogue, restart/update preservation, and credential/raw-text non-disclosure; record commands and observed results
- [x] 4.3 Run strict OpenSpec, complete quality gate, Compose/lockfile checks, and independent review; address credible findings with RED→GREEN regressions and rerun all checks
- [ ] 4.4 Open a PR with offline/live evidence for human integration; verify CI and checklist completion without automatic merge

## Workflow follow-up

- Archive `add-safe-agent-workspaces` only after acceptance and human integration.
- Verify the archived result, main `agent-workspaces` spec, issue #34 status, and development project state.
