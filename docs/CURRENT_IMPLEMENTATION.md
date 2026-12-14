# AI Council — Current Implementation Reference

> Status date: 2026-12-13
>
> Audience: AI coding agents and operators maintaining or using the AI Council template. This document describes implemented behavior, not aspirational architecture. Read `AGENTS.md` and `.ai/council/POLICY.md` before changing the system.

## 1. System purpose

AI Council is a reusable, public GitHub template for isolated, specification-driven development with multiple coding agents.

The current model is:

- **GitHub Issues and Projects** define and track work.
- **OpenSpec** stores proposals, requirements, design decisions, and implementation tasks.
- **AWS Labs CLI Agent Orchestrator (CAO)** executes agents in parallel tmux terminals and Git worktrees.
- **A thin custom dashboard** visualizes Workflow, CAO activity, architecture reviews, and read-only delivery snapshots, edits local dependency plans, and delivers follow-up questions.
- **Docker Compose** isolates each repository and persists its provider home volume.
- **GitHub Actions and human review** gate integration into `main`.

Cezar has been removed from the current image, launcher, dependency manifest, and template workflows. Legacy Cezar runtime data remains ignored and is not deleted automatically.

## 2. Public project resources

- Repository: https://github.com/lucianhanga/ai-council-github-template
- Repository is public and enabled as a GitHub template.
- Default branch: `main`.
- Development project: https://github.com/users/lucianhanga/projects/21
- Technical-debt epic: https://github.com/lucianhanga/ai-council-github-template/issues/5

`main` is protected by an active ruleset requiring:

- Pull requests.
- A green `quality-gate` check.
- Resolved review conversations.
- No force pushes.
- No branch deletion.

The ruleset currently requires zero approving reviews to support solo development. This does not remove the need for objective checks and human review.

### M1 host provisioning

`./ai-council provision` dispatches directly to `tools/council_provision.py` on the host. A complete bounded request previews locally by default; explicit `--apply` provisions a template-derived user-owned repository, exact protected-main ruleset, linked Projects v2 Status/Iteration/Priority/Estimate fields, canonical local clone, and generated setup PR. `--status` and `--reconcile` use fixed remote reads plus sanitized journal writes; only apply resumes remote/Git mutations. Merged setup status requires the exact PR and merge commit.

Deterministic request keys and nonce-derived markers, request/repository/path locks, bounded compacted 0600 journals, explicit accepted-identity schemas, and per-operation recovery prevent implicit duplicate creation. Real-Git/fake-transport tests cover lost repository, ruleset, Project, field, link, clone, push, and PR responses, concurrent requests, dirty or symlinked paths, and secret/permission refusal. The Git credential helper is command-scoped to `gh auth git-credential`, with prompting/tracing disabled and no persistent repository helper configuration. Delivery writes preserve project-owned fields and use no-follow atomic files.

M1 rejects organization owners. Private rulesets require a supported owner plan. Generated delivery configuration is `pending-app`, so ambient host publication/PR operations refuse until M2 activation or a distinct approved ongoing credential. M3 lifecycle automation and M4 delegated merge remain unimplemented.

Authorized public disposable-live acceptance created and recovered `lucianhanga/ai-council-live-20261213t104348z`, linked Project #23 with the approved Status/Iteration/Priority/Estimate mapping, protected `main` with ruleset #29418619, and opened setup PR #1 with green `quality-gate`. Repeat apply/reconcile reused exact identities; invalid-credential status failed closed without changing accepted resources. Project configuration, local Git config, and the locked journal passed credential-shaped-content checks, and no persistent credential helper was stored. The setup PR merged and provisioning status is `complete`. Real rate limiting was not deliberately induced; deterministic transport tests cover that classification. Organization support remains disabled and unverified, and no remote resource was deleted automatically.

### M2 host GitHub App credential broker

`./ai-council github-app` provides local-only preview plus explicit host-only registration, adoption, installation verification, doctor, activation, rotation, revocation, reinstall, and PAT fallback commands. The broker verifies exact App, owner, permission, installation, node-ID, and numeric repository-ID identities before issuing operation-scoped installation tokens. Keys use no-follow 0700/0600 host storage and bounded OpenSSL RS256 signing; installation tokens remain in memory. Journals are locked, atomic, bounded, and restricted to non-secret identities and sanitized error codes.

Delivery collection, approved publication, and host PR operations select fixed broker operations only for `app-ready` configurations. PAT behavior remains unchanged for existing repositories, M1 `pending-app` remains refused, and App-ready PR jobs use per-process credentials with prompting/tracing disabled and ruleset-aware required checks. Activation uses a confined one-commit migration branch and human-reviewed PR; status requires the exact merged PR and merge commit. PAT acceptance fails closed when complete fine-grained scope/expiry evidence cannot be verified. Deterministic fake-transport and real-Git tests cover these paths; no live App, key, token, installation, or activation success is claimed without separate operator confirmation and acceptance.

Authorized live acceptance adopted App `6207742` for only `lucianhanga/ai-council-live-20261213t104348z` and verified installation `192729436`, exact selected-repository identity, protected key custody, and sanitized journals. Repository-scoped PR reads/writes succeeded; draft PR #2 was read back and closed without merging. Cross-repository credential use was refused before transport. GitHub omitted `organization_projects` from this user installation and its tokens, so delivery/publication credential issuance failed closed and activation stopped before a remote branch, PR, or configuration mutation; remote `main` remains `pending-app`. This is verified evidence of the unsupported user-owned-Projects combination, not a successful App activation. Real rate limiting was not deliberately induced, and PAT acceptance remains unavailable without positive complete-scope evidence. Installation `192729436` was explicitly revoked, its remote absence was verified, and later credential issuance was refused. The same repository was reinstalled as `192784753`; reinstall reconciliation, distinct replacement-key verification, local rotation, doctor, and post-rotation PR-read issuance passed. Deleting the older UI-listed private key remains an explicit operator action because GitHub provides no supported old-key revocation API here.

### M3 lifecycle foundation

`tools/council_github_lifecycle.py` implements fixed lifecycle operation/scope validation, complete-publication handoff with bounded lock ordering, repository/item interprocess locks, ordered publication/review/lifecycle transitions, and bounded atomic 0600 journals with deterministic compaction and sanitized recovery. It does not create a second publication journal or expose merge authority. Subsequent issue close/reopen, comments, labels, and milestone changes use separate repository-only `issue-read`/`issue-write` broker operations, exact identity/content checks, and lost-response reconciliation without duplicate mutations. Project membership and fields use separately approved classic PATs with exactly `read:project`/`project` scope, distinct 0600 custody, exact OAuth-scope/Project verification, and operator-recorded 30/90-day expiry bounds; native dependencies retain repository App credentials. Exact implementer baselines, changed paths, commit/tree hashes, reviewer run provenance, required-check evidence, and deterministic PR reconciliation link publication to implementation evidence. Review fixes invalidate prior approval, and merge remains human-only. The authorized GitHub App user-token spike returned `FORBIDDEN`, so that interactive path is unsupported. Activation uses Project-PAT prechecks when available and preserves App PR checks and human merge. Project-only reads do not broaden to private-repository content.

## 3. Implemented component map

| Component | Current responsibility |
|---|---|
| GitHub Issues | Business intent, bugs, feature requests, and technical debt |
| GitHub Projects | Work visualization and tracking |
| GitHub PRs | Review, CI, and human merge decisions |
| OpenSpec | Durable requirements, design decisions, and tasks |
| CAO | Provider execution, tmux sessions, worktrees, live output, and input |
| Thin dashboard | Workflow/Progress/Backlog/Agents/Review visualization, authenticated follow-up messages, local planning, and guarded lifecycle controls |
| Docker | Repository isolation and persistent home state |
| Native AI CLIs | Model-specific reasoning, implementation, and review |

No component should assume another component's role. In particular:

- Cezar is not required.
- The dashboard is not a specification store.
- OpenSpec does not orchestrate processes.
- CAO does not own GitHub approval.
- Docker worktrees are not a complete credential boundary.

## 4. Pinned tool versions

Current dependency pins are:

| Tool | Version |
|---|---|
| Claude Code | `2.1.335` |
| Codex CLI | `0.173.0` |
| Kimi Code | `2.9.0` |
| OpenSpec | `@fission-ai/openspec` `2.3.0` |
| CAO | `cli-agent-orchestrator` `2.5.5` |
| uv | `0.13.12` |
| Node.js runtime | `22.23.5` observed in smoke |
| Python runtime | `3.11.2` observed in smoke |
| tmux | `3.3a` supplied by Debian |

The Python dependency graph is locked in `infra/ai-council/cao-requirements.txt`. The Node dependency graph is locked in `infra/ai-council/cli-packages/package-lock.json`.

The verified Kimi model identifier is:

```text
kimi-code/k3.1-pro
```

The provider-qualified form is required by the observed Kimi 2.9.0 installation. CAO accepts this value and forwards it to Kimi's `--model` option. A successful thinking-enabled response and a follow-up response were observed. Do not substitute the bare `k3.1-pro` without verifying the current provider configuration; the bare identifier was rejected by this installation.

## 5. Repository isolation and runtime state

Each checkout derives its Compose project name from a SHA-256 digest of its absolute path:

```text
aicouncil-<first-12-hex-digits>
```

Each checkout receives independent:

- Container.
- Network.
- Separate CAO and dashboard services, networks, and named `council_home`/`dashboard_home` volumes.
- Provider CLI login state only in `council_home`.
- CAO bearer token and independent dashboard action credential; host-broker capabilities only in the dashboard service.

Container mounts and paths:

| Path | Purpose |
|---|---|
| `/workspace` | Current repository bind mount |
| `/home/council` | Service-specific persistent home volume; provider logins exist only in the CAO service |
| `/home/council/.cao-token` | Owner-only generated local API token in the CAO service, copied to the dashboard only for CAO API calls |
| `/home/council/cao.log` | CAO server log in `council_home` |
| `/home/council/council-dashboard.log` | Dashboard log in `dashboard_home` |
| `~/.config/ai-council/broker-<repository>*` | Host-only per-repository broker token, discovery metadata, and log; never mounted into either container |
| `/workspace/.cao/worktrees/<terminal-id>` | CAO-created worktree |
| `/workspace/openspec/` | Project-owned OpenSpec artifacts |
| `/workspace/.ai/council/runtime/github/` | Project-owned delivery snapshot and last-attempt metadata; ignored, modes 0700/0600 |
| `/workspace/.ai/cezar/` | Legacy Cezar runtime data; ignored and preserved |

Security properties:

- Both services run as non-root UID 1000; the dashboard has no provider processes or provider login volume.
- Root filesystem is read-only.
- `/tmp` is a bounded 512 MiB tmpfs and is non-executable in the observed runtime.
- All Linux capabilities are dropped.
- `no-new-privileges` is enabled.
- Process and memory limits are 512 processes and 8 GiB.
- No host Docker socket, host home directory, or other repository is mounted.
- The three agents in one repository container share that repository's provider credentials. This is not per-provider credential isolation.

Do not put provider secrets into Git, prompts, issue text, workflow artifacts, or logs.

## 6. Launcher contract

The public launcher is `./ai-council`.

### Lifecycle

```bash
./ai-council up             # build and start/rebuild this repository's container
./ai-council shell          # open a shell in the running container
./ai-council login          # instructions plus a shell for provider authentication
./ai-council doctor         # validate Compose and show running services
./ai-council stop           # stop services, preserve home volume
./ai-council down           # stop/remove services and network, preserve home volume
./ai-council destroy        # confirmation-gated deletion of login/state volume
```

### Execution UI

```bash
./ai-council ui             # foreground CAO and dashboard
./ai-council ui-background  # detached CAO and dashboard
./ai-council url            # print the current random host-loopback URL
./ai-council logs           # show CAO and dashboard logs
```

The dashboard URL changes when Docker recreates the container. Always use `./ai-council url` instead of bookmarking a permanent port.

`tools/start_council.sh` starts only CAO in the `council` service: it sets `CAO_MEMORY_ENABLED=false` and umask `077`, secures token/log paths, creates `/home/council/.cao-token` if absent, and starts `tools.cao_private_server` on the service-only `0.0.0.0:9889` listener without publishing that port to the host. The launcher never forwards the host-broker capability to this service.

`tools/start_dashboard.sh` runs only in the separate `dashboard` service. It requires the CAO token, per-repository host-broker token, and broker port through its process environment, generates an independent 256-bit `COUNCIL_ACTION_TOKEN`, and starts the dashboard on `0.0.0.0:4322` with logs in `dashboard_home`. CAO API calls use the fixed internal `council:9889` destination while preserving the expected loopback Host header. Only the dashboard is published to the host, on a random `127.0.0.1` port. The real two-service smoke verified bootstrap/statistics APIs, empty CAO error state, credential-presence boundaries, and 403 refusal of an unauthenticated lifecycle mutation.

## 7. Template update propagation

The template includes a non-destructive overlay updater in `tools/adopt.py`.

### User-facing command

```bash
./ai-council update [TEMPLATE_PATH] [--apply]
```

Behavior:

- Without `--apply`, prints a preview and writes nothing.
- With `--apply`, updates managed files and writes the ignored manifest.
- The first applied update stores the absolute template source in the manifest.
- Later invocations can omit the template path.
- Unknown options, duplicate `--apply`, and multiple paths are rejected before the updater runs.
- The launcher uses `exec` so an applied update can safely replace the currently running launcher.
- Existing project-owned `.ai/council/project.json` is preserved.
- Customized files trigger `CONFLICT` and are not overwritten.
- Untouched managed files are updated using previous-manifest SHA-256 hashes.
- Obsolete files listed in `REMOVED_MANAGED` are removed only when their current hash matches the previous manifest. Customized obsolete files are preserved.
- Runtime data, credentials, and Cezar history are not deleted by the migration.

The manifest is `.ai/council/template-manifest.json` and contains:

```json
{
  "schema": 1,
  "source": "/absolute/template/path",
  "files": {
    "managed/path": "sha256"
  }
}
```

Projects created before the update command existed need a one-time bootstrap of the new `ai-council` and `tools/adopt.py`; an older launcher cannot execute a command it does not contain.

## 8. OpenSpec workflow

OpenSpec is initialized per project with:

```bash
./ai-council shell
cd /workspace
openspec init --tools kimi,codex,claude --scope project
openspec validate --all --strict
```

The explicit `--scope project` is required for project-owned generated files. Without it, the observed CLI initially wrote shared skills under the container home. Those accidental global files were removed from the smoke home after the project-scoped initialization succeeded.

Observed generated locations:

- `.agents/skills/openspec-*/`
- `.claude/skills/openspec-*/`

The default `core` profile is intentional. Expanded workflows are not required for the current pilot.

Typical change layout:

```text
openspec/
├── config.yaml
├── specs/
└── changes/
    └── <change-name>/
        ├── proposal.md
        ├── design.md
        ├── tasks.md
        └── specs/
```

Workflow contract:

```text
Issue → Proposal/specification/design/tasks → Human approval
      → Implementation → Tests and independent review
      → OpenSpec archive and human PR approval
```

Important distinctions:

- OpenSpec validation proves artifact structure, not application correctness.
- Application tests and code review must prove the implementation satisfies requirements.
- Significant decisions belong in `design.md`, not only in chat history.
- Keep one focused logical change per branch.
- Human approval is not inferred from artifact existence or a successful process exit.

## 9. CAO execution model

CAO 2.5.5 supplies:

- tmux-managed agent terminals.
- Independent Git worktrees on request.
- Provider-specific status detection.
- Terminal output APIs.
- Follow-up input APIs.
- Session and provider inspection.

Current provider discovery has observed Claude Code, Codex, and Kimi as installed. Other CAO provider drivers exist, but support is not claimed for every coding tool. Agent Plugins package skills and MCP servers; they are not provider-driver plugins. New providers require an upstream contribution or maintained fork.

CAO memory is disabled. Fleet management, learning, scheduled flows, and multi-project control are not used by this pilot.

### Worktree preservation invariant

Never delete a CAO terminal or session when doing so could discard uncommitted or untracked work. CAO worktree cleanup can discard dirty contents. Before deletion:

- Commit the work to a preserved branch, open a PR, or create a patch.
- Verify that the branch, PR, or patch exists.
- Inspect both tracked and untracked files.
- Only then perform explicit cleanup.

Launcher shutdown must never implicitly delete terminals or sessions.

## 10. Thin dashboard

The dashboard is implemented in:

- `tools/council_dashboard.py`
- `tools/dashboard/index.html`
- `tools/dashboard/style.css`
- `tools/dashboard/app.js`
- `tools/dashboard/delivery.js`
- `tools/dashboard/agents.js`
- `tools/dashboard/review.js`
- `tools/dashboard/planning.js`
- `tools/council_review.py`
- `tools/council_planning.py`
- `tools/council_github.py`
- `tools/council_runs.py`
- `tools/council_delivery.py`

It uses Python standard-library HTTP facilities and vanilla HTML/CSS/JavaScript. There is no frontend framework, npm build, database, or second orchestration engine.

### Workflow read model

M1 adds `.ai/council/workflow.json` and `.ai/council/workflow.schema.json`. The manifest is a versioned read model for stages, handoffs, exact-revision gate decisions, and quality-check evidence. `tools/council_workflow.py` initializes and validates it and records stage, gate, handoff, and check transitions using atomic writes and confined paths.

The manifest does not duplicate canonical OpenSpec, CAO, GitHub, or test content. The utility applies the JSON Schema 2020-12 contract before semantic validation, including nested types, unique IDs, bounded collections, and dependency cycles. Manifests and approved artifacts are each limited to 1 MiB; approved artifacts are hashed with bounded streaming reads.

Artifact edits invalidate stale approvals, and invalid transitions, self-links, cycles, missing references, and path escapes fail validation without writing. `init --change` binds the exact OpenSpec change to project metadata. Stage/check CLI options distinguish omission from deliberate empty values: owner, session, artifact list, check command, and evidence can be cleared explicitly without losing unrelated metadata. D1/D2 completion requires G1/G2 approval; D2 also requires the D1 → D2 handoff. Handoffs use the exact approved artifact content hash, not merely the current Git commit. Re-approving an edited artifact rebinds its existing handoffs to the renewed hash. `GET /api/workflow` validates and returns one bounded manifest snapshot; it does not serve arbitrary repository files.

### Current workflow nodes

- **Manifest stages:** every D0–D6 stage, owner, artifact, exact revision, dependency, and CAO session reference.
- **Handoffs:** source, destination, reason, artifact, and revision.
- **Decision gates:** G1–G5 status, artifact, revision, approver, decision, and timestamp.
- **Quality checks:** command, status, revision, and evidence.
- **OpenSpec:** informational; requirements and decisions remain in OpenSpec.
- **Human approval:** informational; approval remains external and human-owned.
- **Implementation:** real CAO terminal nodes with provider, model, status, session, worktree, output, and follow-up form.
- **Review:** informational; verification and PR approval remain external.

Each terminal node uses native `<details>` and `<summary>`. Agent output is rendered as text, never as executable HTML. The first useful storage example is expanded by default. Other examples remain collapsible.

The dashboard polls workflow state independently of CAO availability, using a dedicated non-overlapping request controller and polling schedule rather than sharing the sequential CAO chain. Each JSON request combines caller cancellation with a 10-second deadline. Visibility changes cancel obsolete requests and resume one schedule per view without duplication; the Activity view retains its separate idle wakeup but performs no hidden output reads. The Chrome fixtures synchronize on request counts and rendered state, restore mocked fetches in finally blocks, and diagnose only route names/counters without headers or response bodies. The dashboard refreshes terminal state and output and preserves expansion and keyboard focus across unchanged and keyed node-set updates. Direct script and `-m tools.council_dashboard` entry points share the established repository-root import guard and reach the same credential validation before any server starts. Removed manifest keys are pruned from the browser cache; a later re-added entry starts collapsed rather than restoring stale expansion, while surviving nodes retain identity/focus. Workflow errors expose bounded validation details and mark any prior nodes as `last valid`. Output is always rendered as text. CAO 2.5.5 returns `{output, mode}` without `stale`/`truncated` booleans. The browser labels `mode=last` as provider-specific response extraction, `mode=full` as a rolling buffer whose older output may be truncated, and explicit `[PARTIAL RESPONSE]`/`[NO RESPONSE]` markers as partial/no response. Unavailable reads retain the last successful text with an unavailable label. No mode is presented as a complete transcript. The dashboard does not infer approval or associate a CAO session with an OpenSpec change automatically.

### Agent workspace read model

CR2 adds `tools/council_runs.py` and project-owned exact-run records under `.ai/council/runtime/runs/`. `show` exposes only current terminal identity; `link` requires the current session incarnation and validates issue, OpenSpec change, explicit role, repository, and confined worktree before an atomic write. Terminal-ID reuse cannot overwrite a previous incarnation's record. Runtime directories use 0700, files 0600, and symlink/oversize/malformed inputs fail with bounded errors.

`GET /api/runs` reads only confined records and never writes, launches agents, calls GitHub, or serves artifact content. The accessible **Agents** view derives current versus past/unavailable state from exact terminal, session, and incarnation matches with current CAO state. It shows issue/change, role, provider/model, worktree, and last-seen metadata as text and includes the manual show/link commands. Run-record polling is independent of Workflow, CAO, and delivery failures. Records contain no raw prompts, output, follow-up text, credentials, or approval state. M5 may write this contract later; CR2 does not add launch authority.

### Architecture review read model

M2 adds `tools/council_review.py` and project-owned records under `.ai/council/runtime/reviews/`. Each record binds the canonical blueprint path, exact SHA-256 content hash, and one of at most two rounds to independent Claude Code/Codex exact-run links and separate worktrees. `start`, `assign`, `record`, `synthesize`, and `resolve` validate confined paths, schema fields, bounded structured input, provenance, and current content before atomic 0600 writes in 0700 directories. Per-review interprocess locks serialize complete transitions so concurrent findings are not lost. Terminal reviewer evidence and synthesis are immutable within a round; recording revalidates both runs, and only a current unresolved review can receive one human decision. Provider failures/unavailability produce incomplete synthesis and escalation, never approval; changed artifacts retain historical evidence under a distinct review ID.

`GET /api/reviews` applies per-file, count, aggregate, and response bounds without writing, launching, or contacting GitHub. `GET /api/review-artifact?review=<id>` lazily returns exact artifact text only after validating the review ID, descriptor-relative no-follow traversal, regular file type, 1 MiB bound, UTF-8 decoding, and SHA-256 hash of the returned bytes; malformed, stale, non-regular, out-of-project, or oversize reads fail closed without content. The accessible **Review** view follows Agents and preserves Workflow as the default. Collapsed summaries expose reviewer completion, finding counts, synthesis, and human resolution; an on-demand details viewer presents exact artifact text inertly. Current and historical/stale records retain keyboard focus and text selection during unchanged polling, with responsive cards and independent request/timer state.

### Dependency planning workspace

The M3 preview increment adds `tools/council_planning.py` and a visible **Plan** view. Operators can create, edit, reset, and confirm-delete stable keyed epics/features/tasks with titles, descriptions, priorities, parent links, blocked-by keys, and optional planned milestones. Missing references, duplicates, self-links, cycles, invalid milestone dates, and deletion of assigned milestones are refused without changing the previous plan. Complete item and milestone content determines an exact revision; all mutations require that base revision and hold a shared lock through atomic 0600 writes. Human approval binds the current revision and becomes stale after edits. Plans written before milestones are read with an empty milestone collection and unassigned items without changing disk; their new normalized content hash makes previous approval stale for explicit human reapproval.

The guarded API uses the existing loopback Host/Origin and independent action-token checks, exact JSON fields, body/collection limits, and 409 conflict responses for both `/api/plan/items` and `/api/plan/milestones`. The native Plan workspace includes labeled milestone create/edit/delete forms and milestone assignment selects. Dirty item and milestone editor cards retain input during polling and external changes, including remote deletion and newer edits made during in-flight saves/creates; mutation sequencing prevents older reads from replacing newer responses. The publication preview returns milestone operations followed by dependency-ordered issue/parent/blocked-by operations with `publication: not-attempted`; preview itself never calls GitHub. Actual publication is a separate protected lifecycle action described below. Backlog filters are scoped to their own form so delivery polling cannot mutate Plan controls. Real-Chrome coverage exercises milestone CRUD, assignment, preview, dirty polling, keyboard navigation, and mobile layout.

### Approved host publication

`tools/council_publish.py` completes the local-plan preview path with a dry-run default and explicit `--apply --revision <hash>`. Apply requires exact current human approval, configured repository identity, and distinct owner-only read/write credential files. Fixed bounded GitHub requests reconcile stable-key markers on milestones and issues, accept exact open matches for retry, and refuse edited/closed remote records. All remote records are reconciled before mutation; milestones are created or safely updated first, then issues with verified integer milestone assignments, native parent/sub-issue and blocked-by relationships, and optional project insertion. Schema-2 locked atomic journals record each accepted result and assignment; schema-1 history is normalized without losing prior content hashes. Interruptions remain uncertain and retry reconciles without duplicate creation. Later approved revisions archive the previous journal and update only content and assignments matching the previous accepted identity. Local milestone deletion never deletes/closes a remote milestone. Remote content is checked immediately before updates, but GitHub issue/milestone PATCH has no documented atomic compare-and-swap, so a concurrent remote edit remains a disclosed race. The Plan view retains the host command and also offers the separately protected dashboard publication action; write credentials remain host-only and never enter browser code. Fake-transport tests cover authority, fixed routes, ordering, conflicts, assignments, project insertion, interruption, legacy history, and concurrent runs; no live-write success is claimed without a separately provisioned token.

### M4 document walking skeleton

`examples/document_manager/` is a working local-first product slice using only the Python standard library. A native browser form uploads one raw document up to 5 MiB; fixed routes list newest-first SQLite metadata and download exact bytes by opaque UUID. Original Unicode filenames use safe attachment headers, and content is written atomically before transactional metadata insertion. Invalid requests and storage failures return bounded errors without raw content, stack traces, credentials, or internal paths. The UI uses labeled native controls, textual status, inert metadata, keyboard-focusable download links, and responsive dark navy/mint cards.

The example-local Dockerfile runs as non-root with an explicit `/data` volume and host-loopback publication. Host and container upload/list/download and restart persistence are covered by real tests. Real Chrome selects an actual file, downloads and compares its bytes, rejects an empty upload without losing existing documents, and checks focus/mobile layout. A newly spawned disposable repository with no remote or credential file passed the focused API/browser suite and explicit Docker acceptance. This remains a local personal-product example, not a production multi-user service; AI search is not implemented.

### Automated product bootstrap

`./ai-council bootstrap` provides resumable provider-backed inception through discovery, architecture, concurrent independent Claude/Codex review, and Kimi synthesis. Fixed built-in CAO profiles, bounded prompts/results, exact session/worktree identity, real Git worktrees, CR2 links, and M2 validators replace manual provider and evidence commands. Coordination state stays in the primary repository; the Workflow, Review, and Plan read models follow its registered task worktree. State excludes credentials, raw replies, and provider prompts.

Synthesis pauses for identified-human exact vision/architecture approval. Approval unlocks bounded OpenSpec/backlog generation with strict validation and atomic M3 plan writes; neither architecture nor backlog completion approves GitHub publication. Existing artifacts, staged work, malformed state, edited OpenSpec files, wrong review baselines, and nonempty plans fail closed. Provider/output failures preserve exact resume sessions and completed reviewer evidence. Failed or uncertain artifact stages can adopt a late regular bounded artifact only after exact original terminal/provider/session/incarnation and pane working-directory validation; the original identity is recorded before provider polling, and a no-follow descriptor supplies both content hashing and stability checks. Legacy unbound identities fail closed, no provider prompt is resent during adoption, and existing content hashes remain immutable.

For file-backed Claude/Codex reviews, provider findings are read as bounded review-specific JSON inside the exact reviewer's independent worktree and copied byte-for-byte to canonical M2 input only after no-follow stability checks. M2 validates the staged digest along with its existing schema and finding rules, rejecting changed, malformed, partial, mixed, or terminal-formatted content before reviewer completion or bootstrap artifact state is committed.

For a failed or uncertain synthesis whose recorded provider session has disappeared, `bootstrap resume --reconcile` requires proof from `cao session list --json` that the old session is absent and no synthesis output already exists. It then persists a unique replacement identity before using the existing bounded Kimi launch, polling, exact-run link, and synthesis validation. Active or unprovable sessions fail closed without a launch; timeouts and output-extraction failures alone never authorize replacement. A replacement that fails with no valid JSON can have late file output adopted by ordinary resume only after its exact terminal identity, provider, worktree, incarnation, and completed/idle status match; no second prompt is sent. The real Post-it Wall exercise first exposed rejected stored Kimi credentials and then stale `processing` metadata with no active CAO session or synthesis file. Guarded reconciliation launched one replacement; CAO then exposed completion before the file appeared. Ordinary resume adopted the late output after exact completed-terminal validation without a second prompt. The live run reached `awaiting-approval` with all 22 reviewer findings referenced exactly once, preserved the blueprint and historical evidence, left the plan empty, and still requires human architecture approval.

### Dashboard lifecycle controls

`tools/council_jobs.py` stores bounded, locked, atomic lifecycle jobs with one executing job per repository, immutable sanitized request evidence, idempotent submissions, and hashed worker leases. Only atomic creation or exact original-job recovery leases a worker; replayed requests never launch duplicates. Each job also retains at most 50 timestamped event records for submission, transition, restart, recovery, and current status, with optional allowlisted public run/review/session/publication evidence references; older stores receive a read-only normalized observed event. Event fields exclude provider text, prompts, credentials, and diagnostics. Read models isolate malformed job records with bounded per-record errors while preserving unrelated valid jobs; all mutations still reject a malformed store without writing. Before every atomic write, deterministic oldest-first event pruning across jobs enforces the aggregate 1 MiB store bound while retaining each job's latest event, so active jobs can still record recovery and terminal transitions. Nonblocking singleton locks precede dashboard and broker recovery; repeated healthy UI starts reuse existing services. Dashboard and broker startup recover only their own worker class, transitions require the current lease, and uncertain automation recovery reuses the generated session with reconciliation. `tools/council_lifecycle.py` runs bootstrap and implementation/review work in background threads using existing validators, with provider launch/send/read operations delegated through CAO's authenticated operator session API rather than local provider CLIs. Fixed protected routes expose job state, next eligible issue, bootstrap actions, and implementation/review actions with action-token and loopback Host/Origin checks.

`tools/council_host_jobs.py` provides the host-only publication/PR broker with a per-repository owner-only token and host-only discovery metadata. The UI launcher starts and stops it with the dashboard and forwards its capability only to the separate dashboard service. Publication and PR work execute in the server-selected active bootstrap worktree while their locked job records stay in the primary repository. Plan publication uses the exact approved revision and maps real journals to scalar outcome evidence. PR actions require exact implementer-run branch/base/head evidence and configured repository identity on every numbered read. Creation adopts an exact existing open PR, merge adopts an exact already-merged result, and otherwise an open PR with freshly verified required checks is mandatory. PR creation/check/merge responses are durable accepted jobs, and the browser polls their terminal evidence rather than treating acceptance as success. No provider prompt, transcript, token, or token path enters job state, and no automatic approval, direct push, admin bypass, or terminal/session deletion is added.

### Live agent activity

The Activity view polls only expanded, visible current terminals and uses the bounded CAO byte-range route through the authenticated dashboard proxy with exact terminal/session/incarnation/provider/worktree checks. CAO returns base64 bytes and an exact read count; one identity-scoped streaming `TextDecoder` preserves split UTF-8 characters without deriving offsets from decoded text. Each poll also reads the exact terminal's working-directory route because CAO's session-terminal and exact-terminal response shapes differ; missing or inconsistent worktree evidence fails closed. Identity is checked again after every byte-range response before decoding or advancing the offset, and incomplete identity fields refuse output reads. Identity-scoped byte offsets prevent duplicate chunks, per-card generations discard stale responses, and browser retention is capped at one million characters across at most 20 recently used identities with deterministic oldest-first eviction. Missing logs, truncation, and deletion preserve verified cached chunks as historical/incomplete rather than reporting successful EOF. Native controls support pause/resume and operator-owned follow scrolling without changing keyboard focus or unnecessarily rewriting selected output. Provider text is rendered inertly and never persisted into lifecycle events. Lifecycle event history and follow-up communication states remain in Workflow; Activity provides a direct native link rather than claiming to host those states. Token usage and complete historical output remain unknown when CAO exposes no exact evidence.

### M5 thin launcher automation

`./ai-council next` performs read-only selection from a complete fresh CR1 snapshot, exact current human plan approval, a complete matching M3 journal, and one focused OpenSpec change. Closed, blocked, parent, excluded, stale, or unmapped work is refused. `./ai-council implement owner/repository#N` prepares an isolated Kimi branch/worktree; `review` requires the exact implementation run and prepares a distinct Codex worktree at that implementation revision. `--change` resolves active-change ambiguity.

The host computes the same path-scoped Compose project and delegates fixed arguments without shell interpolation. Internal CAO launch uses explicit provider/profile/session/worktree with bounded prompts and no auto-approve/yolo flags. A second exact terminal read precedes the existing CR2 write. Interprocess locking and exact-run reconciliation prevent duplicate concurrent/repeat launches. Dirty worktrees and provider failures remain recoverable without success records; explicit `--session ... --reconcile` rereads a known session before retry. No command commits, publishes, merges, schedules work, or adds unrestricted browser authority; the bounded UI lifecycle controls are described above. Deterministic tests cover selection, real Git, provider/identity failures, concurrency, recovery, dispatcher behavior, and updater preservation. A newly spawned repository exercised real `next`, CAO launch failure with a stable exact recovery session, terminal reconciliation without a success record, dirty-worktree preservation across update, container/dashboard restart, and review refusal without an implementation run. Live provider success is not claimed without authenticated evidence.

### Delivery read model

CR1 adds optional, repository-scoped GitHub Projects v2 mirroring. The operator approves a `delivery` object in `.ai/council/project.json` containing exact project, repository, field, and status-option IDs plus eligibility, calendar, and freshness bounds. Missing configuration produces `unconfigured`; malformed project JSON or a non-object delivery value produces a fixed sanitized `config-invalid` response without network or byte changes. Invalid mappings or project/repository identity changes also produce `config-invalid` and suppress counts rather than appearing as a healthy empty backlog.

On the host, `python3 tools/council_github.py discover`, `check`, and `sync` use fixed GraphQL read queries against only `https://api.github.com/graphql`. A 403 carrying `Retry-After` is classified as `rate-limited` and retains the hint, alongside existing primary-quota 403 and HTTP 429 handling; there is no automatic retry. The separately provisioned token comes from `AI_COUNCIL_GITHUB_TOKEN_FILE` or `$HOME/.config/ai-council/github-read-token`; the file must be current-user-owned, non-symlink, and mode `0600`. The collector requires `read:project` and minimum repository-read access, refuses project-write scope by default, and never reads the `gh` login. Collection is bounded to 100 items per page, 25 pages, 2,000 normalized items, 15 seconds, and 1 MiB responses.

Only a fully paginated, error-free, identity-matched collection atomically replaces `.ai/council/runtime/github/snapshot.json`. Bounded failure metadata goes to `last-attempt.json`; failed, partial, unauthorized, or rate-limited refreshes preserve the last complete snapshot and its original observation time. Runtime directories are 0700 and files 0600, symlinks are refused, and `.ai/council/runtime/.gitignore` keeps observations untracked. The updater treats configuration, runtime data, workflow state, and worktrees as project-owned.

`GET /api/delivery` reads only local configuration/runtime files and derives current mappings at read time. It never invokes GitHub or writes runtime state. Workflow remains the default view. **Progress** shows the canonical project link, selected/current iteration or Unscheduled, exclusive end and remaining-day context, all issue-count status totals, attention items, coverage, freshness, and sanitized errors. **Backlog** groups eligible issues by iteration and mapped status, retains native blocked-by dependencies separately from Blocked status, and stores iteration/status/priority filters in the URL hash. Missing Iteration/Priority/Estimate mappings still support Unscheduled issue-count work without points or forecasts.

Delivery polling has independent request/timer state. Progress and Backlog polite status regions are rewritten only when their text changes; unchanged polls produce no new announcement, while fresh failure and recovery transitions still update. Workflow, CAO, and delivery failures remain visible without suppressing one another. Untrusted titles and diagnostics are text-only, and only validated `https://github.com/` links become clickable. Invalid configuration or unavailable data omits counts rather than substituting zeros.

### Delivery history

CR3 adds `tools/council_history.py` and a **History** view after Progress. Successful host sync and explicit `capture` create idempotent, locked, atomic 0600 observations containing only stable item IDs, status, iteration, estimates, counts, and timestamps. No titles, links, prompts, output, or credentials are retained. Capture is limited to 500 records; age over 90 days is identified, but only explicit `purge --before` deletes confined records.

`GET /api/history` applies exact iteration query and response bounds without writes or network calls. The derived model exposes count-based burndown/burn-up, unique throughput, provisional velocity with explicit denominators, scope/reopen/iteration/estimate corrections, baseline/cutoff coverage, and time gaps. Missing baselines remain unknown and points require configured, complete numeric coverage. The native view provides described SVG charts, an equivalent accessible table, responsive keyboard controls, and independent polling/failure recovery.

### Exact-run statistics

CR4 adds `tools/council_statistics.py` and a **Statistics** view after Review. Current counts require exact terminal/session/incarnation/repository matches; providers and explicit roles are grouped independently, and health separates processing/waiting/idle/completed/error/unknown. CAO outages produce unknown current/health values rather than zero. Duration observations report covered and right-censored counts, exact cutoff, and observed versus completed averages.

Explicit `capture` stores only run ID, status, repository, and timestamp in locked, atomic, idempotent 0600 records. Time-weighted processing uses covered intervals, excludes gaps over 300 seconds, and reports denominators/cutoff. Frozen delivery metrics reuse CR3. PR/CI outcomes and provider token/quota/cost remain unavailable without verified structured evidence. `GET /api/statistics` reads CAO loopback and bounded local records without writes or GitHub. The native view supplies metric cards, role/provider/health tables, and described parallelism SVG/table with independent failure recovery and unknown-not-zero labels.

### Follow-up safety

TD-1 adds a server-side current-state check before every dashboard follow-up. The request must match the terminal's exact session incarnation and current status generation. Processing, unknown, exited, and otherwise unsafe states are refused without forwarding input. Ask/guide intents are accepted only for idle/completed terminals; answer intent requires an observed `waiting_user_answer` state on a provider verified to support it (currently Claude Code and Codex, not Kimi).

The browser performs the same current-state read immediately before submission, preserves unsent drafts, and never auto-retries. Each form remains bound to the originally displayed session/incarnation; terminal-ID reuse or a replacement run is refused rather than silently receiving an old draft. Intent and text are captured before asynchronous work and locked during submission. CAO's `dispatch_boundary` is a nonnegative integer output generation, including valid `0`; `success` plus that boundary is reported as **accepted, not yet observed**, not as delivered or complied with. When the exact run's `output_generation` advances beyond the boundary, the form reports **response observed**, without claiming semantic compliance. Unknown upstream outcomes and network/5xx errors are uncertain and require operator reconciliation. The remaining time-of-check/time-of-use race is small but real; the server precheck is the safety boundary, not the browser.

### Proxy and security contract

The dashboard proxies only exact required CAO route families:

- Health.
- Sessions.
- Session terminals.
- Individual terminal state.
- Terminal output.
- Provider discovery.
- Terminal input for follow-up messages.

It implements:

- CAO bearer authentication.
- Loopback Host checks.
- Loopback Origin checks.
- An independent random `COUNCIL_ACTION_TOKEN` for dashboard actions, generated per dashboard startup; the CAO bearer token remains server-side.
- Constant-time action-token comparison using `hmac.compare_digest`.
- Bounded request time and response size.
- A maximum follow-up message size.
- No DELETE/PUT/PATCH proxy surface.
- No repository-wide static file serving.
- A private CAO launcher wrapper that redacts follow-up `message` and credential query parameters from Uvicorn access/error records without modifying CAO source.
- An output-query allowlist: only the exact terminal output route accepts one `mode=last` or `mode=full` parameter; missing, duplicate, unknown, and arbitrary parameters are rejected before any upstream request.
- Controlled runtime logs restricted to 0600 on startup, including existing CAO log files; the startup umask is 077 and the CAO token file is 0600.
- Content Security Policy for the static site.

## 11. Current dashboard limitations

These are implemented limitations, not bugs to hide:

1. **No launch form in the thin dashboard.** It visualizes existing CAO sessions and sends follow-ups. Creating new sessions currently requires a CAO CLI/API call or an operator-assisted task. A launch form is a future enhancement, not current behavior.
2. **No automatic OpenSpec/CAO association.** CR2 supports manually validated exact-run links, but the dashboard cannot infer which CAO terminal implements which OpenSpec change.
3. **Approval is informational.** The dashboard cannot enforce specification or PR approval by itself.
4. **Output is incomplete.** `mode=last` is a provider-specific last-response extraction, not a tail or complete history; `mode=full` is a bounded rolling buffer. Partial, unavailable, or stale output must not be interpreted as a complete agent transcript.
5. **Provider restrictions vary.** CAO's role restrictions are not equally enforceable across providers. Docker mounts and credentials remain the actual security boundaries.
6. **Session recovery is not guaranteed by the custom dashboard.** Worktrees persist, but active sessions may need to be recreated after a CAO restart.
7. **Legacy runtime metadata may contain absolute container paths.** Do not clean legacy worktrees blindly from the host.
8. **Delivery refresh is manual and host-run.** There is no daemon, browser refresh mutation, unattended scheduler, or in-container credential by default.
9. **History starts only when captured.** Manual capture leaves explicit gaps; there is no automatic backfill, unattended scheduler, or claim that history is authoritative. Points require configured numeric coverage.
10. **CR1 integration remains human-reviewed.** The separately authorized disposable GitHub smoke is complete; PR integration and archive remain separate decisions.

## 12. AI-agent operating rules

An agent working in this repository must:

1. Read `AGENTS.md` and `.ai/council/POLICY.md` first.
2. Use the existing launcher and dependency/lockfile conventions; do not introduce a new framework without a reviewed reason.
3. Treat OpenSpec as the durable requirement and decision store.
4. Use a focused branch/worktree and never edit protected `main` directly.
5. Add or update tests for behavioral changes.
6. Run `bash .ai/scripts/quality-gate.sh` before completion.
7. Never weaken checks, expose secrets, or print token contents.
8. Never delete worktrees with uncommitted or untracked work.
9. Never auto-push or auto-merge `main` unless the human explicitly requests the exact operation.
10. Distinguish verified behavior from hypotheses, especially provider status and model selection.
11. Record intentionally deferred work in the technical-debt epic and link each issue to the development project.
12. Do not claim a UI control or workflow exists without verifying the running implementation.

## 13. Verification evidence

The following has been observed in the disposable smoke repository:

- OpenSpec 2.3.0 initializes successfully for Kimi, Codex, and Claude with project scope.
- Strict OpenSpec validation succeeds.
- CAO 2.5.5 reports healthy service state.
- Claude, Codex, and Kimi are discovered by CAO.
- Kimi Code 2.9.0 completes a thinking-enabled turn with `kimi-code/k3.1-pro`.
- Two independent CAO worktrees complete and expose separate output.
- A follow-up receives an observed response.
- The browser-facing proxy accepts a protected follow-up and the response is observed.
- Cezar is absent from the rebuilt image.
- A deliberately dirty worktree marker survives the replacement verification.
- The current dashboard renders collapsible implementation nodes in headless Chrome.
- JavaScript syntax and session-terminal discovery have automated regression tests.
- M1 merged in PR #26 with 62 passing tests on `main` and green GitHub Actions.
- Chrome checks covered valid/empty/invalid/stale/failed states, CAO-independent workflow rendering, text-only output, keyboard operation, and focus preservation.
- A disposable document-manager M1 run produced six committed inception artifacts, exact G1/G2 approvals, a validated handoff, and no application implementation or remote.
- TD-1 regression tests cover processing, stale incarnation/generation, invalid intent, unsupported Kimi answers, native Claude/Codex answers, precheck outage, and exactly one forwarded POST; real Chrome checks cover zero/positive CAO dispatch boundaries, accepted-versus-observed messaging, replacement-run refusal, and draft preservation.
- TD-2/TD-3 tests prove the browser action token differs from the CAO admin token, the CAO token cannot authorize dashboard actions, sensitive follow-up text and credentials are redacted, startup uses independent credentials, and controlled logs are 0600.
- CR1 fixture tests cover configuration, eligibility, fixed-query collection, pagination/bounds, atomic snapshots, side-effect-free reads, and updater preservation. Real Chrome fixture checks cover 36 Progress/Backlog, keyboard/focus, URL-hash, malicious-content, independent-outage, and 320px/coarse-pointer cases.
- The authorized disposable GitHub smoke verified discover/check/sync, 13 raw and 8 eligible items, exact current-iteration counts, all exclusion classes, native dependencies, updater/restart preservation, and five live Chrome checks. Revoking the token produced `auth-error` without changing the last-complete snapshot SHA-256; the local token file was then removed.
- CR2 Chrome checks cover exact current/past Agents identity, text-only hostile metadata, record diagnostics, focus, and 320px/coarse-pointer behavior, plus draft/submitting/refused/accepted/observed/uncertain dialogue states, unsupported Kimi answers, replacement-run refusal, and no automatic retry.
- The disposable CR2 smoke linked a real CAO terminal/incarnation to issue #34, rejected a stale incarnation, and preserved the record through update/restart. Kimi provider initialization timed out and was recorded as failure, not a response; the real failed run appeared past/unavailable, refused follow-up with HTTP 409, and disclosed no smoke text or credential in controlled logs.
- CR3 local fixture evidence passed explicit CLI capture, identical recapture, restart byte preservation, bounded read/model derivation, explicit expired-record purge, and live headless-Chrome chart/table rendering. No GitHub write or live provider claim is implied.
- CR4 fixture evidence covered exact current/past identities, separated health, censored durations, time-weighted parallelism with gaps, and real-Chrome card/table/chart failure behavior. The isolated container CLI captured two observed zero-run samples that survived restart and rendered in live Chrome; no provider response or PR/CI/usage success is inferred.
- The M2 provider smoke launched Claude Code, Codex, and Kimi in explicit separate worktrees and retained their exact run records. Claude and Kimi initialization timed out; Codex reached its sign-in prompt without a response. The review records both reviewers as unavailable, synthesis as incomplete, and escalation as required, with no human resolution or retained raw output. Live headless Chrome rendered that failed council state without inventing findings or approval.

## 14. Example usage

### Open the current dashboard

```bash
cd /Users/lucian.hanga/private/lgit/ai-council-smoke.ITEHl4
./ai-council url
```

If the dashboard is not running:

```bash
./ai-council up
./ai-council ui-background
./ai-council url
```

Cold CAO startup can take about 90 seconds in the observed environment.

### Parallel consultation

Storage example prompt:

```text
For a Post-it wall MVP, compare localStorage with IndexedDB.
Recommend the simplest option and list two risks. Do not write code.
```

UI example prompt:

```text
Propose a minimal responsive and accessible layout for a Post-it wall MVP.
List the main UI components and one keyboard interaction test.
Do not write code.
```

Watch both terminal nodes independently, then record the decision:

```text
We will use localStorage. Record that decision in
openspec/changes/add-postit-wall/design.md.
Do not implement anything yet.
```

### Intended product sequence

```text
GitHub issue
→ OpenSpec proposal
→ Human specification approval
→ Independent implementation worktrees
→ Live questions and decisions
→ Tests and independent review
→ Human PR approval
→ OpenSpec archive
```

## 15. Operational recipes

### Refresh smoke after a merged template change

```bash
cd /Users/lucian.hanga/private/lgit/ai-council-smoke.ITEHl4
./ai-council update --apply
./ai-council up
./ai-council ui-background
./ai-council url
```

### Reauthenticate a provider

```bash
./ai-council shell
kimi login
exit
```

Use `claude` and `codex login` for the other providers. Normal template updates preserve the home volume; reauthentication is needed only for provider expiry/rejection or explicit volume deletion.

### Diagnose the dashboard

```bash
./ai-council doctor
./ai-council logs
curl --fail --silent "$(./ai-council url)api/health"
```

If a URL stops working, get a fresh URL before debugging. Docker recreation changes the host port.

### Handle a failed agent task

Read the actual terminal error before retrying. Distinguish:

- Missing host/browser dependency.
- Provider authentication failure.
- Provider session concurrency error.
- Application test failure.
- Orchestration or proxy defect.

Do not reinstall packages or restart providers blindly.

### Integrated local acceptance

`python3 -m unittest tests.test_e2e_acceptance -v` spawns a disposable repository and exercises real dashboard APIs and Chrome before and after updater/restart. It covers all nine views, runtime/project-owned/dirty-file preservation, explicit history retention, bounded exact-run observations, native publication preview, unauthorized/Origin-invalid actions, accessibility, hostile text, CAO outage/recovery, and unchanged human gates. The local run completed both tests without skips, including both Chrome passes. The separately opt-in `RUN_DOCUMENT_MANAGER_DOCKER=1` non-root upload/download/restart test also passed and cleaned its test resources.

These are local fake-external results: no provider login, credential, GitHub mutation, plan publication, or automatic approval is used. Authenticated Post-it Wall synthesis and capability archival completed in #70; live GitHub publication remains separately authorized and is not claimed by the E2E suite.

## 16. Current GitHub follow-up items

- All previously tracked implementation topics through PR #98 are complete; new findings are linked under #5.
- Epic #5 is the durable home for future deferred improvements.
- Epics #14 and #32 are closed after all M1–M5 and CR1–CR4 increments completed.
- Issue #70 completed authenticated Post-it Wall synthesis validation and capability archival.
- Issues #85, #2/#3, #23/#44, and #87/#88 completed structured reviewer recovery, updater coverage, diagram ownership, lifecycle bounds, and Activity presentation.
- Obsolete Cezar issues #4/#8 are removed from the active board; issue #10 completed the CAO replacement.

## 17. Source references

- `README.md` — visual project entry point and documentation links.
- `docs/ARCHITECTURE.md` — system boundaries and authorities.
- `docs/DEVELOPMENT.md` — product-development and review workflow.
- `docs/NEXT_STEPS.md` — prioritized upcoming work.
- `docs/USAGE.md` — operator setup and commands.
- `AGENTS.md` — mandatory repository agent guidance.
- `.ai/council/POLICY.md` — security and workflow policy.
- `docs/BOOTSTRAP.md` — initialization and isolation.
- `docs/superpowers/specs/2026-12-03-openspec-cezar-pilot-design.md` — OpenSpec pilot design.
- `docs/superpowers/specs/2026-12-04-cao-replacement-design.md` — corrected CAO replacement design.
- `docs/superpowers/plans/2026-12-04-cao-replacement.md` — CAO implementation plan.
- `docs/images/ai-council-architecture.svg` — current visual architecture.
- CAO upstream: https://github.com/awslabs/cli-agent-orchestrator
- OpenSpec upstream: https://github.com/Fission-AI/OpenSpec
- Kimi model documentation: https://www.kimi.com/code/docs/en/kimi-code/models.html
