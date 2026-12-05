# Design

## Context

See `proposal.md` and the dependency-planning delta. The existing dashboard already has loopback Host/Origin checks, an independent action token, atomic confined runtime writes, per-view polling, and native accessible controls. This increment adds deliberately small local mutations for M3 preview without adding publication authority or becoming a second long-term project-management system.

## Goals / Non-Goals

**Goals:**

- Provide a useful local backlog editor and deterministic publication preview.
- Preserve exact-revision, dependency, security, and human-approval boundaries.
- Keep operator drafts safe during polling, conflicts, and failed writes.
- Reuse existing browser/server conventions and updater ownership rules.

**Non-Goals:**

- No GitHub API writes, credential changes, agent launch, database, framework, or product implementation.
- No automatic approval, background scheduler, remote synchronization, or claim that local state is GitHub authority.
- No general-purpose analytics, time tracking, or replacement for GitHub after publication.

## Decisions

### Project-owned plan and exact revisions

Store `.ai/council/runtime/planning.json` with schema, items, createdAt/updatedAt, and optional approval. Items contain exactly `key`, `title`, `description`, `kind` (`epic`, `feature`, `task`), `priority` (`low`, `medium`, `high`, `urgent`), `parent`, and `dependsOn`. Approval contains `approver`, `decision`, `revision`, and `decidedAt`.

The current revision is SHA-256 of canonical JSON item content. Approval is retained with its original revision and projected as stale after edits. Writes use a process-shared plan lock, 0700 directories, 0600 files, symlink refusal, and same-directory atomic replacement. Unknown fields, malformed JSON, excessive sizes, invalid references, and cycles fail before replacement.

Alternatives considered:

- **Browser-only storage:** rejected because restart/reload persistence and reviewed server validation are required.
- **GitHub as an immediate draft store:** rejected because publication requires a separate write credential and explicit preview approval.
- **Full project-management data model:** rejected; the preview needs only the fields and relationships M3 publishes.

### Guarded routes

Add:

- `GET /api/plan` for the bounded current plan and derived approval state.
- `POST /api/plan/items` for creation.
- `PATCH /api/plan/items/<key>` for editing.
- `DELETE /api/plan/items/<key>` for deletion.
- `POST /api/plan/approve` for exact-current human approval.
- `GET /api/plan/preview` for deterministic, dependency-ordered operations.

Every mutation requires the existing Host, Origin, and action-token checks plus `baseRevision`. JSON bodies and error lists are bounded. Invalid keys or route suffixes return 404; stale revisions return 409; malformed/invalid content returns 400/422. GET and preview never write or contact GitHub. Mutation responses return the newly validated plan, not provider or credential data.

### Native Plan workspace

Add **Plan** after Workflow and before Progress; keep Workflow default and Review after Agents. The view contains a visible create form, plan revision/approval summary, editable keyed cards, explicit Save/Delete controls, and a Preview publication section.

Card nodes retain stable keys across polling. Once an input changes, that card is marked dirty and polling does not overwrite it; a stale response announces the conflict. Missing dirty cards remain visible after remote deletion until deliberate reset. Draft generations preserve edits made while a save/create response is pending, and mutation sequencing aborts or ignores older reads. Failed saves preserve input. Delete requires a second explicit confirmation click. All text uses `textContent`; dependency and parent values are plain keys, never arbitrary links. Preview operations render as inert text.

### Publication boundary

Preview validates the current plan and returns `create-issue` operations in topological dependency order followed by `set-parent` and `set-blocked-by` operations. It includes the exact revision and approval state but does not require approval to inspect. There is no publish route in this increment. A later publication change must require an approved current revision, separately provisioned write credential, duplicate detection, idempotency, and remote-conflict handling.

### Ownership and verification

Add the planning utility, browser module, and focused tests to the updater managed paths. Plan/runtime state remains unlisted and preserved. Reuse committed real-Chrome coverage and exercise a live create/edit/cycle-refusal/approve/edit-stale/delete/preview workflow with no GitHub token.

## Risks / Trade-offs

- **Local drafts can diverge from GitHub** → the UI labels them local previews; later publication must reconcile remote content.
- **A human name is not authenticated identity** → consistent with existing local approval labels; no publication authority is granted.
- **Polling can conflict with editing** → dirty-card suppression, base revisions, and visible conflict states protect input.
- **Runtime files are agent-editable** → exact schemas, bounds, locks, and atomic writes provide integrity but not tamper-proof authentication.

## Migration Plan

1. Add the model/routes/UI additively and preserve all existing views.
2. Propagate managed files while leaving runtime plans and dirty worktrees untouched.
3. Verify the live workflow, full quality gate, strict OpenSpec, and independent review.
4. Roll back by removing the additive routes/UI; preserve existing planning.json unless explicitly purged.

## Open Questions

None. GitHub publication is a later credential-gated change, not an unresolved part of this preview increment.
