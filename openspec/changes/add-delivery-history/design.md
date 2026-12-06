# Design

## Context

See the proposal and delivery-history delta. CR1 atomically writes complete host-collected snapshots. CR3 turns those into local, project-owned observations and derives historical metrics without a database or scheduler.

## Goals / Non-Goals

**Goals:** bounded privacy-preserving history, deterministic progress/correction metrics, explicit retention/purge, and accessible native chart/table views.

**Non-Goals:** no unattended sampling, backfill invention, GitHub writes, raw issue content, points without complete numeric coverage, or current-status authority.

## Decisions

### Observation and capture

Store `.ai/council/runtime/history/<observationId>.json`. A record contains schema, ID, repository, project ID, observedAt, content hash, overall status counts, iteration metadata, and items containing only `itemId`, `status`, `iterationId`, and numeric/nullable `estimate`. No title, URL, description, or provider text is retained.

The ID is SHA-256 of repository, project, observedAt, and canonical delivery facts. Capture validates `complete: true` and exact fields, then uses a shared lock and atomic 0600 write in a 0700 directory. Identical capture is a byte-stable no-op. At 500 observations, capture refuses and requests explicit purge rather than deleting automatically.

`council_github.sync` captures only after replacing a complete snapshot. A history failure produces explicit `history-error` attempt metadata rather than claiming complete history. `python3 tools/council_history.py capture` captures an existing snapshot. `purge --before <UTC timestamp>` deletes only validated expired regular non-symlink records. Records older than 90 days are identified as expired; age alone never deletes them.

### Historical derivation

`GET /api/history` accepts no query or exactly one `iteration=<id>`, including `all` and `unscheduled`. Per-file, count, aggregate, response, and diagnostic bounds apply. Valid records survive unrelated malformed files.

For each selected observation, derive total, done, and remaining item counts. Emit burndown/burn-up series and additions, removals, completions, reopenings, iteration changes, and estimate changes. Throughput counts unique items with observed done transitions, preventing a reopened item's earlier completion from being counted twice. Velocity uses the frozen last-history cutoff, unique completions, and an explicit elapsed-day denominator; it is null when baseline/denominator is unavailable and marked provisional otherwise.

Iteration baselines use the latest observation at or before the configured start where available, while completions count only at or after the effective iteration start. Missing start coverage is explicit. Observations are partitioned by exact configured repository/project identity, with ambiguity diagnosed rather than mixed. Truncated or malformed reads suppress velocity/throughput and mark coverage incomplete. Purge uses a separate fully validated, locked per-file scan rather than the API aggregate budget. Time gaps over 24 hours are shown as coverage gaps, not zero-activity proof. All calculations stop at the last complete observation, never the current mutable snapshot.

Points require an explicitly configured estimate field and numeric non-null estimates for every included item. Otherwise all point values are null with a coverage reason.

### Native History view

Add **History** after Progress, preserving Workflow default and Review after Agents. Provide iteration and chart-mode selectors, coverage/approval-free status text, a titled/described SVG line chart, and an equivalent table. Users can switch burndown and burn-up; events and point availability remain textual. Polling is independent and preserves selected controls/focus. All values render as text; no issue links are created from stored history.

### Ownership and verification

Manage the history utility, browser module, and focused tests. Never manage runtime observations. Test capture identity/privacy/modes, cutoff/baseline/gaps, corrections/reopens, estimate coverage, purge, API isolation, real-Chrome chart/table behavior, restart persistence, and updater safety.

## Risks / Trade-offs

- **History begins only when captured** → expose missing baselines and provide the explicit capture command; do not backfill invented values.
- **Manual capture leaves gaps** → show gaps rather than claiming continuous activity.
- **Repeated reopen/recomplete semantics can vary** → CR3 counts unique observed completions and exposes the reopen events for interpretation.
- **Runtime history is agent-editable** → strict validation and confinement protect reads but do not make history authoritative.

## Migration Plan

1. Add capture/model/routes/UI additively.
2. Capture after successful host sync; retain all existing runtime data.
3. Run fixture/live capture, restart/purge, browser, full gate, strict OpenSpec, and independent review.
4. Roll back additive code without deleting observations.

## Open Questions

None. Unattended capture and longer retention require a separate human-approved change.
