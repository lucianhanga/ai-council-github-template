# Design

## Context

See proposal.md and the `product-bootstrap` delta. `run_inception` currently routes every explicit reconciliation directly to synthesis and rejects discovery. Ordinary failed-discovery resume tries late-artifact adoption before launching, which fails when the old session vanished without producing the vision. Existing provider launch/resume and synthesis recovery already provide structured CAO session evidence and exact terminal identity.

## Goals / Non-Goals

**Goals:**

- Add one guarded discovery replacement path without changing synthesis recovery.
- Reconcile only a failed or uncertain discovery with a recorded absent session and no vision artifact.
- Launch one new provider turn with a unique persisted session and no late adoption from the vanished session.
- Keep the change deterministic and testable without a live provider in unit tests.

**Non-Goals:**

- No architecture/reviewer-stage replacement redesign, generic recovery framework, or provider auto-approval change.
- No deletion of the bootstrap worktree, prior run records, or existing artifacts.
- No automatic reconciliation without the operator's explicit action.

## Decisions

### Add a narrow discovery branch to the existing reconciliation flow

Validate discovery status, recorded session, and absent vision before normal resume. Use the structured active-session list and require both old and newly generated session names to be absent. Persist the replacement session and an explicit replacement-pending marker before launch so failed or uncertain replacement work can resume its exact session without enabling that path for an original failed run. Clear the marker only after exact artifact acceptance.

The existing synthesis branch returns through `complete_synthesis` unchanged. Other stages retain their refusal.

### Force a fresh provider launch without changing ordinary resume

Add a `force_new` option to the existing artifact-generation boundary. It ignores the prior session for resume selection while preserving the replacement session in state and using the existing identity recorder. Discovery passes its replacement session through this option; other artifact stages keep current behavior.

Late-artifact adoption is disabled for this replacement because no old output is authoritative. The existing path remains available for ordinary failed/uncertain resume when no reconciliation was requested.

Alternative: clear the entire bootstrap state or create a new product bootstrap. Rejected because it discards exact evidence and can duplicate work. Alternative: reuse the old session name. Rejected because an active or recreated old session would make provider attribution ambiguous.

## Risks / Trade-offs

- A provider may have written a vision after the last state update → any existing or symlinked vision path refuses reconciliation instead of overwriting it.
- The active-session listing may be unavailable or ambiguous → fail before generating or launching a replacement.
- A replacement launch may be uncertain → persist the new session before launch and use ordinary resume with exact identity.
- The current state retains only the latest provider identity → existing run records remain the historical evidence; no new history store is introduced.

## Migration Plan

Land through a focused protected PR, update the existing Post-it Wall instance non-destructively, and use its failed discovery state for supervised validation. Roll back through the protected repository without deleting runtime state or provider work.
