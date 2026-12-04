# Design

## Context

The approved delivery-control-room design extends the existing Python-standard-library and vanilla-JavaScript dashboard. GitHub owns project data, OpenSpec owns requirements, CAO owns runtime execution, and local runtime files are observational only. The design and detailed TDD steps are in `docs/superpowers/specs/2026-12-04-delivery-control-room-design.md` and `docs/superpowers/plans/2026-12-04-delivery-control-room-cr1.md`.

## Goals / Non-Goals

**Goals:**

- Provide current Progress and Backlog views with explicit repository scope and field mappings.
- Support missing Iteration/Priority/Estimate fields using Unscheduled and issue-count behavior.
- Preserve last complete data across failed collections and dashboard restarts.
- Keep credentials outside the agent container and all dashboard GETs free of upstream side effects.
- Preserve the M1 Workflow view and existing security controls.

**Non-Goals:**

- No GitHub mutation, generic proxy, agent launch, chart/history, points aggregation, PR/OpenSpec link, dialogue, or statistics.
- No implicit reuse of `gh` credentials, in-container token by default, persistent daemon, or multi-project/repository aggregation.
- No inferred approval, issue completion, blocked status, or historical value.

## Decisions

### Fixed-query collector

`tools/council_github.py` provides `discover`, `check`, `collect`, and `sync`. It uses HTTPS only to `api.github.com/graphql`, fixed query documents, explicit variables, and bounded transport. Mutation documents are refused before transport.

The token is read only from `AI_COUNCIL_GITHUB_TOKEN_FILE` or the host default `$HOME/.config/ai-council/github-read-token`. The file must belong to the current UID and have mode 0600. `read:project` plus minimum required repository read access is verified through response scope headers; project-write scope is refused by default. Existing `gh` configuration is never read implicitly.

Pagination uses at most 100 items per page, 25 pages, and 2,000 normalized items. Request timeout is 15 seconds; response and snapshot limits are 1 MiB. Public errors contain at most eight sanitized 200-character messages without headers or credentials.

### Complete snapshot and pure derivation

A complete collection has every page, no GraphQL errors, valid schema, and unchanged project/repository identity. Only it atomically replaces `.ai/council/runtime/github/snapshot.json`. Every attempt may update bounded `last-attempt.json` metadata; partial/failed attempts never replace complete data.

`tools/council_delivery.py` owns structural/live-schema configuration validation, raw normalization, eligibility, status mappings, iteration calendar, coverage, counts, links, and freshness. It has no network or runtime-write side effects.

Runtime directories are 0700 and files 0600. Symlink components are refused. `.ai/council/runtime/.gitignore` ignores itself and all contents so existing adopted projects do not require root-ignore modification.

### Side-effect-free dashboard

`GET /api/delivery` reads only confined runtime/configuration files, derives the model at read time, and returns at most 1 MiB. It never invokes the collector. No POST/PUT/PATCH/DELETE GitHub route is added. Actual refresh is the explicit host command `python3 tools/council_github.py sync`.

The browser uses `tools/dashboard/delivery.js` and independent local-endpoint polling so Workflow, CAO, and delivery failures do not suppress one another. Workflow remains default. Progress and Backlog are the only new CR1 views.

### Mapping, hierarchy, and iteration semantics

Configured option IDs are authoritative. Configuration referencing nonexistent fields/options is invalid; newly encountered upstream options are unmapped coverage warnings. Native GitHub `blockedBy` dependencies remain separate from a mapped Blocked status.

PRs, drafts, archived items, redacted content, and configured parents/epics are excluded from delivery sums and reported in coverage. Parents are identified through sub-issue presence and optional explicit exclusion labels, not title guesses.

An explicit `selectedIterationId` wins. Otherwise a unique current-by-date iteration is selected. No match means Unscheduled. Iteration end is start date plus duration and is exclusive; no goal is displayed. Timezone defaults to UTC and workdays to Monday–Friday.

PR/OpenSpec links are omitted in CR1. Only validated `https://github.com/` project, issue, parent, and dependency links are rendered.

### Freshness and errors

The derived model exposes one explicit state: unconfigured, config-invalid, syncing, fresh, stale, partial, rate-limited, auth-error, or error. A stale response retains the last successful `observedAt` and current failure reason. Without a complete snapshot, counts are omitted and the UI shows No data rather than zeros.

Mapping-only changes apply to an existing snapshot at read time. Project or repository identity changes invalidate it. Zero eligible items out of a larger raw project is reported with coverage, not presented as an ordinary empty backlog.

## Risks / Trade-offs

- **Manual host refresh** → acceptable CR1 tradeoff for credential isolation; unattended sync needs later approval.
- **Paginated reads are not atomic** → deduplicate stable item IDs, bound pages, reject cursor cycles, and never mark partial pages complete.
- **Private titles in snapshots** → restrictive permissions, retention later in CR3, no history duplication, and no credential/log exposure.
- **Agent-editable runtime files** → snapshots are observational and never drive approval or routing authority.
- **Provider differences** → CR1 does not expand dialogue; TD-1–TD-3 block CR2.
- **Shared dashboard files with M2** → sequence implementation PRs after M1 integration.

## Migration Plan

1. Strictly validate and approve this focused change; wait for M1 integration.
2. Implement each TDD task in a separate branch/worktree with no protected-main edits.
3. Propagate only template-managed files through `tools/adopt.py`; preserve project config and runtime files.
4. Run fixture/browser checks and a separately authorized disposable live smoke.
5. Run strict OpenSpec, complete quality gate, independent review, and human PR integration.
6. Roll back by removing additive modules/routes/views; runtime data is preserved unless the operator explicitly purges it.

## Open Questions

- Which human-authorized disposable GitHub repository/project will be used for live smoke?
- Is an optional read-only run against private project 21 authorized?
- What exact project-specific field/option mappings will the human approve in `project.json`?

These do not affect the architecture. They remain execution gates for the live smoke, not reasons to invent defaults.
