# Proposal

## Why

Agents and History expose useful raw state, but the operator lacks a trustworthy summary of who is working, run health, duration coverage, and observed parallelism. CR4 adds those statistics while preserving provider/role distinctions and explicitly marking unknown or incomplete evidence.

## What Changes

- Add `tools/council_statistics.py` for exact-run current/past identity, provider/role counts, separated health states, and duration coverage with censored current runs.
- Add explicit bounded run observations for time-weighted parallelism; outages and missing samples are gaps, never zero.
- Reuse CR3 frozen delivery throughput/velocity and mark PR/CI and provider usage unavailable without verified inputs.
- Add confined `GET /api/statistics` with CAO-only current-state reads and no GitHub or runtime writes.
- Add a native Statistics view with compact metric cards, role/provider/health tables, observed parallelism SVG/table, and independent failure handling.
- Add deterministic model/transport/capture/browser/updater/restart tests and honest fixture evidence.
- Add no scheduler, agent ranking, token/quota/cost estimate, or inferred role/completion.

## Capabilities

### New Capabilities

- `agent-statistics`: evidence-bounded agent health, duration, parallelism, and delivery statistics.

### Modified Capabilities

None. CR2 owns exact runs, CR3 owns delivery history, and CAO owns current terminal state.

## Impact

- Advances issue #36 using existing Python/vanilla-JavaScript and confined runtime conventions.
- Adds an explicit capture command but no background sampler or credential expansion.
- Enables final cross-view E2E acceptance after M4/M5 dependencies are later completed.
