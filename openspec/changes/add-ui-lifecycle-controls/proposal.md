# Proposal

## Why

The dashboard can visualize the product lifecycle but cannot initiate or approve it, so operators must alternate between long-running CLI commands and the UI. Direct synchronous buttons would be unreliable, while unrestricted browser authority would violate existing provider, publication, and protected-branch controls.

## What Changes

- Add a durable, bounded server-side job controller for provider-backed work, with persisted identity, stage, status, recovery, and one active job per repository.
- Add dashboard actions for bootstrap run/resume/reconcile and identified-human vision/architecture approval, reusing the existing validators and background status rather than long HTTP requests.
- Add guarded UI execution for approved plan publication, eligible implementation, independent review, and PR creation/merge, each with exact revision/run/CI evidence and explicit human confirmation.
- Preserve all CLI equivalents, action-token/Host/Origin controls, host-only credentials, isolated worktrees, bounded artifacts, read-only evidence views, and human-owned protected-branch decisions. Never expose provider or GitHub credentials to browser code, and never add unrestricted tools or automatic approval.

## Capabilities

### New Capabilities

- `ui-lifecycle-control`: durable, recoverable dashboard initiation and approval of repository lifecycle jobs with exact evidence, human confirmation, and no browser-held credentials.

### Modified Capabilities

- `launcher-automation`: allow equivalent guarded UI implementation/review execution while preserving selection, isolation, exact-run, recovery, and human-approval requirements.
- `approved-publication`: allow equivalent server-side dashboard publication with the same exact revision, separate host credentials, reconciliation, and conflict controls.

## Impact

Adds a bounded job model and server routes plus lifecycle controls in the existing native dashboard. Reuses `council_bootstrap`, `council_automation`, `council_publish`, GitHub/CI evidence, current action-token validation, and existing browser patterns. Separates the dashboard into its own container without provider processes or login volumes so host-action capabilities cannot be inherited or inspected by providers. No new application dependency, automatic commit/merge, unrestricted provider flag, or public dashboard exposure is introduced.
