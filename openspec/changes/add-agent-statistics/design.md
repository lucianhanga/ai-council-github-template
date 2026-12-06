# Design

## Context

See the proposal and agent-statistics delta. CR2 stores exact run identities; CAO owns current state; CR3 owns frozen delivery history. CR4 derives summaries from those sources and adds explicit run samples without creating an agent-reporting channel or scheduler.

## Goals / Non-Goals

**Goals:** exact current/past counts, separated health, honest duration censoring, observed time-weighted parallelism, and accessible compact presentation.

**Non-Goals:** no role inference, agent ranking, token/cost/quota estimate, unattended sampling, GitHub writes, or inferred PR/CI outcome.

## Decisions

### Current run derivation

`load_statistics(root, terminals, now)` validates CR2 records and matches each to a current terminal only when ID, session, incarnation, and repository match. Provider and explicit role are grouped independently with Unknown fallback. Current health distinguishes processing, waiting_user_answer, idle, completed, error, unknown, and unavailable. CAO failure supplies no current identities; current/health values are null and past/unavailable records remain countable.

Duration observations use firstSeenAt/lastSeenAt. Current runs are right-censored at the exact `now` cutoff. The model reports average observed duration, completed-only average when available, covered/censored counts, and cutoff. Missing/invalid time coverage is null, never zero.

### Explicit run observations

`capture_observation(root, host, port, token, now)` reads CAO sessions/terminals over loopback, matches exact CR2 identities, and stores only run ID, normalized health status, repository, and observedAt in `.ai/council/runtime/run-observations/<id>.json`. Failed reads produce no record.

Writes are confined, locked, idempotent, atomic, 0700/0600, and bounded. Records contain no issue title, prompt, output, provider secret, or free-form metadata.

### Parallelism and delivery

Consecutive samples use the earlier sample's processing count over the interval. Intervals over 300 seconds are named gaps and excluded from the covered denominator; they never count as zero. The model returns weighted average parallelism, covered seconds, gaps, cutoff, and sample series. No samples yields null metrics.

Delivery metrics reuse `load_history(root)` and inherit its coverage. PR/CI outcomes and provider usage are static structured `unavailable` results unless a future verified evidence contract is added.

### Routes and UI

`GET /api/statistics` reads bounded local records and calls only configured CAO loopback routes for current sessions/terminals. It never writes or contacts GitHub. Errors are bounded and unrelated valid history remains visible.

Add **Statistics** after Review, preserving Workflow default and Review after Agents. Native cards/tables show provider/role/health, duration coverage, and parallelism. A titled/described SVG and equivalent table share observed samples. Polling has independent request/timer state, and unknown values are never replaced with zero.

### Ownership and verification

Manage only the statistics utility, browser module, and tests. Preserve runs, observations, history, plans, journals, credentials, and worktrees. Use fake CAO transport and deterministic timestamps, real Chrome, fixture capture/restart, full gate, strict OpenSpec, and independent review.

## Risks / Trade-offs

- **Manual samples are sparse** → explicit coverage and 300-second gaps prevent continuous-activity claims.
- **Current CAO state is transient** → exact identity matching prevents terminal reuse from corrupting history.
- **Duration is not completed cycle time** → censoring and separate observed/completed averages prevent mislabeling.
- **Runtime observations are agent-editable** → validation and confinement provide integrity, not authority.

## Migration Plan

1. Add model, capture, route, and UI additively.
2. Preserve all runtime state through updates/restarts.
3. Run deterministic/live fixture, browser, full gate, strict OpenSpec, and independent review.
4. Roll back additive code without deleting run observations.

## Open Questions

None. Unattended sampling and verified PR/CI/provider-usage integrations require separate approved changes.
