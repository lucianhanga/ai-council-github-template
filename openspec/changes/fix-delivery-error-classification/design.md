# Design

## Context

See proposal.md. `execute_query` currently recognizes 429 and primary-quota 403 only. `GitHubReadError` already carries `retry_after`, and sync attempt metadata already persists it. `_serve_delivery` wraps configuration and runtime reads in one generic exception handler, hiding the configuration/runtime distinction established by `load_delivery_config`.

## Goals / Non-Goals

**Goals:** precise public classifications and retry-hint preservation with no new side effects.

**Non-Goals:** no automatic retry/backoff scheduler, changed HTTP status contract, detailed parser errors, new configuration schema, or UI redesign.

## Decisions

Extend the existing 403 rate-limit predicate with a present, nonempty `retry-after` header. Continue passing the same header value into `GitHubReadError`; existing sync serialization remains untouched. Case-insensitive header normalization already applies.

Split `_serve_delivery` configuration loading from snapshot/attempt reads. Configuration read/shape failures return the existing response envelope with `freshness: config-invalid`, `complete: false`, no iteration, and a fixed sanitized message. Runtime read/derivation failures retain the existing `error` response. Both remain bounded 200 read models and perform no network/write.

Add a 403/Retry-After collector case asserting code and retry hint while keeping existing cases. Add real dashboard cases for malformed JSON and non-object delivery, asserting config-invalid, bounded fixed diagnostics, no transport calls, and byte preservation. Add a malformed runtime case to prevent misclassification.

## Risks / Trade-offs

- **An unrelated 403 with a stale retry header could be classified as throttling** → this is the explicit GitHub contract requested; no heuristic body inspection is added.
- **Splitting handlers could hide runtime errors** → retain and test the existing generic runtime branch.
- **Detailed parser errors could leak local paths** → expose only a fixed sanitized configuration message.

## Migration Plan

1. Add and run focused failing collector/API regressions.
2. Apply the predicate and handler-boundary changes.
3. Verify focused/full tests, strict OpenSpec, and independent review.
4. Merge through PR, close #41/#42, sync, and archive.

## Open Questions

None.
