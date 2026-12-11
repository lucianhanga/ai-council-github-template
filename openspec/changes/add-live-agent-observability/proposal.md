# Proposal

## Why

A provider can finish writing an artifact just after the bootstrap controller checks it, leaving a failed job with a valid but unrecorded artifact and no safe adoption path. At the same time, lifecycle status alone does not let the operator observe what agents are doing or follow provider output as it arrives.

## What Changes

- Adopt a late provider artifact only after validating its exact completed/idle terminal, provider, session, incarnation, working directory, and bounded current content; resume without resending the prompt.
- Add bounded lifecycle transition history so operators can distinguish submission, execution, waiting, recovery, failure, and completion rather than seeing one unchanged job stage.
- Add an accessible live activity view with exact current terminal identity and incremental output from CAO's append-only byte-range log, including paused/following, unavailable, replaced, and truncated states.
- Show provider output chunks and lifecycle/communication events chronologically without persisting a second raw transcript, exposing credentials, or claiming token usage metrics that CAO does not expose.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-inception`: add exact-evidence late-artifact adoption and no-duplicate recovery requirements.
- `workflow-observability`: add bounded lifecycle event history and live incremental provider activity requirements.

## Impact

Changes bootstrap artifact recovery, lifecycle job records, bounded dashboard proxy routes, native browser views, tests, and usage/current-implementation documentation. Reuses CAO identity/read APIs and the existing separate dashboard/CAO services. Adds no dependency, credential channel, provider flag, automatic approval, or persistent raw transcript store.
