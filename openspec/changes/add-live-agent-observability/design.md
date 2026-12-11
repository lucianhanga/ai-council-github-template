# Design

## Context

See proposal.md for motivation and the modified `project-inception` and `workflow-observability` specifications. The dashboard and CAO already run in separate services. CAO exposes current terminal identity, pane working directory, rolling output, and an append-only byte-range log. The failed Post-it run produced a valid vision after the controller's read, while its state contains no artifact hash.

## Goals / Non-Goals

**Goals:** exact no-redispatch artifact adoption; bounded lifecycle history; live incremental provider output; accessible operator-controlled following; honest identity, truncation, availability, and token-metric states.

**Non-Goals:** no new streaming server, transcript database, token-cost estimates, unrestricted file reads, automatic retries, provider/session deletion, or changes to human approval and protected-branch authority.

## Decisions

### Exact late-artifact adoption

Before a failed/uncertain artifact stage resets to running, retain its recovery eligibility. Persist the original provider, role/session, terminal ID, incarnation, and confined worktree as soon as CAO establishes the terminal, before polling. If the expected path exists without a recorded hash and a session was recorded, read the exact terminal through the existing session-list/current-terminal APIs and the pane working-directory route. Require completed/idle status and exact equality with the persisted identity; legacy states without it fail closed. Open the regular non-symlink artifact once with descriptor-relative no-follow traversal, enforce its size bound, hash bytes from that descriptor, and verify inode/size/timestamp stability before recording the digest atomically. Continue without redispatching that stage. Missing, mismatched, changed, or unreadable evidence fails closed. Existing hashes retain the current stale-content checks.

Alternatives rejected: adopt any file found after failure (unsafe), blindly resume the provider (duplicate work), or require manual hash editing (error-prone).

### Bounded lifecycle events

Extend the existing job schema with a bounded event array containing timestamp, status, stage, and optional public evidence reference. Creation, transitions, startup recovery, and exact recovery append events under the existing lock and atomic write. Normalize older records with one creation event without rewriting them during reads. Cap events per job and preserve the existing aggregate store/job limits.

Alternatives rejected: a separate event database (unnecessary consistency burden) or provider text in event diagnostics (would create a raw transcript channel).

### Incremental activity read path

Add an internal CAO `/terminals/<id>/output/range-bytes` route with the existing read scope, validated terminal ID, nonnegative offset, bounded length, and no-follow regular-file reads. It returns base64 bytes with exact `offset` and `bytesRead`. The existing fixed dashboard `/api/terminals/<id>/output/range` proxy maps to it with existing CAO authentication and service Host handling. Revalidate exact terminal/session/incarnation/provider/worktree after every asynchronous read and before accepting chunks. Track raw byte offsets per identity, use one identity-scoped streaming `TextDecoder`, cap browser retention, and handle out-of-order/stale responses with request generations.

Alternatives rejected: polling only `mode=last` (misses intermediate activity), treating rolling `full` output as complete (truncates), or adding SSE/WebSocket infrastructure before the existing read model supports it.

### Accessible activity presentation

Add an Activity view linked from current agents and lifecycle jobs. Native agent disclosures expose provider/session/status/worktree, lifecycle events, and a text-only live output pane. Poll only the expanded current terminal; pause stops reads without discarding cached chunks, and resume catches up from the saved byte offset. Follow-scroll changes only when the operator is already following; keyboard focus and drafts remain stable. Explicitly label output chunks as provider text, not token counts or a guaranteed complete transcript. Communication status distinguishes accepted, observed, uncertain, and refused without storing message bodies in lifecycle events.

## Risks / Trade-offs

- Polling adds read load → one-second polling only for expanded current terminals, bounded ranges, and document-visibility suspension.
- CAO log truncation/deletion or terminal replacement can lose history → preserve last verified chunks and show unavailable/replaced state; never claim completeness.
- Existing job stores lack event fields → normalize in memory and persist the normalized shape only on the next mutation.
- Late artifact may be valid but provider evidence unavailable → fail closed and preserve the artifact for inspection.

## Migration Plan

Add fields and routes additively; existing jobs, provider sessions, run records, and artifacts remain valid. Rollback removes the Activity view and range proxy while leaving job evidence and recovered artifacts intact. CLI recovery and existing terminal output remain available.
