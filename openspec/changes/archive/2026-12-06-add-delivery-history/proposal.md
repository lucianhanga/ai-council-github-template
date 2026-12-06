# Proposal

## Why

CR1 shows only the latest complete delivery snapshot, so scope changes and progress over time are invisible. CR3 adds local, repository-scoped observations and an accessible History view without pretending that missing history or collection outages are zero activity.

## What Changes

- Add `tools/council_history.py` for explicit idempotent capture from complete snapshots, bounded versioned observations, 90-day retention metadata, and explicit purge.
- Capture count-based status/scope/estimate facts without retaining issue titles, prompts, output, or credentials.
- Add a confined `GET /api/history` model with iteration selection, complete cutoff/baseline coverage, burndown/burn-up, velocity, throughput, scope/reopen/estimate events, and bounded diagnostics.
- Record observations after successful host sync and expose the explicit capture command for existing snapshots.
- Add a native History view with SVG line charts, text summaries, accessible tables, responsive controls, and independent polling.
- Add deterministic model/route/browser/updater/restart/purge tests and live fixture evidence.
- Add no database, scheduler, frontend framework, GitHub write, or automatic history backfill.

## Capabilities

### New Capabilities

- `delivery-history`: bounded local delivery observations, truthful historical metrics, and accessible chart/table presentation.

### Modified Capabilities

None. Delivery snapshots remain the current-state input; history is observational and project-owned.

## Impact

- Uses existing Python/vanilla-JavaScript and runtime-file conventions.
- Advances issue #35 and enables later CR4 time-based agent/delivery statistics.
- Adds no credentials or external side effects to dashboard reads.
