# Proposal

## Why

M1–M4 prove the workflow and a real product slice, but moving from an approved published backlog to implementation and review still requires manual worktree, provider, and run-correlation steps. M5 should automate only those thin transitions while preserving existing authority and fail-closed evidence.

## What Changes

- Add `./ai-council next` to select an open, unblocked, leaf issue from a complete fresh CR1 snapshot and match it to a complete M3 publication journal and one focused OpenSpec change.
- Add `./ai-council implement ISSUE` and `./ai-council review ISSUE` with strict owner/repository#issue validation, role separation, and explicit change disambiguation when needed.
- Create or validate task-specific Git worktrees/branches without modifying dirty work, then reuse CAO's fixed provider launch interface with bounded prompts and no unrestricted tool flags.
- Write the existing CR2 exact-run record only after confirming terminal, session, incarnation, provider, repository, role, and worktree identity; provider or identity failure never reports success.
- Preserve worktrees, journals, and run records across retry/restart/update, and distinguish unlaunched, launched, uncertain, and unavailable outcomes.
- Add deterministic selection/launch/recovery/CLI tests and a disposable smoke; do not add a browser launch form, automatic PR merge, scheduler, or second orchestrator.

## Capabilities

### New Capabilities

- `launcher-automation`: eligible issue selection, approved worktree preparation, role-specific provider launch, exact-run correlation, and honest recovery through thin existing-tool commands.

### Modified Capabilities

None.

## Impact

Adds `tools/council_automation.py`, focused tests, and small `ai-council` command dispatch/documentation changes. Reuses CR1 local snapshots, M3 publication journals, Git, CAO, and CR2 run records. No GitHub mutation, new credential, provider bypass, external dependency, Docker security change, or CI workflow change.
