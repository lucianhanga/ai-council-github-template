# Tasks

## 1. Credential feasibility and lifecycle foundation

- [x] 1.1 After separate operator confirmation, run the bounded read-only GitHub App user-access-token spike against only the disposable user Project; verify exact GraphQL user/owner/Project/read and short-lived expiry/scope evidence without Project mutation, persistent browser automation, refresh-token persistence, or credential logging, record the sanitized supported/unsupported result, and review an updated design before any Project adapter work if the interactive per-transition model is unsupported.

  Spike evidence (2026-12-14): the device flow produced a bearer user token with `expires_in=28800`, empty OAuth scope, and `viewer=lucianhanga`; exact repository restriction was requested and no refresh token was persisted. The exact Project #24 query returned `project=null` with `FORBIDDEN: Resource not accessible by integration`, so the interactive GitHub App user-token path is **unsupported**. Independent architecture review approved repository-side tasks 1.2, 2.1, 3.1, and repository/PR portions of 3.2. The operator rejected organization ownership and explicitly approved option 2: separate classic PATs with only `read:project`/`project` scope for user-Project operations, no `repo` scope, and no claim of exact Project narrowing. Task 2.2 proceeds only under that revised credential contract.
- [x] 1.2 Add failing tests for fixed operation/scope validation, untrusted-text confinement, publication-journal handoff and lock ordering, repository/item locks, ordered publication/review/lifecycle transitions, bounded secret-free journals, deterministic compaction, and interruption recovery; implement the lifecycle foundation and document its state machine and sanitized operator evidence, then verify focused concurrency, publication-composition, and malformed-journal tests pass.

## 2. Issue and Project lifecycle

- [x] 2.1 Add failing fake-transport tests for complete-publication verification followed by issue close/reopen, comments, labels, milestone changes, exact stable-key/integer/node identity reconciliation, later-revision/human-edit/recreated/closed conflicts, and lost-response recovery; implement the subsequent-lifecycle adapter without duplicating publisher create/edit ownership, update operator guidance, and verify focused issue and journal tests pass without duplicate mutations.
- [x] 2.2 Add failing fake-transport tests for exact classic-PAT scope evidence and separate read/write custody, `repo`/additional-scope and value-reuse refusal, 30-day default/90-day maximum operator-recorded expiry, exact user/owner/Project GraphQL verification, delivery collection, publisher insertion, lifecycle membership/fields/options/status/iteration/priority/native dependencies, changed configuration, existing items, human edits, expiry, and retries; implement the approved option-2 credential path, document its broader-scope and non-API-expiry limits, and verify fresh snapshots, publisher integration, no repository credential use, and no duplicate Project items.

## 3. Exact commits, pushes, and supervised PRs

- [ ] 3.1 Add failing real-Git tests for exact implementer run/baseline/branch binding, changed-path and commit/tree-hash recording, unrelated pre-existing or symlinked content refusal, command-scoped task-branch pushes, protected-main/force-push denial, lost-push reconciliation, and no persistent credential helper; implement commit/push operations and operator guidance, then verify focused real-Git tests pass.
- [ ] 3.2 Add failing real-Git/fake-transport tests for exact-commit independent review and quality gates, review-fix cycles and stale approval, deterministic PR create/update/check recovery, exact head/base/run/required-check evidence, closed/recreated PR conflicts, awaiting-human-merge status, exact merged-commit verification, and merge-request refusal; implement review-gated PR operations and end-to-end correlation, update usage/roadmap guidance, and verify focused lifecycle tests pass without a merge route.

## 4. Integration, review, and live acceptance

- [ ] 4.1 Run focused suites, the complete quality gate, and strict OpenSpec validation; complete independent security/architecture review of credential separation, untrusted content, journals, Git/PR authority, recovery, and human merge gates, fix every verified Critical/Important finding, update implementation/roadmap documentation, and rerun affected checks.
- [ ] 4.2 After separate operator confirmation and successful credential prechecks, use supported disposable resources to exercise approved brief → fresh Project snapshot/issues → implementation commit → exact independent review → task-branch push → tested PR → human merge; prove retry/idempotency, cross-repository denial, remote-edit/recreated-identity conflicts, and secret inspection, record unsupported external cases honestly, and remove local test artifacts without automatic remote deletion.

## Workflow follow-up

- Commit, open a protected PR, wait for required checks, merge after the authorized review decision, and clean up the task worktree/branch.
- Archive the change and sync `github-lifecycle-automation`, `github-credential-broker`, `delivery-visibility`, and `approved-publication` after acceptance.
- Continue epic #102 with #107 only through a separate explicit M4 policy change; do not enable delegated merge implicitly.
