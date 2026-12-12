# Design

## Context

See proposal.md for motivation and the modified specs for invocation-channel requirements. The normal dashboard and provider tooling run inside the repository container, while GitHub read/write credentials deliberately remain on the host. Long provider operations must not hold HTTP requests open, and existing CLI behavior remains supported.

## Goals / Non-Goals

**Goals:** durable one-active-job execution; exact human approvals; recoverable bootstrap, implementation, review, publication, and PR controls; no credential movement into container/browser; accessible native controls and honest status.

**Non-Goals:** no public dashboard, browser credential fields, arbitrary command runner, terminal/session deletion, automatic approval, protected-ruleset bypass, unrestricted provider flags, or synchronous hour-long HTTP calls.

## Decisions

### Bounded shared job model

Add `tools/council_jobs.py` with a versioned, locked, atomic runtime store containing only job UUID/type/status/stage/evidence IDs/timestamps, worker ownership/lease identity, and a bounded sanitized diagnostic. Permit one active job per repository. Use explicit accepted/running/waiting-approval/completed/failed/uncertain states, idempotency keys for UI submissions, and exact provider/session/run references. Only the caller that atomically creates or recovers a job receives a worker lease; idempotent replays never start another worker. Persist no prompts, raw transcripts, tokens, or token paths.

Container jobs call existing Python functions directly rather than recursive Docker execution. Dashboard-initiated provider work uses CAO's authenticated operator session API with bounded JSON initial messages and idempotency keys; the credential-free dashboard never invokes provider CLIs locally or mounts provider logins. Dashboard and host-broker startup recover only their own worker class and never invalidate another live worker. Recovery is bound to the original job ID, exact evidence, execution root, and idempotency identity; changed work is refused rather than executed under stale identity. Automation recovery additionally derives the original generated session from mutable result evidence and forces exact-session reconciliation without changing the immutable request. Singleton locks precede recovery, and PR recovery adopts exact already-created/already-merged remote success instead of repeating mutations. Operators explicitly resume or reconcile using the same session guards as CLI.

### Host-side remote-action broker

Add a small host-only worker started by the existing UI launcher. It accepts only fixed publication and PR operations over host loopback with an independently generated per-repository owner-only token. The dashboard proxies only those exact operations with the token kept server-side. Run the dashboard in a separate Compose service with its own home volume and no provider processes or provider login volume; CAO remains in the existing council service. Keep broker peer metadata outside provider-writable repository storage and inject the capability only into the dashboard service. The worker reads existing host credentials itself; no credential or token file is mounted into either container, returned to browser code, or recorded in jobs.

The worker performs publication through `council_publish` and PR operations through a bounded `gh` adapter. Every numbered PR read and merge uses the configured repository identity, an open PR, and exact branch/base/head evidence derived from lifecycle run records and configured defaults. Merge additionally requires the intended PR, current head, confirmed required checks green, and a separate explicit human confirmation. No admin bypass, direct push, auto-merge, or arbitrary repository/ref input is accepted.

### Fixed dashboard actions and accessible controls

Add fixed JSON routes for job submission/status and exact approvals. Every mutation requires the existing action token plus loopback Host/Origin checks, bounded fields, current evidence, and idempotency handling. Buttons expose only currently eligible actions, with disabled reasons for other states. Native forms preserve drafts and show accepted, running, waiting-approval, refused, failed, uncertain, and completed text states without auto-retry.

The existing Workflow card becomes the lifecycle entry point for bootstrap. Plan receives exact publication controls, and approved published items receive implementation/review actions. PR status/merge appears only after the exact PR and green CI are verified. Keyboard focus, mobile layout, and live-region announcements follow the existing review-inspection patterns.

### Validation and rollout

Implement in vertical slices: durable bootstrap jobs, implementation/review, then host publication/PR. Each slice adds deterministic model/route tests and real-Chrome behavior before the next. Final acceptance includes restart/no-duplicate recovery, fake provider/CI failures, exact unauthorized-input refusals, strict OpenSpec validation, independent architecture/adversarial review, and a disposable end-to-end UI-driven product flow.

## Risks / Trade-offs

- Shared container/host job state → locked atomic schema, one-active-job guard, bounded diagnostics, and uncertain startup states instead of duplicate execution.
- Host broker enlarges remote-action surface → independent token, loopback only, fixed allowlisted operations, exact evidence, and no credential mounts or browser exposure.
- UI lifecycle adds significant scope → vertical slices preserve working behavior and require tests/review at each boundary; no big-bang route rewrite.
- Provider/CI availability remains external → unavailable evidence disables actions and reports unknown rather than success.

## Migration Plan

Introduce the job store and UI launcher broker additively. Existing CLI commands, runtime artifacts, plans, review records, provider logins, and dirty worktrees remain valid and untouched. Rollback removes UI initiation while preserving completed evidence and allowing CLI recovery.

## Open Questions

None. Provider login, template update, session deletion, and repository destruction remain outside lifecycle UI scope; they are operator/security maintenance actions, not product execution stages.
