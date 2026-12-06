# Tasks

## 1. Disposable lifecycle acceptance

- [x] 1.1 Add a failing spawned-repository lifecycle test for updater/restart preservation, bounded read APIs, unauthorized/Origin-invalid actions, explicit retention, native publication preview, and unchanged human gates; implement the minimal harness and verify `python3 -m unittest tests.test_e2e_acceptance -v` exercises it without credential/provider/GitHub writes.
- [x] 1.2 Document the focused acceptance command and its fake-external boundaries in development/usage guidance; verify the documented command runs as written.

## 2. Real-Chrome cross-view acceptance

- [x] 2.1 Add failing browser assertions for all dashboard views, inert malicious text, external-link isolation, keyboard/focus, responsive overflow, CAO outage/last-valid states, and restarted/updated content; implement the focused Chrome runner and verify the Python scenario actually launches Chrome rather than skipping.
- [x] 2.2 Run the existing opt-in non-root document-manager Docker acceptance and record the observed result plus remaining live-provider/GitHub-write limitations in current-state/roadmap documentation.

## 3. Integration

- [x] 3.1 Run the full quality gate and strict OpenSpec validation, obtain independent review, and fix verified findings while keeping #70 separate.
- [ ] 3.2 Commit, open, and merge the PR after GitHub checks pass; close #37 with the exact local E2E/Docker evidence and remaining external limitations, then remove merged branches/worktrees.

## Workflow follow-up

- Archive the tooling-only change after acceptance; no main capability spec is created or modified.
- Keep authenticated Post-it Wall bootstrap acceptance in #70 until its real Kimi gate passes.
