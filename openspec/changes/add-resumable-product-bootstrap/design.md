# Design

## Context

See proposal.md and the product-bootstrap delta. M1/M2/M3 and CR2 already validate artifacts, exact runs, reviews, synthesis, and plans. CAO provides built-in `developer`/`reviewer` profiles and headless launch. The manual exercise proved that custom profile names fail, new shells need explicit CAO credentials, interactive tmux output is unsuitable for automation, Codex structured results work, and Kimi stages should write files.

## Goals / Non-Goals

**Goals:** one resumable command for inception through synthesis and approved-architecture planning; automatic worktree/run/review bookkeeping; bounded observable status; real-provider validation.

**Non-Goals:** no unattended approval/publication/merge, browser credential exposure, background scheduler, arbitrary provider/profile/prompt arguments, raw transcript persistence, or replacement of M2/M3 validators.

## Decisions

### Entry point and stage machine

`./ai-council bootstrap --name <name> --description <text>` delegates to the existing path-scoped Compose container. `./ai-council bootstrap --resume` reloads project-owned state. `./ai-council bootstrap approve --review <id> --rationale <text>` records an identified-human exact review resolution before planning. `status` is read-only.

Stages are `discovery`, `architecture`, `review`, `synthesis`, `awaiting-approval`, `planning`, and `complete`. A schema-1 runtime document stores name, bounded description, current stage/status, artifact hashes, review ID, exact sessions/run IDs, timestamps, and bounded error categories. It contains no prompts, raw replies, credentials, or token paths. An interprocess lock permits one runner per repository.

For an existing project such as Post-it Wall, resume inspects current workflow/review/artifact hashes and enters only the oldest unresolved valid stage. Existing human edits or mismatched hashes conflict rather than being overwritten.

### Provider adapter

Use only fixed mappings: Kimi `developer`/`kimi_cli`, Claude `reviewer`/`claude_code`, Codex `reviewer`/`codex`. Launch with `cao launch --headless --async --auto-approve` and exact session/worktree arguments. CAO's flag skips its own launch confirmation only; never pass `--yolo` or arbitrary tool overrides.

Read the exact session terminal through loopback CAO and poll bounded status/output generation until a terminal result or timeout. Kimi prompts require confined JSON/artifact files and are validated after completion. Claude/Codex use `cao agent result --json`; transcript extraction is a bounded fallback for provider output-rendering limitations. Reuse M2 finding/synthesis validators before recording anything. Only sanitized status/result metadata enters bootstrap state.

A launch exception after possible session creation is uncertain. Retry reconciles the persisted session before creating another provider. Terminal identity, incarnation, provider, and worktree are matched before CR2 linking.

A timeout or output-read failure is not proof that a provider stopped. Ordinary resume therefore keeps the exact session and never replaces a processing terminal. If the operator explicitly runs `resume --reconcile` after a failed/uncertain synthesis command has ended, the runner validates CAO's structured `session list --json` and refuses unless the recorded session is absent. It also refuses resolved/complete reviews and existing synthesis output. Only then does it persist a fresh unique synthesis session before launch, preserving completed artifacts, reviews, and historical runs; an uncertain replacement launch subsequently uses ordinary exact-session resume. Because CAO can expose `completed` before Kimi's file write becomes visible, a replacement's no-valid-JSON failure may leave late output. Ordinary resume adopts that file without resending only for the recovery-session prefix and exact error, after matching the exact completed/idle terminal, provider, worktree, and incarnation; all other sessions retain normal resume behavior.

### Git and exact review correlation

Create separate confined worktrees for Claude, Codex, and Kimi synthesis from the same committed architecture baseline. New bootstrap work occurs on a task branch/worktree, never directly on protected main. Local baseline commits contain only generated product/architecture/workflow artifacts and are never pushed automatically. Existing committed Post-it Wall artifacts are reused.

Augment CAO terminal reads with the launch-time exact worktree, call CR2 `link_run`, then M2 `assign_reviewer`/`record_reviewer`. Synthesis uses a separate exact Kimi reviewer run. No browser route receives provider tokens or launches a provider in this increment.

### Approval and planning

Synthesis does not rewrite the blueprint or resolve findings. The runner records it and pauses. Human `approve` binds the exact review/artifact hash and rationale through M2 resolution and workflow G2. A changes-required decision leaves planning locked; the operator may revise and resume a supported review round.

For approved architecture, Kimi generates bounded OpenSpec artifacts and plan-item JSON. The runner validates strict OpenSpec and inserts items/milestones through M3's locked model with exact base revisions. It does not approve the resulting plan or call GitHub. Failures leave prior valid plan bytes intact.

### Dashboard and ownership

Add bounded `GET /api/bootstrap` reading only project-owned status. Extend the existing Workflow view with a compact stage/status/approval card and textual diagnostics; no provider prompt or raw output is rendered. Polling remains independent and read-only.

Propagate the runner, launcher dispatch, dashboard assets, and focused tests through the managed updater. Preserve all project-owned artifacts, runtime state, credentials, and dirty worktrees.

## Risks / Trade-offs

- **Provider CLIs differ in result rendering** → file contracts for Kimi, structured result plus bounded transcript fallback for reviewers, then schema validation.
- **Headless launch can succeed while output polling fails** → persist exact session and uncertain status; reconcile before retry.
- **Automated synthesis may preserve serious findings** → pause for explicit human resolution; never equate completion with approval.
- **Generated plan content may be invalid** → validate before locked insertion and preserve existing plan state on failure.
- **Long provider runs block the invoking command** → resumable foreground execution with bounded timeouts and dashboard status; a scheduler is separate future scope.

## Migration Plan

1. Add bounded state/provider adapters and deterministic resume/failure tests.
2. Add automated Git/CR2/M2 review and synthesis orchestration.
3. Add approval-gated planning, launcher dispatch, and read-only dashboard status.
4. Propagate managed files, run full gate/strict OpenSpec/independent review, and validate against the current Post-it Wall awaiting-synthesis state.
5. Roll back code additively; generated artifacts and review evidence remain project-owned.

## Open Questions

None. Provider availability and human approval remain explicit runtime gates.
