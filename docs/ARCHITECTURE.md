# Architecture

## Purpose

AI Council is a reusable GitHub repository template for isolated, multi-provider AI-assisted development. One cloned or adopted repository receives one independent Docker Compose project with separate CAO and dashboard services, persistent service-specific home volumes, a workflow read model, and a loopback dashboard.

![Two isolated AI Council repository environments and their pull-request workflow](images/ai-council-architecture.svg)

## System boundaries

| Component | Responsibility | Authority |
|---|---|---|
| GitHub Issues/Projects/PRs | Work tracking, native dependencies, review, and human integration | GitHub |
| OpenSpec | Proposal, requirements, design, tasks, approval revision, and archive | OpenSpec + Git |
| CAO | Provider-specific agent terminals, worktrees, status, output, and follow-up transport | CAO |
| Docker Compose | Repository-specific CAO/dashboard services, network, read-only roots, and persistent service homes | Docker |
| Workflow manifest | Visualization references for stages, handoffs, gates, and checks | `.ai/council/workflow.json` is a validated read model, not a second authority |
| Dashboard | Accessible presentation, bounded live agent activity, protected follow-up behavior, and guarded lifecycle initiation | Exact human approvals only; no provider/GitHub credential ownership, automatic approval, or persistent transcript store |
| Updater | Non-destructive propagation of template-managed files | `tools/adopt.py` and its ignored hash manifest |

## Repository isolation

The `./ai-council` launcher derives a stable Compose project name from the absolute checkout path. Each project has its own CAO/dashboard services, network, service-specific home volumes, and random loopback cockpit port. There is no common controller, shared home volume, mounted Docker socket, or mounted directory containing other projects.

Agents within one repository share the CAO service and its provider login volume. The separate dashboard service has no provider processes or provider login volume, and only it receives the per-repository host-broker capability. Broker tokens and discovery metadata remain in host-owned configuration outside the repository mount. This is cross-repository and provider/dashboard isolation, not per-provider credential isolation. Worktrees preserve Git changes but are not a security boundary. Dirty and untracked work must never be deleted during launcher shutdown or template updates.

## Inception and delivery flow

```text
Human brief
  → OpenSpec proposal/design/spec/tasks
  → Exact-revision human approval
  → CAO implementation worktrees
  → Questions and recorded decisions
  → Tests + independent review + GitHub CI
  → Human PR integration
  → OpenSpec archive
```

The M1 workflow utility validates schema, nested types, unique IDs, transitions, stage dependencies, handoff cycles, exact artifact hashes, missing artifacts, and confined paths. Approved artifacts and manifests are each bounded to 1 MiB. D1/D2 completion requires G1/G2 approval; D2 also requires the approved D1 → D2 handoff. Re-approval rebinds existing handoffs for that artifact to the renewed content hash.

The dashboard reads the validated manifest through `GET /api/workflow` and renders stages, owners, revisions, sessions, handoffs, gates, checks, and CAO terminals. It preserves expansion/focus, uses text-only output, and continues showing workflow state when CAO is unavailable. It never serves arbitrary repository files or infers approval from agent completion.

CR2 adds project-owned exact-run records under `.ai/council/runtime/runs/`, written only by the manually validated `council_runs.py link` command. `GET /api/runs` reads those bounded records without writing or launching. The Agents view derives current/past state from exact terminal/session/incarnation identity; records remain observational and contain no raw dialogue or approval authority.

M2 adds exact-revision architecture-review records under `.ai/council/runtime/reviews/`. `council_review.py` binds the canonical blueprint path, SHA-256 content hash, and round to separate Claude Code/Codex reviewer runs and worktrees. Structured findings use an exact-field schema; raw prompts, transcripts, and provider output are never retained. Changed content creates a new revision, and a second round requires an explicit retry after terminal reviewer states. Runtime writes refuse symlinks, use restrictive permissions and atomic replacement, and cannot launch providers or contact GitHub. A distinct Kimi run supplies a structured synthesis file whose references cover every reviewer finding exactly once; disagreement retains both positions and requires human escalation. The separate `resolve` transition records an identified human decision without modifying reviewer evidence. `GET /api/reviews` performs bounded, confined reads and derives current versus historical/stale presentation without modifying evidence. The accessible Review view has independent polling and renders all provider text inertly.

M3 adds a project-owned local planning preview at `.ai/council/runtime/planning.json`. Stable work-item keys, parent links, and blocked-by relationships are validated against missing references and cycles. Revisions hash the complete item content; mutations require that base revision and hold a shared interprocess lock through validation and atomic replacement. Approval names a human and exact revision, becomes stale after edits, and grants no GitHub authority. Publication previews order operations without contacting GitHub.

The bounded planning API provides `GET /api/plan`, `GET /api/plan/preview`, `POST /api/plan/items`, `PATCH`/`DELETE /api/plan/items/<key>`, and `POST /api/plan/approve`. Every mutation requires loopback Host/Origin checks, the independent dashboard action token, exact JSON fields, and the current base revision. Stale writes return 409; invalid content returns bounded 400/422 diagnostics; unknown routes and keys do not mutate state. GET and preview have no write, provider, or GitHub side effects.

Approved M3 publication executes through `tools/council_publish.py --apply --revision <hash>` or the equivalent guarded dashboard action. Both require exact current human approval and host-only read/write credential files with restrictive permissions. Fixed bounded GitHub REST routes reconcile stable issue keys, create issues in dependency order, and add native parent/sub-issue and blocked-by relationships using integer IDs; optional project insertion uses a fixed GraphQL mutation. The browser can submit the protected action but never receives a credential or unrestricted mutation channel. A locked, atomic project-owned publication journal records accepted identities and operations for retry; edited/closed remote issues conflict and unknown outcomes remain uncertain.

CR3 adds versioned observations under `.ai/council/runtime/history/`. Explicit host capture and successful sync retain only stable item IDs, status, iteration, numeric estimate, counts, and timestamps—never issue titles, links, prompts, output, or credentials. Capture is locked, atomic, idempotent, confined, and bounded to 500 records. `purge --before` explicitly removes expired records; age or failed collection never deletes automatically. The read model derives burndown/burn-up, unique throughput, provisional velocity, scope/reopen/estimate corrections, numeric coverage, baselines, cutoffs, and time gaps. `GET /api/history` is side-effect-free, and the History view supplies described SVG plus an equivalent table with independent polling.

CR4 adds exact-run statistics and explicit observations under `.ai/council/runtime/run-observations/`. Current counts require terminal/session/incarnation/repository matches. Health separates processing, waiting, idle, completed, error, unknown, and unavailable. Durations disclose covered/censored counts and cutoff. Explicit samples retain only run ID, health status, repository, and timestamp; time-weighted processing uses covered intervals and marks gaps over 300 seconds rather than zero. Frozen delivery metrics reuse CR3. `GET /api/statistics` reads only the fixed internal CAO service and local records, without writes or GitHub. The accessible Statistics view provides cards/tables and described SVG/table output with independent failures.

## UI visual language

The user-approved reference is [the AI Council UI theme](images/ai-council-ui-theme.svg): dark navy surfaces, mint primary accents, amber attention states, compact cards/chips, monospace metadata, and clear workflow hierarchy. All views use semantic controls, visible keyboard focus, responsive layouts, and status text rather than color alone. See the [control-room design](superpowers/specs/2026-12-04-delivery-control-room-design.md) for the complete rules.

## Delivery control room

The companion roadmap is implemented incrementally:

1. **CR1:** host-synchronized, read-only GitHub Projects v2 Progress and Backlog views are implemented.
2. **CR2:** safe exact-run agent workspaces add manual linking, an Agents view, and provider-correct dialogue states after CAO safety/privacy prerequisites.
3. **CR3:** bounded observations and trustworthy sprint history are implemented with explicit retention/purge.
4. **CR4:** agent and delivery statistics are implemented with exact-run and coverage evidence.
5. **E2E:** final recovery, security, accessibility, updater, and retention acceptance.

CR1 uses host-run sync so its read credential stays outside the agent container. `GET /api/delivery` reads only the last complete local snapshot and never triggers a GitHub request. No new orchestrator, database service, frontend framework, or cross-repository fleet is added.

## Security references

- [Project policy](../.ai/council/POLICY.md)
- [Current implementation and known limitations](CURRENT_IMPLEMENTATION.md)
- [Development and review workflow](DEVELOPMENT.md)
- [Usage and credential handling](USAGE.md)
- [GitHub Projects API](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects)
- [CAO upstream](https://github.com/awslabs/cli-agent-orchestrator)
