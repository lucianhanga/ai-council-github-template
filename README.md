# AI Development Council

**One repository = one independent AI Council instance.** AI Council is a reusable GitHub repository template for isolated, multi-provider AI-assisted development on new or existing projects.

It combines Claude Code, Codex, Kimi Code, AWS Labs' CLI Agent Orchestrator (CAO), OpenSpec, Docker Compose, task-specific worktrees, independent review, PR quality checks, and a non-destructive updater. GitHub tracks work and human decisions, OpenSpec stores requirements and design, CAO executes agent terminals, and Docker isolates each project.

![Two repositories with independent AI Council containers, coding agents, persistent volumes, and a shared pull-request quality workflow](docs/images/ai-council-architecture.svg)

## Documentation

| Topic | Read |
|---|---|
| System boundaries, authorities, isolation, workflow, and UI | [Architecture](docs/ARCHITECTURE.md) |
| Product increments, GitHub/OpenSpec workflow, roles, testing, and review | [Development](docs/DEVELOPMENT.md) |
| Implemented behavior, verification evidence, and known limitations | [Current state of development](docs/CURRENT_IMPLEMENTATION.md) |
| Prioritized milestones, technical debt, and upcoming decisions | [Next steps](docs/NEXT_STEPS.md) |
| Setup, login, dashboard, inception, updates, and troubleshooting | [How to use it](docs/USAGE.md) |
| Minimal bootstrap checklist | [Bootstrap](docs/BOOTSTRAP.md) |

## UI look and feel

The approved dashboard reference uses dark navy surfaces, mint primary accents, amber attention states, compact developer-focused cards and chips, readable technical metadata, responsive layouts, and accessible status text.

![Approved dark navy, mint, and amber AI Council visual language](docs/images/ai-council-ui-theme.svg)

This is the target visual language for UI changes, not a claim that every depicted control is already implemented. The persistent rule is in `AGENTS.md`; detailed UI requirements are in the [control-room design](docs/superpowers/specs/2026-12-04-delivery-control-room-design.md).

## Current state

- **M1 is merged:** manual project inception, exact-revision approvals, workflow validation, and accessible visualization are available.
- **TD-1 follow-up safety is implemented:** exact run/state checks, provider-aware answers, honest acceptance states, and draft preservation.
- **TD-2/TD-3 credential and log privacy are implemented:** separate dashboard/CAO credentials, redacted follow-up text, and restricted runtime logs.
- **CR1 adds a read-only GitHub Projects mirror:** host-run synchronization feeds local Progress and Backlog views without browser credentials or GitHub writes.
- **CR2 adds exact agent run linking:** manual CAO identity checks connect current/past work to issues and OpenSpec changes without storing raw dialogue.
- **M2 adds independent architecture reviews:** exact-revision Claude/Codex findings, Kimi synthesis, escalation, human decisions, and a Review view.
- **M3 adds a local planning workspace:** create/edit/delete dependency-aware work items, approve exact revisions, and preview publication without browser GitHub writes.
- **Approved host publication is available:** a separate write credential enables reconciled issue creation/update, native relationships, project insertion, and recoverable journals.
- **CR3 adds delivery history:** explicit local observations feed accessible burndown/burn-up charts, progress tables, scope/reopen events, and honest baseline/gap coverage.
- **CR4 adds evidence-bounded statistics:** exact-run provider/role/health, censored durations, and observed parallelism with accessible charts/tables and no agent rankings.
- **Human approval remains mandatory** for specifications, publication, and PR integration.

See [Next steps](docs/NEXT_STEPS.md) for the prioritized plan and [Current implementation](docs/CURRENT_IMPLEMENTATION.md) for verified behavior.

## Quick start

```bash
gh repo create YOUR_ORG/my-new-app --private --template YOUR_ORG/ai-council-template --clone
cd my-new-app
./ai-council up
./ai-council login
./ai-council ui-background
./ai-council url
```

For an existing repository, use the non-destructive preview/apply overlay. Read [How to use it](docs/USAGE.md) before configuring credentials, tests, or updates.

## Security boundary

This is a development scaffold, not a guaranteed security sandbox. Separate repositories do not share standard mounts or login volumes. Agents **within the same repository** share its container and credentials and must be trusted. Worktrees isolate Git changes, not processes or credentials.

Never mount the host home, Docker socket, another repository, or credential store into an agent container. Keep the cockpit on loopback and preserve dirty worktrees. See [Architecture](docs/ARCHITECTURE.md) and [Usage](docs/USAGE.md) for the complete boundaries.

## Official references

- [CAO](https://github.com/awslabs/cli-agent-orchestrator)
- [OpenSpec](https://github.com/Fission-AI/OpenSpec)
- [GitHub template repositories](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-template-repository)
- [Claude Code](https://code.claude.com/docs/en/overview)
- [Codex CLI](https://learn.chatgpt.com/docs/codex/cli)
- [Kimi Code CLI](https://www.kimi.com/code/docs/en/kimi-code-cli/guides/getting-started)
