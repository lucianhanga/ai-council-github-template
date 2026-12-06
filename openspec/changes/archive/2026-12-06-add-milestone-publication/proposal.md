# Proposal

## Why

M3 can plan and publish issues and native relationships, but it cannot yet create milestones or assign issues to them as required by issue #17. This leaves M4 blocked and forces operators to manually reconstruct release grouping in GitHub.

## What Changes

- Add bounded, stable-key milestones with titles, descriptions, optional due dates, and open state to the existing exact-revision plan.
- Allow each work item to reference zero or one planned milestone; reject missing references, duplicate milestones, and unsafe deletion without losing unrelated plan content.
- Extend the Plan workspace with milestone create/edit/delete controls, item assignment, approval revision visibility, and a no-write milestone operation preview.
- Reconcile remote milestones by stable key before issue mutation, create or safely update them with the separate write credential, assign their integer numbers to issues, and record accepted identities and operations in the recoverable journal.
- Preserve human-edit conflicts, bounded fixed transport, separate credentials, and honest uncertain outcomes; no browser GitHub mutation or automatic live-write claim.
- Migrate existing plans without inventing milestones and make any resulting content revision change explicitly stale for reapproval.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `dependency-planning`: milestone records, item assignment, revision-safe mutations, accessible editing, and no-write preview operations.
- `approved-publication`: stable-key milestone reconciliation, ordered milestone/issue publication, assignment, and interruption-safe journaling.

## Impact

Affects `tools/council_planning.py`, `tools/council_publish.py`, the guarded planning routes and native Plan UI in `tools/council_dashboard.py`, planning/publication/browser/update tests, project-owned plan and journal compatibility, documentation, and issue #17. No new dependency, credential, GitHub workflow, or dashboard write authority is introduced.
