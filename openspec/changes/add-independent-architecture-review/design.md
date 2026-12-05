# Design

## Context

See `proposal.md` for motivation and `specs/architecture-review/spec.md` for requirements. The project already has exact artifact hashing, exact CAO run links, confined runtime files, and a vanilla-JavaScript dashboard. M2 must compose those contracts without creating an autonomous orchestrator or an approval shortcut.

## Goals / Non-Goals

**Goals:**

- Add a small versioned review record and explicit command-line state transitions.
- Keep provider evidence, synthesis, escalation, and human resolution separate.
- Make review state useful for a small product without storing raw provider transcripts.
- Reuse existing runtime confinement, exact CAO provenance, and non-destructive updates.

**Non-Goals:**

- No autonomous CAO launch, background scheduler, GitHub writes, PR merge, or target-product implementation.
- No inferred consensus, role, completion, or approval.
- No new frontend/backend framework, database, or agent-reporting endpoint.

## Decisions

### Versioned review record

Store each review round as `.ai/council/runtime/reviews/<reviewId>.json`. `reviewId` is the SHA-256 digest of canonical blueprint path, exact content hash, and round number. The record contains:

- `schema`, `reviewId`, `artifact`, `artifactHash`, `round`, `createdAt`, `updatedAt`.
- `reviewers`: Claude Code and Codex entries with provider, runId, status, and structured findings.
- `synthesis`: provider/runId/status plus agreement, disagreement, and unresolved finding lists.
- `escalation`: required flag, reason, and status.
- `resolution`: optional human approver, decision, rationale, and timestamp.

Findings contain `severity`, `evidence`, and `location`, with bounded strings and collection sizes. Raw prompts, terminal output, follow-up text, and provider transcripts are excluded by an exact-field allowlist. Runtime writes use 0700 directories, 0600 files, symlink refusal, and same-directory atomic replacement.

Alternatives considered:

- **One mutable review per blueprint path:** rejected because changed content would destroy revision evidence.
- **Terminal output parsed as findings:** rejected because unvalidated text is not structured evidence.
- **Direct dashboard review writes:** rejected in M2; explicit CLI transitions provide a smaller, testable authority boundary.

### Explicit council commands

Add `tools/council_review.py` with these transitions:

- `start --artifact <path>`: hash the confined artifact and create pending Claude Code/Codex entries for the next allowed round. Existing current round remains unchanged unless a complete retry is intentionally selected; a third round is refused.
- `assign --review <id> --provider <claude_code|codex> --run <runId>`: read the CR2 run record, require an exact provider match and repository-confined worktree, and mark that reviewer running.
- `record --review <id> --provider <provider> --findings <json-file>`: require the assigned/running exact run and current artifact hash; parse structured findings and mark complete. Missing/malformed findings fail without partial writes.
- `synthesize --review <id> --run <kimi-runId> --findings <json-file>`: require complete current Claude/Codex reviews, a valid Kimi CR2 run link, and a structured synthesis JSON file. Copy bounded agreement/disagreement/unresolved finding references without deleting minority findings; require every reviewer finding to be referenced exactly once. Any stale/missing/failed reviewer leaves synthesis incomplete and escalated.
- `resolve --review <id> --decision <approved|changes-required|rejected> --approver <human> --rationale <text>`: record human-owned resolution for the exact review revision without modifying provider evidence.

Every command validates before writing and prints only the review ID and resulting aggregate state. A per-review interprocess lock serializes the full load/validate/write transition. Assignment is possible only from pending (with same-run running assignment as a no-op), and `record` revalidates both exact runs and separate worktrees. Each round accepts one terminal synthesis; terminal reviewer evidence, synthesis, and existing human resolution cannot be replaced in place. Resolution requires the current artifact and an identified human. No command launches a provider or contacts GitHub.

### Confined reads and Review view

Add `GET /api/reviews`, which reads only validated runtime review records with per-file, count, aggregate, and response bounds. It never writes, launches, calls GitHub, or serves artifact content. Invalid records produce bounded diagnostics without hiding valid unrelated reviews.

Add native **Review** navigation after Agents while preserving Workflow as default. The view groups reviews by current revision/round and shows reviewer status, structured findings, synthesis state, disagreement, escalation, and human resolution. All provider-supplied strings render as text. There are no arbitrary finding links or auto-approval controls. Review polling is independent of Workflow, CAO, Agents, and delivery state.

### Provider and revision semantics

Provider status is explicit and never inferred from CAO terminal completion. `record` validates findings and exact run provenance. The artifact hash is recomputed at each state transition; changed content makes the review stale for the new revision and does not rewrite the old record.

Kimi synthesis is a separate structured record, not a substitute reviewer vote. Material disagreement always requires escalation. A human decision is recorded separately and cannot be manufactured by provider status.

### Ownership and propagation

Template-managed files are the review utility, dashboard files, and focused tests. Review records, run records, workflow state, delivery configuration/snapshots, product/architecture documents, and dirty worktrees remain project-owned. Extend `tools/adopt.py` and adoption tests accordingly.

## Risks / Trade-offs

- **Manual provider orchestration is slower** → acceptable for M2; later milestones may automate only these explicit transitions after their own approval gates.
- **Structured findings require provider output conversion** → malformed conversion fails closed; do not parse prose heuristically.
- **Provider availability varies** → expose missing/failed reviewers and keep synthesis incomplete.
- **Runtime records are agent-editable** → validate exact fields and hashes and never use them as approval authority.
- **Review metadata may reveal design details** → restrictive modes, bounded reads, and no raw transcript retention.

## Migration Plan

1. Add the review utility, validation, runtime tests, and confined endpoint additively.
2. Add the Review view without changing existing navigation defaults or follow-up behavior.
3. Propagate template-owned files and verify project-owned history survives.
4. Run a disposable exact-revision Claude/Codex/Kimi council smoke, real-browser checks, strict OpenSpec, full quality gate, and independent review.
5. Roll back by removing the additive utility/routes/views; existing review records remain untouched unless explicitly purged.

## Open Questions

None. Provider availability affects the smoke evidence but does not change the schema or fail-closed requirements.
