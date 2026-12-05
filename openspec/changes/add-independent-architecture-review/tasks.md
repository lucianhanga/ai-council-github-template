# Tasks

## 1. Exact-revision records and CLI

- [x] 1.1 Add failing `tests/test_council_review.py` coverage for exact-field schemas, deterministic review identity, confined artifact paths, restrictive file modes, symlink refusal, atomic writes, and round limits; run it and confirm the new cases fail before implementation.
- [x] 1.2 Implement `tools/council_review.py start` with exact artifact hashing and pending Claude Code/Codex entries; verify new revisions preserve prior records, a second round is allowed only under the defined retry rule, and a third round is refused.
- [x] 1.3 Implement `assign` and `record` with exact CR2 provider/run provenance, repository-confined worktrees, current artifact hashes, and bounded structured findings; verify pending/running/complete/failed/stale behavior and that malformed or missing findings cannot partially update a review.
- [x] 1.4 Document the review record boundary and `start`/`assign`/`record` commands in the existing usage and architecture documentation; verify the documented read-only CLI examples against a disposable project.

## 2. Confined reads and Review view

- [x] 2.1 Add failing route tests for `GET /api/reviews` covering bounded valid records, malformed-record diagnostics, symlink/path refusal, aggregate limits, and isolation from unrelated dashboard state; run them and confirm the new endpoint cases fail before implementation.
- [x] 2.2 Implement the confined, read-only reviews endpoint and verify it never serves artifact content, launches providers, writes runtime state, or contacts GitHub.
- [x] 2.3 Add failing real-Chrome cases to `tests/browser_regressions.mjs`/`tests/test_browser_regressions.py` for Review navigation, keyboard/focus behavior, responsive layout, current-versus-stale evidence, finding/synthesis/escalation text, hostile markup, and independent polling failure; run them before the UI implementation.
- [x] 2.4 Implement the native Review view after Agents using the approved visual theme while preserving Workflow as default and existing Agents/Progress/Backlog behavior; verify the committed browser suite and document the new view and endpoint.

## 3. Synthesis and human resolution

- [x] 3.1 Add failing tests for `synthesize --findings <json-file>` and `resolve` covering incomplete/missing/stale/failed reviewers, exact Kimi run provenance, structured-input validation, minority-finding preservation, material disagreement, final-round provider failure, two-round refusal, and identified human decisions; run them before implementation.
- [x] 3.2 Implement bounded Kimi synthesis transitions and explicit human resolution without modifying reviewer evidence or inferring approval; verify all new runtime and browser regressions pass and document the commands and fail-closed behavior.
- [x] 3.3 Exercise real provider/output conversion in a disposable project where providers are available, recording exact run links and structured findings; verify unavailable, timed-out, malformed, or disagreeing output remains visibly incomplete/escalated and never becomes approval.

## 4. Propagation and acceptance

- [x] 4.1 Add failing adoption/update coverage for new template-owned review utility, dashboard, and test paths, then implement the minimal managed-path changes; verify existing review history, runtime records, project-owned documents, and dirty worktrees remain untouched.
- [x] 4.2 Run a disposable exact-revision council smoke with separate Claude Code and Codex worktrees/run links and a distinct Kimi synthesis run; verify the dashboard presents both reviewers, structured evidence, disagreement/escalation, and human resolution, or records honest incomplete evidence if a provider is unavailable.
- [x] 4.3 Run the full project quality gate, committed real-browser suite, and strict OpenSpec validation; obtain independent implementation review, resolve verified findings, and verify the final diff contains only approved M2 files.
- [ ] 4.4 Open the M2 pull request with test and provider evidence, address CI/review feedback, and verify all required checks pass before human-authorized integration.

## Workflow follow-up

- Archive the change after implementation, review, and integration requirements are satisfied.
- Sync the accepted architecture-review delta to the main specs and verify the archived result.
