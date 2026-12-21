# Tasks

## 1. Guarded discovery replacement

- [x] 1.1 Add failing deterministic tests for failed/uncertain discovery reconciliation, absent old/replacement sessions, existing vision refusal, active-session refusal, unavailable session evidence, one persisted unique replacement, and uncertain-launch recovery; implement the narrow discovery branch and forced-new artifact launch, then verify the focused bootstrap recovery tests pass without changing synthesis reconciliation.
- [x] 1.2 Update the bootstrap recovery operator guidance to distinguish vanished discovery from synthesis and verify the documented UI/CLI reconciliation action matches the implementation.

## 2. Integration and supervised acceptance

- [x] 2.1 Run the focused suites, complete quality gate, strict OpenSpec validation, and independent security/recovery review; fix every verified Critical or Important finding and rerun affected checks.
- [ ] 2.2 Update the existing Post-it Wall instance non-destructively, reconcile its preserved failed discovery, and verify that one authenticated replacement produces `docs/product/vision.md` and advances beyond the previous missing-artifact failure without deleting existing runtime or worktree evidence.

## Workflow follow-up

- Commit, open a protected PR, wait for required checks, merge after the authorized review decision, and clean up the task worktree/branch.
- Archive the change and sync the `product-bootstrap` capability after acceptance.
