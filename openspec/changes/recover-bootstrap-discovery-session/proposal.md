# Proposal

## Why

A failed discovery followed by a CAO/container restart currently cannot recover: ordinary resume expects a late vision artifact, while explicit reconciliation rejects every stage except synthesis. The operator is blocked even when no artifact exists and CAO proves the recorded discovery session is absent.

## What Changes

- Allow explicit reconciliation of a failed or uncertain discovery whose recorded provider session is absent and whose vision artifact does not exist.
- Persist and launch exactly one unique replacement discovery session without rerunning completed artifacts or accepting output from the old session.
- Preserve existing synthesis reconciliation, late-artifact validation, active-session refusal, historical records, and human approval gates.
- Add deterministic recovery tests and validate the fix through the existing Post-it Wall bootstrap before integration.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `product-bootstrap`: extend exact-stage recovery to a vanished failed or uncertain discovery session under the existing reconciliation evidence and uniqueness constraints.

## Impact

Affects `tools/council_bootstrap.py`, focused provider-recovery tests, and operator documentation. No new dependency, credential channel, provider flag, workflow permission, or automatic remote action is proposed.
