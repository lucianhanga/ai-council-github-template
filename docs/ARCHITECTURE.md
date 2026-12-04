# Architecture

## Purpose

AI Council is a reusable GitHub repository template for isolated, multi-provider AI-assisted development. One cloned or adopted repository receives one independent Docker Compose project, coding-agent environment, persistent home volume, workflow read model, and loopback dashboard.

![Two isolated AI Council repository environments and their pull-request workflow](images/ai-council-architecture.svg)

## System boundaries

| Component | Responsibility | Authority |
|---|---|---|
| GitHub Issues/Projects/PRs | Work tracking, native dependencies, review, and human integration | GitHub |
| OpenSpec | Proposal, requirements, design, tasks, approval revision, and archive | OpenSpec + Git |
| CAO | Provider-specific agent terminals, worktrees, status, output, and follow-up transport | CAO |
| Docker Compose | Repository-specific container, network, read-only root, and persistent home | Docker |
| Workflow manifest | Visualization references for stages, handoffs, gates, and checks | `.ai/council/workflow.json` is a validated read model, not a second authority |
| Dashboard | Accessible presentation and protected existing follow-up behavior | No issue-status or approval authority |
| Updater | Non-destructive propagation of template-managed files | `tools/adopt.py` and its ignored hash manifest |

## Repository isolation

The `./ai-council` launcher derives a stable Compose project name from the absolute checkout path. Each project has its own container, network, persistent credential volume, and random loopback cockpit port. There is no common controller, shared home volume, mounted Docker socket, or mounted directory containing other projects.

Agents within one repository share its container and login volume. This is cross-repository isolation, not per-provider credential or process isolation. Worktrees preserve Git changes but are not a security boundary. Dirty and untracked work must never be deleted during launcher shutdown or template updates.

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

## UI visual language

The user-approved reference is [the AI Council UI theme](images/ai-council-ui-theme.svg): dark navy surfaces, mint primary accents, amber attention states, compact cards/chips, monospace metadata, and clear workflow hierarchy. All views use semantic controls, visible keyboard focus, responsive layouts, and status text rather than color alone. See the [control-room design](superpowers/specs/2026-12-04-delivery-control-room-design.md) for the complete rules.

## Planned delivery control room

The companion CR1–CR4 roadmap is approved for planning; it is not current implementation:

1. **CR1:** host-synchronized, read-only GitHub Projects v2 Progress and Backlog views.
2. **CR2:** safe exact-run agent workspaces after CAO safety/privacy prerequisites.
3. **CR3:** bounded observations and trustworthy sprint history.
4. **CR4:** agent and delivery statistics.
5. **E2E:** final recovery, security, accessibility, updater, and retention acceptance.

CR1 uses host-run sync by default so its read credential stays outside the agent container. `GET /api/delivery` is planned to be side-effect-free: it will read only the last complete local snapshot, never trigger a GitHub request. No new orchestrator, database service, frontend framework, or cross-repository fleet is planned.

## Security references

- [Project policy](../.ai/council/POLICY.md)
- [Current implementation and known limitations](CURRENT_IMPLEMENTATION.md)
- [Development and review workflow](DEVELOPMENT.md)
- [Usage and credential handling](USAGE.md)
- [GitHub Projects API](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects)
- [CAO upstream](https://github.com/awslabs/cli-agent-orchestrator)
