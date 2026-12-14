# Proposal

## Why

M1/M2 provision a repository and protect host credentials, but they do not correlate an approved plan item through issue/Project state, implementation commits, and a tested PR. M3 must automate that lifecycle without weakening exact-run evidence or human merge control; live M2 acceptance also proved that repository-only App access does not authorize a user-owned Project.

## What Changes

- Add a fixed host lifecycle controller that consumes the existing approved publication journal for issue create/edit and initial Project insertion, then adds close/reopen, comments, labels, milestone, Project-field, and native-dependency operations with conflict reconciliation.
- Correlate plan item stable key → publication/issue → implementation run → exact commit and independent review → task-branch push → PR, preserving human approval, unrelated dirty work, remote edits, and exact head/base/check evidence.
- Reuse M2 per-operation repository credentials for issue, branch, and PR operations; add no ambient browser/provider credential channel and no direct protected-main push or delegated merge.
- Add an explicit Project-credential feasibility gate for delivery reads, publisher insertion, and lifecycle mutations. Validate a supported user-owned Project path without assuming that App registration grants `organization_projects`; do not silently broaden to organization provisioning or a classic PAT.
- Add deterministic fake-transport/real-Git tests, independent security review, and separately authorized disposable acceptance from an approved brief through a tested PR and human merge, recording unsupported credential combinations honestly.

## Capabilities

### New Capabilities

- `github-lifecycle-automation`: approved issue/Project mutation, exact development-run correlation, task-branch commits/pushes, PR lifecycle, and recoverable end-to-end evidence under supervised human merges.

### Modified Capabilities

- `github-credential-broker`: add fresh, interactive, host-only user-Project authorization with exact expiry/scope evidence and no persisted refresh token when installation tokens cannot support the configured Project.
- `delivery-visibility`: allow collection to use the verified Project-specific credential needed for a fresh eligible-work snapshot.
- `approved-publication`: allow publisher Project insertion to use the verified Project-specific credential independently of repository issue credentials.

Isolated agent launching retains its existing capability boundary.

## Impact

Adds a focused host lifecycle module and journals, integrates existing publication, delivery, automation, host-job, and broker adapters, and adds operator/roadmap documentation and tests. Issue #106 owns acceptance under epic #102. No new package dependency, CI workflow, provider/Docker permission, organization enablement, or M4 merge-policy change is proposed.
