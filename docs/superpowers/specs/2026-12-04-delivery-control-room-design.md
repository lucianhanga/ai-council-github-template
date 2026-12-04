# Delivery Control Room — Integration Design

> Status: proposed for human review. Planning only; no implementation or GitHub mutation is authorized by this document alone. The companion PDF is an input, not an authority over repository policy or verified implementation behavior.

## Intent

Provide a lightweight, repository-scoped control room for a human product owner: understand progress, inspect the backlog, communicate with exact agent runs, and observe parallel work and delivery health. Preserve GitHub, OpenSpec, CAO, Git, and test evidence as their respective authorities.

## Goals

- Read-only GitHub Projects v2 progress and backlog views with explicit field mappings and repository scope.
- Exact-run agent workspaces with specialization separate from provider/model.
- Trustworthy freshness, coverage, errors, and historical gaps.
- Small usable increments, each with a focused OpenSpec change, tests, independent review, and human integration.
- Preserve the existing M1 Workflow view and all dashboard security controls.

## Approved UI visual language

The approved reference is `docs/images/ai-council-ui-theme.svg`, preserved from the user-supplied `ai-council-architecture.svg`. It is a visual reference, not a claim that the dashboard already implements every depicted element.

Apply this language consistently across Workflow, Progress, Backlog, and later views:

- Dark navy radial/gradient background (`#0b1420`, `#142131`) with readable light text (`#edf4f9`) and muted metadata (`#9aacbd`).
- Mint (`#8ee6c2`) for primary/healthy accents, cyan (`#71c9d4`) for secondary links/activity, and amber (`#f3c77b`) for attention. Status always includes visible text or an icon/label, never color alone.
- Rounded cards with thin borders, subtle top accents, compact chips, uppercase eyebrow labels, generous section spacing, and monospace technical identifiers/metadata.
- Dense but readable developer-tool presentation rather than marketing-page hero treatment. Keep workflow hierarchy, blockers, and human actions immediately visible.
- Native semantic navigation with `aria-current`, visible `:focus-visible` outlines, and a logical Tab order. Do not add menu roles or custom keyboard behavior to ordinary navigation links.
- Minimum 24×24 CSS-pixel targets and 44×44 on coarse pointers. Use container queries for component layout, stack content without clipping at 320 CSS pixels, and preserve focus/drafts/expansion across refreshes.
- Charts, when added later, require accessible table alternatives and text descriptions. Decorative SVGs are hidden from assistive technology; meaningful SVGs retain title/description metadata.

## Non-goals and anti-goals

- No second orchestrator, project-management authority, frontend framework, database service, or cross-repository fleet.
- No dashboard-driven GitHub writes, auto-approval, auto-push, auto-merge, planning edits, or drag/drop.
- No fabricated sprint/history, zero-valued outage, inferred approval, runtime-equals-issue completion, or role inference from provider.
- No automatic retry of uncertain sends, silent interruption, lost-session impersonation, heuristic question detection, or agent-executed dashboard instructions.
- No raw prompt/transcript retention by default and no estimated subscription cost, tokens, or quota without a verified API.

## Verified current baseline

- M1 uses stage IDs D0–D6 and gate IDs G1–G5. Companion increments therefore use **CR1–CR4**, not D1–D5. Requirement IDs always retain their `FR-` prefix.
- The M1 dashboard already contains Workflow stages, handoffs, gates, checks, and CAO terminals. This view remains the default and is never replaced by the companion's four proposed tabs.
- The live AI Council Development project is private and user-owned. It has Status (`Todo`, `In Progress`, `Done`), but no Iteration, Priority, or numeric Estimate fields. CR1 must support unscheduled issue-count work without requiring new fields.
- GitHub documents user/organization project lookup, field and option IDs, iteration configuration, cursor-paginated items, native issue dependencies, and redacted inaccessible content. Fine-grained PAT support for user-owned Projects is not assumed; CR1 uses a separately provisioned classic read-only credential or a verified equivalent.
- GitHub iterations expose title, ID, start date, and duration; no goal or explicit end date is assumed. End date is derived as start plus duration and displayed as exclusive.
- GitHub Insights offers current and historical charts, but no supported historical-values API is assumed. Custom history requires local observations.
- CAO 2.5.5 returns `{output, mode}` for the existing output route. `mode=last` is provider-specific last-response extraction with in-band `[PARTIAL RESPONSE]`/`[NO RESPONSE]` markers; `mode=full` is a bounded rolling buffer. It does not return the `stale` or `truncated` booleans used by the current M1 browser code.
- Claude and Codex have waiting-for-user detection; the installed Kimi provider does not. CR2 must show unsupported rather than zero waiting for Kimi.
- CAO terminal ID, session name, and `session_incarnation_id` provide the basis for exact run binding. CAO metadata is agent-writable and therefore cannot be authoritative.
- Existing follow-up safety, token scope, and logging defects are technical debt, not companion features. They are tracked separately before CR2.

## Approaches considered

### Fold the companion into M1–M5

Rejected. It delays M1, mixes read-only observability with publication/implementation security reviews, and obscures usable increments.

### One large delivery-observability change

Rejected. It violates focused-change review and combines unrelated storage, dialogue, metrics, and security risks.

### Parallel CR1–CR4 track

Recommended. CR1 supplies immediate read-only value after M1. CR2 defines explicit run records that M5 later automates. CR3 adds observations when history is needed. CR4 consumes those contracts. Hardening belongs to every increment; the former D5 becomes a final end-to-end acceptance item rather than a deferred hardening phase.

## Architecture

### Collector, complete snapshot, pure derivation

- `tools/council_github.py` is the only GitHub read client. Fixed GraphQL query documents, explicit pagination, bounds, rate-limit handling, and sanitized errors. It refuses mutation documents and never reuses an existing `gh` login implicitly.
- `tools/council_delivery.py` contains pure configuration validation, eligibility, status mapping, iteration calendar, coverage, counts, links, and freshness derivation.
- A complete, schema-valid, fully paginated collection replaces the last-complete snapshot atomically. Partial or failed collections update only bounded attempt metadata and never replace good data.
- The dashboard derives from snapshot plus current config. Mapping-only changes apply at read time; project/repository identity changes invalidate the snapshot.

### Host-run synchronization by default

The recommended CR1 deployment is a host-run `python3 tools/council_github.py sync` writing the repository's runtime snapshot. The classic read credential remains outside the agent container, where same-UID agents could otherwise read it. Manual host refresh is the accepted CR1 tradeoff.

An in-container collector remains a separately reviewed deployment option only after the user accepts classic-token breadth and shared-agent exposure. No unattended host loop or daemon is included.

### Side-effect-free dashboard reads

`GET /api/delivery` reads only confined runtime files and returns a bounded derived model. It never calls GitHub. CR1 has no GitHub mutation route, no generic proxy, and no browser refresh POST. The browser may poll the local snapshot or reload it manually; actual synchronization is the explicit host CLI command.

Runtime data lives under `.ai/council/runtime/`, whose own `.gitignore` ignores itself and all contents so adopted projects do not depend on updating an existing root ignore block. Directories are 0700, files 0600, paths refuse symlinks, and writes are atomic. Runtime data is observational, never authoritative.

## Logical contracts

### Project-owned `delivery` configuration

The optional `delivery` object in `.ai/council/project.json` contains:

- `version: 1` and `repository: "owner/name"`.
- `project`: `ownerType` (`user` or `organization`), `owner`, `number`, and explicit `id`.
- `fields.status`: field ID and category arrays for `todo`, `inProgress`, `review`, `blocked`, and `done` using option IDs.
- Nullable `fields.iteration`, `fields.priority`, and `fields.estimate` IDs.
- `eligibility`: `includePullRequests: false`, `includeDrafts: false`, `excludeParents: true`, and optional exclusion labels.
- `calendar`: timezone, Monday–Friday defaults, and optional holidays.
- `refresh`: `staleAfterSeconds` and `maxItems` bounds.

`selectedIterationId` may be null; otherwise it selects an explicit iteration. If null, a unique current-by-date iteration is shown. No matching iteration means Unscheduled. No goal is displayed.

Option IDs, not display names, are authoritative. Configuration referencing nonexistent fields/options is invalid. Newly encountered upstream options remain visible as unmapped coverage warnings. Changes to this policy-protected file require human approval.

### Complete snapshot

The versioned snapshot contains:

- `schema`, `project`, `repository`, `observedAt` in UTC, and `complete: true`.
- `items`: stable `itemId`, issue `number`, `title`, validated `url`, `repository`, nullable `status`/`statusId`, `iterationId`, `priority`, `estimate`, `parentUrl`, `blockedBy`, `hasSubIssues`, and exclusion metadata.
- `coverage`: raw item count, exclusions by reason, unmapped statuses, missing estimates, and inaccessible content.
- `errors`: bounded sanitized coverage diagnostics, never upstream headers or credentials.

PRs, drafts, archived items, redacted content, and configured parents/epics are excluded from delivery sums. Native GitHub `blockedBy` dependencies remain separate from a mapped Blocked status. OpenSpec and PR links are omitted in CR1 because no verified correlation contract exists.

### Derived delivery model

The dashboard adds `schema`, `source`, `observedAt`, `complete`, `freshness`, bounded `errors`, current `iteration`, and `counts: {total, todo, inProgress, review, blocked, done, unmapped}`. No complete snapshot means `No data`, never zeros. A stale response retains the original successful `observedAt` and the current bounded failure reason.

## Roadmap integration

| Increment | Usable result | Dependencies |
|---|---|---|
| **CR1 — Read-only mirror** | Progress basics, sprint/unscheduled context, compact backlog, native issue/parent/dependency links, freshness/errors | Hard: M1 integrated. Soft: M3 should reuse the read client and publish compatible fields/relationships. |
| **CR2 — Safe agent workspaces** | Explicit run records, past-work metadata, exact-run question/guidance/answer state, attention queue | Hard: M1, TD-1, TD-2, TD-3. Defines the manual run-record contract that M5 launch commands write. |
| **CR3 — Sprint history** | Bounded observations, count-mode burndown/burn-up, velocity, scope/reopen changes | Hard: CR1. Does not require M3 or M5. Start soon because history cannot be backfilled reliably. |
| **CR4 — Statistics** | Current role/provider counts, observed concurrency history, run health, supported delivery metrics | Hard: CR2 and CR3. Optional usage data requires verified APIs. |
| **E2E acceptance** | Cross-view recovery, security, accessibility, updater, and retention evidence | After M1–M5 and CR1–CR4; replaces a separate hardening increment. |

M2–M5 retain their order. CR1 and M2 may be planned together after M1 but their dashboard PRs should be sequenced. CR1's read client is reused by M3, whose write path and credential remain separate. M5 writes CR2 run records and may set CAO metadata/group/idempotency keys without treating agent-writable metadata as authoritative.

## CR1 user-visible scope

- Navigation: **Workflow (default, unchanged) | Progress | Backlog**. Agents and Statistics navigation arrive with their implemented increments, not as misleading empty tabs.
- Progress: project title/link, selected/current iteration or Unscheduled, start/exclusive end/days remaining when available, sync age, issue-count status totals, and explicit unknown/unmapped states.
- Backlog: selected iteration, future, unscheduled, and carry-over groups; mapped status groups; compact eligible issue rows; collapsed non-counted parents/epics; raw per-row estimate only if configured, with no sums.
- Attention: status-blocked versus dependency-blocked items, unmapped statuses, closed-but-not-Done mismatches, setup errors, and pending workflow gates from the existing read model.
- Filters: iteration, status, and priority in the URL hash; no editing. Links are restricted to valid `https://github.com/` project/issue/parent/dependency URLs.
- Freshness: current, stale, partial, rate-limited, auth-error, config-invalid, unconfigured, syncing, and error are explicit. Failed or missing data never becomes zero.

Deferred: charts/history/points, linked PR/OpenSpec changes, role/run filters, all dialogue features, statistics, GHES, multiple projects/repositories, webhooks, and Insights integration.

## CR1 file responsibilities

- `tools/council_github.py`: fixed read-only GraphQL queries, token-file validation, scope checks, HTTPS transport, pagination, bounded errors, CLI `discover`/`check`/`sync`, and atomic snapshot/attempt writes.
- `tools/council_delivery.py`: structural/live-schema config validation, pure normalization/filtering, iteration calendar, counts, coverage, and freshness.
- `tools/council_dashboard.py`: confined, side-effect-free `GET /api/delivery`; no new mutation route.
- `tools/dashboard/delivery.js`: navigation and DOM text rendering with validated links and independent local-snapshot polling.
- `tools/dashboard/app.js`: coordinate independent Workflow, CAO, and delivery polling without cross-domain abort/failure coupling.
- `tools/dashboard/index.html`, `style.css`: accessible navigation and responsive compact views.
- `tests/test_github.py`, `tests/test_delivery.py`, `tests/fixtures/github/`: transport, projection, calendar, and security fixtures.
- `tests/test_dashboard.py`, `tests/test_adopt.py`: route, no-side-effect, updater, and preservation coverage.
- `README.md`, `docs/BOOTSTRAP.md`: credential placement, host sync, configuration, and limitations. `docs/CURRENT_IMPLEMENTATION.md` changes only for implemented behavior or identified documentation corrections.

## CR1 acceptance evidence

- Fixture tests cover pagination, duplicate IDs/cursor cycles, mixed repositories, missing/renamed fields, unknown options, zero items, drafts/PRs/archived/redacted items, parents, partial responses, expired credentials, rate limits, oversized pages, mutation refusal, and credential non-disclosure.
- Calendar tests cover timezone boundaries, exclusive end dates, iteration breaks, carry-over, and no iteration field.
- Runtime tests cover file permissions, symlink refusal, atomic replacement, identity changes, failed/partial attempts, restart persistence, and updater preservation.
- Dashboard tests prove GET never invokes the collector, response/output bounds, Host controls, no new mutation/generic proxy routes, and coexistence with Workflow and CAO follow-up protections.
- Browser checks cover desktop/mobile, keyboard/focus, URL-hash filters, malicious titles/URLs, empty/unscheduled/stale/error states, and independent CAO/GitHub/workflow failures.
- A human-authorized disposable public repository/project smoke checks counts against a manual tally, exclusions, native dependencies, scope refusal, read-only traffic, restart/update preservation, and stale data after revocation. A read-only run against project 21 is optional and separately authorized.
- Strict OpenSpec, complete quality gate, independent review, and human PR integration are mandatory.

## Later requirements

- **CR2:** exact terminal/session/incarnation/repository binding, manual link utility, provider-specific send prechecks, draft/submitted/accepted/observed/uncertain states, no automatic retry, structured untrusted questions through existing metadata only, and no raw text history by default.
- **CR3:** versioned daily observations with locking/fsync, 90-day bounded retention, explicit purge, complete cutoff/baseline coverage, provisional velocity, scope/reopen/estimate changes, and points only with explicit numeric coverage.
- **CR4:** sampled processing counts, gaps during outages, time-weighted parallelism, explicit denominators/censored durations, verified PR/CI outcomes, and no agent rankings.
- **E2E:** recovery, updater, security, accessibility, retention, and documented limitations across all milestones.

## Rejected rather than deferred

- Dashboard-initiated provider-session continuation; CAO 2.5.5 continuation is provider-specific and belongs to M5 launch commands if approved.
- Subscription cost/quota estimation without verified provider data.
- Replacing the Workflow view.
- Any new agent-to-dashboard reporting channel.
- Heuristic question detection from output.
- Mirroring CAO session or quality status into GitHub Project fields.

## Human decisions before CR1 implementation

1. Approve the companion track and CR1 after M1 integration.
2. Approve host-run credential placement/sync, or explicitly accept the documented in-container risk instead.
3. Authorize disposable GitHub resources and optionally a read-only run against project 21.
4. Approve the `delivery` configuration and actual field/status mappings.
5. Decide whether Iteration, Priority, or Estimate fields should ever be added to project 21; they are not prerequisites.
6. Schedule TD-1 to TD-3 before CR2; TD-1 is recommended as the earliest safety fix.
7. Decide unattended sampling or longer retention later in CR3.

## References

- GitHub Projects API: https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects
- GitHub GraphQL Projects reference: https://docs.github.com/en/graphql/reference/projects
- GitHub Projects Insights: https://docs.github.com/en/issues/planning-and-tracking-with-projects/viewing-insights-from-your-project/about-insights-for-projects
- CAO 2.5.5 API reference for local verification: https://raw.githubusercontent.com/awslabs/cli-agent-orchestrator/v2.5.5/docs/api.md
- Current implementation: `docs/CURRENT_IMPLEMENTATION.md`
- Inception roadmap: `docs/superpowers/plans/2026-12-04-project-inception-roadmap.md`
