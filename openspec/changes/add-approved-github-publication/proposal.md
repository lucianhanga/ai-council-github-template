# Proposal

## Why

The merged Plan workspace produces a validated, approved local preview, but an operator cannot publish it. M3 needs a host-only publication command that creates the planned issues and native relationships without exposing a write credential to the browser or duplicating existing work.

## What Changes

- Add `tools/council_publish.py` with dry-run default and explicit `--apply --revision <hash>` execution.
- Require current human-approved plan content, configured repository identity, a separate owner-only write credential, and the existing read credential for remote reconciliation.
- Detect stable-key duplicates, accept only exact existing content for idempotent retries, and refuse human-edited or closed remote issues.
- Create issues in dependency order, add native parent/sub-issue and blocked-by relationships, and optionally add issues to the configured GitHub Project.
- Record bounded project-owned publication journals for interrupted-run recovery; preserve unrelated plan/runtime/worktree state.
- Show the exact host command in the Plan preview and document credential provisioning and limitations.
- Add fixed-request, credential, conflict, retry, interruption, and no-write tests without claiming a live write smoke without a separate token.

## Capabilities

### New Capabilities

- `approved-publication`: explicitly approved, reconciled, idempotent publication of local plans to GitHub Issues and native relationships.

### Modified Capabilities

None. The dependency-planning preview remains no-write; this capability adds a separate host-run authority boundary.

## Impact

- Uses Python standard library HTTP and existing planning/configuration/runtime conventions; no new dependency or browser write credential.
- Writes only to the explicitly configured repository on explicit `--apply`.
- Advances issue #17; milestone design and later M4/M5 remain separate work.
