# Tasks

## 1. Durable bootstrap controls

- [x] 1.1 Add failing model tests for bounded job state, one-active-job exclusion, idempotent submission, exact evidence, restart uncertainty, and no secret persistence; implement the locked atomic job model and verify focused tests pass.
- [x] 1.2 Add failing dashboard/API and real-Chrome tests for bootstrap run/resume/reconcile/approval, background responses, eligibility, preserved drafts, accessible statuses, and restart/no-duplicate behavior; implement fixed routes and Workflow controls, then verify they pass. Document the new UI/CLI-equivalent workflow.

## 2. Implementation and independent review controls

- [x] 2.1 Add failing tests for eligible issue selection, focused-change ambiguity, isolated implementation/review launches, exact-run links, dirty-worktree refusal, and recovery; integrate the job controller with existing automation and verify deterministic tests pass.
- [x] 2.2 Add real-Chrome controls for implementation/review eligibility, confirmation, progress, failures, and preserved evidence; verify keyboard/mobile behavior and document that provider availability remains an external gate.

## 3. Host publication and PR controls

- [x] 3.1 Add failing host-broker tests for independent token/loopback checks, exact approved revision publication, credential confinement, conflict recovery, and no browser exposure; implement the bounded host worker and UI publication action, then verify fake-transport tests pass and document the host boundary.
- [x] 3.2 Add failing PR create/merge tests for exact head/base, green required checks, human confirmation, uncertain outcomes, and no bypass/direct push; implement the bounded `gh` adapter and UI controls, then verify fake-adapter tests and usage documentation pass.

## 4. End-to-end acceptance

- [x] 4.1 Run strict OpenSpec validation, full quality gate, and independent architecture/adversarial review; fix every verified critical or major in-scope finding and rerun affected checks.
- [x] 4.2 Run a disposable UI-driven bootstrap-to-implementation/review acceptance with restart/no-duplicate and unauthorized-input checks; record external provider/GitHub limitations honestly and remove generated artifacts.

## Workflow follow-up

- Commit, open a PR, wait for required checks, merge after human approval, and clean up task worktrees/branches.
