# Delivery Control Room CR1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a host-synchronized, read-only GitHub Projects v2 mirror with Progress and Backlog views, explicit repository scope, and trustworthy freshness/errors.

**Tracking:** Epic #32; CR1 issue #33, blocked by M1 issue #15. Companion architecture reviewed by Claude against installed CAO 2.5.5 and a separate builder check.

**Architecture:** A fixed-query standard-library collector writes one complete local snapshot. Pure delivery functions derive the current read model from snapshot plus project-owned configuration. The dashboard only reads that snapshot; GET requests never trigger network activity and no GitHub mutation route exists.

**Tech Stack:** Python 3 standard library (`urllib`, `json`, `pathlib`, `zoneinfo`), vanilla HTML/CSS/JavaScript, unittest, JSON fixtures, Chrome manual acceptance checks.

**Spec:** `docs/superpowers/specs/2026-12-04-delivery-control-room-design.md`

**Visual reference:** `docs/images/ai-council-ui-theme.svg` — user-approved dark navy/mint/amber developer-tool look and feel.

## Global Constraints

- Start implementation only after M1 is integrated and `add-delivery-backlog-mirror` is strictly validated and approved.
- GitHub, OpenSpec, CAO, Git, and tests remain authoritative; runtime snapshots are observational only.
- Host-run synchronization is the default. Never reuse `gh` credentials implicitly or place a token in tracked config, browser output, exceptions, or logs.
- No GitHub mutations, generic proxy, new agent channel, persistent daemon, frontend framework, database service, points sums, charts, PR/OpenSpec correlation, or cross-repository scope by default.
- Preserve the Workflow view as default. Add only Progress and Backlog in CR1.
- Apply `docs/images/ai-council-ui-theme.svg`: navy surfaces, mint primary accents, amber attention, compact cards/chips, monospace metadata, semantic navigation, text-plus-color status, and responsive readable density.
- Every dashboard GET is side-effect-free. Preserve Host/Origin/bearer/action-token/CSP controls and all dirty worktrees.
- Limits: 100 items per GraphQL page, 25 pages maximum, 2,000 normalized items maximum, 15-second request timeout, 1 MiB per response/snapshot, eight sanitized errors at 200 characters each.
- Runtime directory mode 0700 and files 0600; refuse symlinks and use atomic writes. `.ai/council/runtime/.gitignore` ignores itself and all contents.
- Use exact option IDs for status mappings. Native blocked-by dependencies and mapped Blocked status remain separate. No data means no numeric zero claims.

## Review Focus

- Cursor loops, duplicate item IDs, and page caps: bounded failure without replacing good data; Task 2 tests this.
- Mixed repositories, redacted/draft/PR/archived/parent items: exclude and report coverage rather than leak or double-count; Tasks 1–2 test this.
- Partial responses, expired tokens, rate limits, and oversized payloads: preserve last complete data with stale/error state; Tasks 2–3 test this.
- Missing/renamed fields and no iteration: explicit config-invalid or Unscheduled, never healthy empty; Tasks 1 and 4 test this.
- Malicious titles/URLs and cross-domain outages: text-only output, GitHub-only links, and independent Workflow/CAO/delivery rendering; Task 4 tests this.

---

### Task 0: Focused OpenSpec preflight

**Files:**
- Create: `openspec/changes/add-delivery-backlog-mirror/proposal.md`
- Create: `openspec/changes/add-delivery-backlog-mirror/design.md`
- Create: `openspec/changes/add-delivery-backlog-mirror/tasks.md`
- Create: `openspec/changes/add-delivery-backlog-mirror/specs/delivery-visibility/spec.md`

**Interfaces:**
- Consumes: the approved companion design and this CR1 plan.
- Produces: the new `delivery-visibility` capability with ADDED requirements only until M1 is archived.

- [ ] **Step 1: Write the focused change**

Map FR-P01/P02/P04 and FR-B01–B04 to CR1 requirements. Record host credential placement, no-GET-side-effects, snapshot completeness, field mappings, native dependencies, exclusions, freshness, and all deferred/rejected behavior.

- [ ] **Step 2: Validate and obtain approval**

Run: `openspec validate add-delivery-backlog-mirror --strict`
Expected: PASS. Commit the planning change, then stop until the human approves it and M1 is integrated.

### Task 1: Configuration, normalization, and pure delivery projection

**Files:**
- Create: `tools/council_delivery.py`
- Create: `tests/test_delivery.py`
- Create: `tests/fixtures/github/valid.json`
- Create: `tests/fixtures/github/no-iteration.json`
- Create: `tests/fixtures/github/mixed-repository.json`
- Create: `tests/fixtures/github/ineligible-items.json`

**Interfaces:**
- Produces: `load_delivery_config(root: pathlib.Path) -> dict | None`.
- Produces: `validate_delivery_config(config: dict, live_schema: dict | None = None) -> list[str]`.
- Produces: `normalize_project(payload: dict, config: dict, observed_at: str) -> dict`.
- Produces: `derive_delivery(snapshot: dict | None, attempt: dict | None, config: dict | None, now: datetime) -> dict`.

Normalized snapshot keys are `schema`, `project`, `repository`, `observedAt`, `complete`, `items`, `coverage`, and `errors`. Normalized items contain `itemId`, `number`, `title`, `url`, `repository`, `status`, `statusId`, `iterationId`, `priority`, `estimate`, `parentUrl`, `blockedBy`, `hasSubIssues`, and exclusion metadata. Unknown nullable values are `null`.

The derived model adds `source`, `freshness`, `iteration`, `counts`, and bounded errors. Counts are exactly `{total, todo, inProgress, review, blocked, done, unmapped}` and are omitted when no complete snapshot exists.

- [ ] **Step 1: Write failing configuration and projection tests**

Use this exact configuration shape:

```json
{
  "version": 1,
  "repository": "owner/name",
  "project": {"ownerType": "user", "owner": "login", "number": 21, "id": "PVT_test"},
  "fields": {
    "status": {"id": "PVTSSF_test", "categories": {"todo": ["opt-t"], "inProgress": ["opt-i"], "review": [], "blocked": [], "done": ["opt-d"]}},
    "iteration": null,
    "priority": null,
    "estimate": null
  },
  "selectedIterationId": null,
  "eligibility": {"includePullRequests": false, "includeDrafts": false, "excludeParents": true, "excludeLabels": []},
  "calendar": {"timezone": "UTC", "workdays": [1, 2, 3, 4, 5], "holidays": []},
  "refresh": {"staleAfterSeconds": 900, "maxItems": 2000}
}
```

Test absent optional config, invalid owner/project/repository, nonexistent configured option IDs versus new unmapped upstream options, null optional fields, invalid URLs, mixed repositories, and all exclusion classes. Assert no-iteration items are Unscheduled, native `blockedBy` is preserved separately from Blocked status, and no complete snapshot produces no counts.

- [ ] **Step 2: Run tests to verify RED**

Run: `python3 -m unittest tests.test_delivery -v`
Expected: FAIL because the delivery module/functions do not exist.

- [ ] **Step 3: Implement pure validation and projection**

Validate structural config and optionally live field/option IDs. Normalize and deduplicate by stable item ID, enforce repository scope, exclude PRs/drafts/archived/redacted/parents, and report coverage. Use `zoneinfo`; derive exclusive iteration end as start date plus duration. Explicit `selectedIterationId` wins; otherwise select a unique current-by-date iteration or Unscheduled.

- [ ] **Step 4: Run tests to verify GREEN**

Run: `python3 -m unittest tests.test_delivery -v`
Expected: PASS for all fixtures and calendar boundaries.

- [ ] **Step 5: Commit**

```bash
git add tools/council_delivery.py tests/test_delivery.py tests/fixtures/github/
git commit -m "feat: derive read-only delivery projections"
```

### Task 2: Fixed-query GitHub collector

**Files:**
- Create: `tools/council_github.py`
- Create: `tests/test_github.py`
- Create: `tests/fixtures/github/page-1.json`
- Create: `tests/fixtures/github/page-2.json`
- Create: `tests/fixtures/github/partial-error.json`
- Modify: `tools/council_delivery.py`

**Interfaces:**
- Consumes: `normalize_project(payload, config, observed_at)` and the configured repository/project identity.
- Produces: `TransportResult(status: int, headers: Mapping[str, str], body: bytes)`.
- Produces: `class GitHubReadError(ValueError)` with sanitized bounded messages.
- Produces: `discover(config: dict, transport) -> dict`, `check(config: dict, transport) -> list[str]`, and `collect(config: dict, transport) -> dict`.
- Transport accepts `urllib.request.Request`, `timeout: float`, and `max_bytes: int`, returning `TransportResult`; the production implementation uses bounded `http.client`/`urllib` reads, not unbounded response reads.

- [ ] **Step 1: Write failing transport and collector tests**

Use a fake transport to verify HTTPS only to `api.github.com/graphql`, fixed query documents, explicit variables, cursor pagination, and `X-OAuth-Scopes` validation. Cover two pages, duplicate IDs, repeated cursors, 25-page cap, 2,000-item cap, oversized body, timeout, malformed JSON, partial GraphQL errors, 401, 403/429 rate-limit metadata, and 5xx. Assert a mutation document is refused before transport and tokens/authorization headers never appear in results or exceptions.

- [ ] **Step 2: Run tests to verify RED**

Run: `python3 -m unittest tests.test_github -v`
Expected: FAIL because the collector is absent.

- [ ] **Step 3: Implement token validation and fixed read queries**

Read the token only from `AI_COUNCIL_GITHUB_TOKEN_FILE` or the host default `$HOME/.config/ai-council/github-read-token`; require current-UID ownership and mode 0600. Require `read:project` and refuse broader project-write scope by default. Never invoke `gh` or read its config. Discover user/organization project, fields/options, then paginate items with `first:100`, field values `first:50`, native blocked-by references, parent/sub-issue indicators, and repository identity. Only a fully paginated, error-free, identity-matched result is complete.

- [ ] **Step 4: Run collector and delivery tests**

Run: `python3 -m unittest tests.test_github tests.test_delivery -v`
Expected: PASS without resource warnings.

- [ ] **Step 5: Commit**

```bash
git add tools/council_github.py tools/council_delivery.py tests/test_github.py tests/fixtures/github/
git commit -m "feat: collect bounded read-only GitHub snapshots"
```

### Task 3: Atomic runtime snapshots and side-effect-free endpoint

**Files:**
- Modify: `tools/council_github.py`
- Modify: `tools/council_delivery.py`
- Modify: `tools/council_dashboard.py`
- Modify: `tests/test_github.py`
- Modify: `tests/test_delivery.py`
- Modify: `tests/test_dashboard.py`

**Interfaces:**
- Produces: `sync(root: pathlib.Path, transport) -> dict`, writing `.ai/council/runtime/github/snapshot.json` only for complete collections and `last-attempt.json` for bounded attempt metadata.
- Produces: `GET /api/delivery`, which reads runtime files plus config, calls `derive_delivery`, and returns at most 1 MiB. It never calls `collect` or `sync`.

- [ ] **Step 1: Write failing runtime and endpoint tests**

Cover initial no-data, complete sync, failed/partial later sync preserving the last complete snapshot, stale age, auth error, config identity mismatch, mapping-only changes, restart persistence, atomic replacement, file modes, symlink refusal, and updater-safe ignore rules. Endpoint tests use temporary runtime files and a collector double that must never be called by GET. Verify Host checks, bounded responses, sanitized errors, and no POST/PUT/PATCH/DELETE or generic GitHub proxy route.

- [ ] **Step 2: Run tests to verify RED**

Run: `python3 -m unittest tests.test_github tests.test_delivery tests.test_dashboard -v`
Expected: FAIL on missing sync/runtime behavior and `/api/delivery` 404.

- [ ] **Step 3: Implement atomic storage and the read route**

Create the self-ignoring runtime directory with mode 0700 and files 0600. Refuse existing symlink components. Write same-directory temporary files, flush/fsync, and atomically replace. Preserve only the last complete snapshot and bounded last-attempt metadata. Add the exact GET route using existing `safe_path` and `_send_json`; no upstream call or mutation route.

- [ ] **Step 4: Run tests to verify GREEN**

Run: `python3 -m unittest tests.test_github tests.test_delivery tests.test_dashboard -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/council_github.py tools/council_delivery.py tools/council_dashboard.py tests/test_github.py tests/test_delivery.py tests/test_dashboard.py
git commit -m "feat: serve confined delivery snapshots"
```

### Task 4: Accessible Workflow, Progress, and Backlog navigation

**Files:**
- Create: `tools/dashboard/delivery.js`
- Modify: `tools/dashboard/app.js`
- Modify: `tools/dashboard/index.html`
- Modify: `tools/dashboard/style.css`
- Modify: `tools/council_dashboard.py` to allow the exact `/delivery.js` static path
- Modify: `tests/test_dashboard.py`

**Interfaces:**
- Produces: `renderDelivery(model: dict, elements: dict) -> void` and `setDashboardView(view: 'workflow' | 'progress' | 'backlog') -> void`.
- Consumes: `GET /api/delivery` and existing independent Workflow/CAO state. Delivery polling uses its own timer/request state and reads only the local endpoint.

- [ ] **Step 1: Add failing browser checks**

Serve fixture-backed runtime files through the test dashboard. Before implementation, verify the new navigation/view containers are absent. Cover valid, Unscheduled, zero-eligible, unmapped, stale, partial, rate-limited, auth-error, config-invalid, unconfigured, and malicious title/URL examples.

- [ ] **Step 2: Implement native navigation and text-only views**

Keep Workflow default and unchanged. Add Progress/Backlog sections, current counts, iteration context, compact issue/dependency rows, canonical links, freshness/coverage/errors, and URL-hash iteration/status/priority filters. Apply the approved navy/mint/amber card-and-chip visual language, with semantic `nav` links, `aria-current`, visible focus, and status text rather than color alone. Add no Agents/Statistics tabs, charts, edit controls, or GitHub refresh POST. Use `textContent`/DOM text nodes and accept only `https://github.com/` URLs.

- [ ] **Step 3: Verify syntax and focused tests**

Run: `node --check tools/dashboard/app.js && node --check tools/dashboard/delivery.js`
Run: `python3 -m unittest tests.test_dashboard -v`
Expected: PASS.

- [ ] **Step 4: Record manual Chrome acceptance**

Exercise desktop/mobile layouts down to 320 CSS pixels, keyboard navigation, visible focus, URL-hash filters, expanded nodes, unsent agent drafts, and independent Workflow/CAO/delivery failures. Verify 24×24 minimum targets, 44×44 coarse-pointer targets, responsive component containers, readable contrast, and text-plus-color states. Assert malicious titles create no script elements and invalid links are not clickable. Record commands, screenshots, and observed results in the PR; these are manual checks unless a browser harness is separately introduced.

- [ ] **Step 5: Commit**

```bash
git add tools/dashboard/ tools/council_dashboard.py tests/test_dashboard.py
git commit -m "feat: add accessible delivery progress and backlog"
```

### Task 5: Propagation, documentation, and authorized smoke

**Files:**
- Modify: `tools/adopt.py`
- Modify: `tests/test_adopt.py`
- Modify: `README.md`
- Modify: `docs/BOOTSTRAP.md`
- Modify: `docs/images/ai-council-architecture.svg`
- Modify: `openspec/changes/add-delivery-backlog-mirror/`
- Modify after implementation only: `docs/CURRENT_IMPLEMENTATION.md`

**Interfaces:**
- Consumes: all CR1 modules and configuration/runtime contracts.
- Produces: template-managed propagation of `council_github.py`, `council_delivery.py`, and dashboard files while project config, workflow state, runtime snapshots/history, and run records remain project-owned.

- [ ] **Step 1: Add failing adoption tests and update guidance**

Prove fresh adoption includes the new modules/UI and customized `delivery` config, runtime files, product/architecture documents, and workflow state survive updates. Document host sync, token-file permissions, classic `read:project` plus minimum repository-read requirements, no-iteration/count-mode behavior, and limitations. Do not instruct agents to print or reuse token contents.

- [ ] **Step 2: Run focused tests and inspect the diagram**

Run: `python3 -m unittest tests.test_adopt tests.test_dashboard -v`
Expected: PASS. Render and inspect the SVG; distinguish host GitHub synchronization, runtime observations, CAO, and Workflow state.

- [ ] **Step 3: Run the disposable live smoke**

With explicit human authorization, use a disposable public repository/project with Status, Iteration, Priority, and Estimate fixtures including an epic, blocked dependency, PR, draft, archived item, other-repository item, and unmapped status. The human provisions the separate read-only credential. Verify discover/check/sync, manual counts, exclusions, scope refusal, query-only traffic, stale data after revocation, restart/update preservation, and browser acceptance. A read-only run against project 21 is optional and separately authorized.

- [ ] **Step 4: Run the complete final gate**

Run: `bash .ai/scripts/quality-gate.sh`
Run: `openspec validate --all --strict`
Run: `docker compose --project-name <disposable-project> --file infra/ai-council/compose.yaml config --quiet`
Run: `npm ci --ignore-scripts --dry-run --no-audit --no-fund` in `infra/ai-council/cli-packages`
Expected: all pass; no runtime artifacts or credentials are staged.

- [ ] **Step 5: Request independent review and open a PR**

Address credible findings with RED→GREEN regressions, rerun the complete checks, and open a human-reviewed PR. Do not merge automatically.

```bash
git add tools/adopt.py tests/test_adopt.py README.md docs/BOOTSTRAP.md docs/CURRENT_IMPLEMENTATION.md docs/images/ai-council-architecture.svg openspec/changes/add-delivery-backlog-mirror/
git commit -m "docs: complete delivery mirror CR1 evidence"
```

## CR1 handoff

After integration, CR2 requires TD-1 through TD-3 and defines the run-record contract consumed by M5. CR3 requires only CR1 and should begin soon enough to collect real history. CR4 requires CR2 and CR3. The final E2E acceptance follows M1–M5 and CR1–CR4.
