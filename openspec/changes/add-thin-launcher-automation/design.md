# Design

## Context

See proposal.md and the launcher-automation delta. CR1 supplies host-synced snapshots and freshness; M3 supplies exact plan approvals/journals; CR2 validates terminal/session/incarnation/worktree records. CAO already provides `cao launch --headless --async` with explicit provider, session, and working directory. The council container mounts only the current repository.

## Goals / Non-Goals

**Goals:** thin `next`, `implement`, and `review` dispatch; fail-closed eligibility and change correlation; isolated Git preparation; verified CAO identity; persistent recovery.

**Non-Goals:** no discovery/architecture/planning reimplementation, browser mutation, automatic GitHub write/merge, unrestricted provider flags, scheduler, or new runtime service.

## Decisions

### Eligibility and exact approval

Load delivery configuration and the local complete snapshot, then derive current freshness using the existing model. Only fresh, configured results are eligible. Select open `todo` leaf items with no open blocked-by dependency, no exclusion, and a valid URL/repository/number. Sort by issue number for deterministic choice.

Load the current plan directly and require current exact human approval. Read the current schema-2 publication journal without `load_journal`, because retry/archival helpers can mutate state and `next` must be read-only. Require journal complete, same repository/revision, and an item identity whose number matches the issue. The active OpenSpec change is the unique non-archived change directory; `--change` disambiguates multiple. No network or runtime write occurs for `next`.

### Host Git preparation

Validate `owner/repository#issue` against both configured and selected identities. Use branches `council/<number>-<change>-implement` and `council/<number>-<change>-review`, with separate paths under `.cao/worktrees/`. Create implementation from the repository's current default commit and review from the implementation worktree's exact `HEAD`. Never commit or modify protected main.

Before reusing a path, verify it is a confined non-symlink worktree on the exact expected branch and at the expected review base. Require `git status --porcelain` empty before provider launch; otherwise preserve the dirty worktree and refuse. If an exact run record already exists for the issue/change/role/worktree, return `already-launched` without creating another terminal. Any failed launch leaves the prepared worktree untouched.

### Container launch and CR2 recording

The host command computes the same path-derived Docker Compose project as `ai-council` and invokes fixed `docker compose ... exec council python3 tools/council_automation.py launch-internal ...` arguments without shell interpolation. The internal command runs in `/workspace` and calls `cao launch --agents kimi|codex --provider kimi_cli|codex --session-name <unique> --working-directory <exact> --headless --async <bounded prompt>`. Do not pass `--auto-approve`, `--yolo`, or arbitrary allowed-tools overrides.

After accepted launch, read the fixed loopback `/sessions/<session>/terminals` list with the existing CAO credential and bounded transport. Read each returned terminal through CR2, require exactly one terminal matching session, provider, and worktree, then call `link_run` with the explicit issue/change/role and current incarnation. This writes only the established non-sensitive record. Missing identity, provider error, or ambiguous terminal results fail without success output.

A process exception after possible CAO creation is an uncertain outcome. Retry with the same explicitly supplied session only after exact-session reconciliation; ordinary retries with an existing exact run return already-launched. Dashboard restart performs no launch and naturally reads the persisted CR2 record.

### CLI, ownership, and acceptance

Add three public command cases to the existing Bash dispatcher and delegate immediately to the Python module. Keep all other launcher commands unchanged. Propagate the module, dispatcher, and focused tests through the existing managed-file mechanism. Update usage/current implementation/roadmap and record provider availability honestly in a newly spawned disposable smoke.

Tests use real temporary Git repositories and fake CAO transport/runner at the external process boundary. They cover eligibility classes, approval/journal mismatches, malformed/ambiguous arguments, dirty worktrees, exact role/worktree identity, provider failures, uncertain responses, repeat launch, restart, and update preservation. No live provider success is claimed without authenticated evidence.

## Risks / Trade-offs

- **Snapshot and journal can change after selection** → revalidate both before every launch; Git/CAO are not transactionally coupled, so failures preserve recoverable worktrees.
- **A CAO process error can hide terminal creation** → report uncertain and reconcile exact session before retry rather than blindly launching again.
- **Host and container paths differ** → host handles Git only; internal launch/record uses `/workspace`, avoiding identity translation errors.
- **Unique focused change is not encoded in M3 journals** → require one active change or explicit `--change`; never guess.
- **Provider initialization may be unavailable** → retain worktree and failure evidence, with no CR2 success record.

## Migration Plan

1. Add read-only selection and strict CLI tests.
2. Add real-Git worktree preparation and recovery tests.
3. Add fake-transport CAO launch/CR2 correlation and dispatcher wiring.
4. Propagate managed files, run full gate/strict OpenSpec/independent review, and perform disposable smoke with honest provider outcome.
5. Roll back by removing additive commands; existing runtimes and worktrees remain untouched.

## Open Questions

None. Authenticated provider availability affects live smoke evidence only.
