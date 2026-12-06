# Tasks

## 1. Read-only selection and strict CLI

- [x] 1.1 Add failing tests for fresh/complete eligible selection, excluded/blocked/parent/closed/stale/unapproved/unmapped cases, exact issue/change correlation, ambiguous changes, and no runtime/GitHub side effects; run them before implementation.
- [x] 1.2 Implement `next`, strict issue/change parsing, and current-plan/publication validation; verify focused tests and document the read-only command.

## 2. Safe Git and provider launch

- [x] 2.1 Add failing real-Git tests for separate implementation/review branches/worktrees, exact review base, dirty-worktree refusal, repeat launch, and protected-main preservation; implement preparation and verify it.
- [x] 2.2 Add failing fake-runner/transport tests for fixed CAO arguments, bounded prompts, exact terminal/session/incarnation/provider/worktree matching, CR2 role records, provider failure, ambiguity, and uncertain outcomes; implement internal launch/recording and verify it.
- [x] 2.3 Add failing dispatcher and concurrency/retry/restart tests; wire `next`, `implement`, and `review` into `ai-council` and verify focused CLI/recovery behavior without provider-success claims.

## 3. Ownership and acceptance

- [x] 3.1 Propagate only managed automation/dispatcher/test files; verify snapshots, plans, journals, run records, credentials, and dirty worktrees survive adoption/update.
- [x] 3.2 Run the full quality gate, strict OpenSpec validation, and independent review; fix verified findings and update usage/current-implementation/roadmap documentation.
- [x] 3.3 Spawn a disposable repository and exercise next/implement/retry/restart/update with real Git and CAO availability, recording honest provider or failure evidence.

## 4. Integration

- [x] 4.1 Commit, open, review, and merge the pull request linked to #19 after final GitHub checks pass; close #19 only when the complete M5 scope and recovery evidence are integrated.

## Workflow follow-up

- Archive the integrated change and sync the launcher-automation main spec.
- Final E2E (#37) remains after M1–M5 and CR1–CR4 are all integrated.
