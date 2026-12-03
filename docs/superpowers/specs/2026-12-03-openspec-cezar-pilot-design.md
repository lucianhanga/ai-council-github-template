# OpenSpec with Focused Cezar Execution — Pilot Design

## Intent

Add OpenSpec while preserving the visualization, parallel execution, and live interaction Cezar already provides. Keep each layer responsible for one concern: GitHub for work tracking and approvals, OpenSpec for durable requirements and decisions, Cezar for execution and conversation, and Docker for isolation.

## Goals

- Pin `@fission-ai/openspec` 2.3.0 and its lockfile resolution.
- Keep Cezar available for live task streams, parallel worktrees, and follow-up questions.
- Disable Cezar managers, automations, and multi-project registration in each repository container.
- Initialize and verify OpenSpec integrations for Kimi, Codex, and Claude in the smoke checkout.
- Document a short parallel-execution and live-decision example.
- Preserve provider logins, existing project customizations, and the existing update command.

## Non-goals

- No new `./ai-council spec|apply|verify` commands.
- No custom Cezar workflow graphs or replacement orchestration server.
- No migration away from the Cezar UI.
- No expanded OpenSpec profile, managers, schedulers, webhooks, or multi-project cockpit.
- No automatic merging or production product implementation in this pilot.

## Constraints

- OpenSpec 2.3.0 requires Node 22.20+; the container currently provides 22.23.5.
- Preserve `DO_NOT_TRACK=1`, which disables OpenSpec and other telemetry.
- Do not modify `.github/workflows/`, `.ai/scripts/`, or `.ai/council/project.json`.
- Do not commit generated smoke credentials, launch keys, runtime state, or worktrees.
- Keep the default OpenSpec `core` profile and one focused change per branch.

## Approaches

1. **Native CLI only.** Rejected for this request because it does not provide unified live visualization and parallel task interaction.
2. **OpenSpec plus narrowly configured Cezar (selected).** Supplies the requested UI and interaction without adopting unrelated Cezar features.
3. **Full Cezar/OpenSpec orchestration.** Rejected as unnecessary complexity for the pilot.

## Design

Add `@fission-ai/openspec` 2.3.0 to `infra/ai-council/cli-packages/package.json` and regenerate `package-lock.json` without running package scripts on the host. Add `CEZ_SINGLE_PROJECT=1`, `CEZ_AUTOMATIONS=0`, and `CEZ_MANAGERS=0` to the existing Compose environment; retain the other isolation and telemetry settings.

Document initialization with `openspec init --tools kimi,codex,claude --scope project`, strict validation, focused changes, human specification approval, and human PR approval. Do not commit generated OpenSpec skills to the central template: each project generates and owns its integrations in `.agents/skills/` and `.claude/skills/`, avoiding a new class of updater-managed generated files.

In the smoke checkout, apply the updated template, rebuild, and run the real initializer. Verify generated Kimi, Codex/shared-agent, and Claude skill/command files. Exercise OpenSpec validation and the healthy cockpit. Use a pair of small Cezar dry-run tasks if needed to verify parallel visibility without consuming provider tokens; live decision interaction is documented for the user to perform in the real task view.

Update README usage guidance with the exact roles, a parallel example, and a live-question example that records significant decisions in OpenSpec.

## Acceptance

- Lockfile dry-run and the full project quality gate pass.
- Docker builds successfully with OpenSpec 2.3.0 and the updated CLIs.
- `openspec --version` reports 2.3.0 in the smoke container.
- `openspec init --tools kimi,codex,claude --scope project` generates the shared-agent/Codex and Claude skill integrations and `openspec validate --all --strict` succeeds.
- Cezar starts with single-project mode, managers off, and automations off, and its health endpoint reports those capabilities.
- The smoke provider home volume remains mounted.
- The PR documents what the user should do and see for parallel execution and live questions.
