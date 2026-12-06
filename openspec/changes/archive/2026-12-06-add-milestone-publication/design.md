# Design

## Context

See proposal.md and both delta specs. The existing plan stores schema 1 work items and hashes their complete content for approval. The host publisher reconciles issues by hidden stable keys and journals accepted issue, relationship, and project operations. No milestone model exists. Existing plans, approvals, journals, and dirty worktrees are project-owned.

## Goals / Non-Goals

**Goals:** one exact-revision plan containing milestones and assignments; additive guarded UI/API editing; deterministic fixed-route publication; backward-compatible reads with explicit reapproval; idempotent recovery.

**Non-Goals:** no browser GitHub writes, milestone deletion/closure, automatic retry scheduler, new credential, external service, frontend framework, or live-write success claim. M4 product implementation remains separate.

## Decisions

### Integrated plan model and migration

Extend schema 1 with a bounded `milestones` collection and nullable-equivalent empty-string item `milestone` key. A milestone contains `key`, `title`, `description`, `dueOn` (`YYYY-MM-DD` or empty), and `state: open`. Keep stable keys in the existing `NAME-001` format. Revision hashes the complete canonical items-plus-milestones content, not timestamps or approval.

On load, normalize missing milestone collection and item fields to empty values in memory before validation. This preserves all work-item content but produces the new complete-content revision; an approval for the old hash is stale. The next mutation persists normalized data atomically. Reject duplicate keys, invalid calendar dates, unknown references, and assigned-milestone deletion before writing.

The alternative separate milestone file was rejected because approval and publication would need cross-file atomic snapshots. Keeping the existing schema number with explicit default migration avoids invalidating unrelated structural data while still invalidating exact content approval.

### Guarded API and Plan workspace

Reuse the existing planning lock, loopback/origin/action-token checks, exact JSON field checks, and conflict responses. Add fixed `/api/plan/milestones` and `/api/plan/milestones/<key>` routes alongside item routes. All creates, edits, deletes, and assignments require `baseRevision`.

Extend the native `planning.js` workspace with a compact milestone editor/list and milestone select on each item editor. Preserve dirty forms during polling, announce remote changes, and use textual status plus native keyboard-focusable controls. Preview operations are `create-milestone`, `create-issue`, `set-parent`, and `set-blocked-by`; issue operations carry the stable milestone key for display but no credentials or remote identity.

### Fixed remote protocol

Read all milestones with `GET /repos/{owner}/{repo}/milestones?state=all&per_page=100&page=<n>` under the existing page/response bounds. Store the hidden stable marker in the milestone description. Create with `POST /repos/{owner}/{repo}/milestones`; update only an unchanged previously accepted record with `PATCH /repos/{owner}/{repo}/milestones/<number>`. Convert a local calendar date to midnight UTC for GitHub `due_on`; normalize responses back to the calendar date for comparison.

Create and approved update issue payloads include the reconciled integer `milestone` number, using JSON null to remove a previously accepted assignment. Validate the returned title, body, open state, and milestone number before journaling. Do not mutate any issue until every planned milestone has reconciled successfully. Do not delete or close remote milestones when a local milestone disappears.

### Journal and conflict semantics

Advance new journals to schema 2 with a `milestones` identity map and nullable `milestoneNumber` on each issue identity. Accept schema 1 history by normalizing absent milestone data to empty/null; preserve existing issue content hashes so prior accepted text remains comparable. Record `milestone:<key>` only after a validated remote response and `create:<key>` only after the complete issue including assignment is validated.

An exact current milestone/issue satisfies retry. A later approved revision may update only when remote title/description/body/state and the previous assignment match the prior accepted identity. Any unexpected remote edit, closure, duplicate key, or identity change conflicts. Lost mutation responses remain uncertain; retry rereads milestones and issues before deciding what remains. Existing issue PATCH compare-and-swap limitations remain disclosed.

### Ownership and acceptance

Propagate only managed planning, publisher, UI, and focused test files. Never touch existing runtime plans, approvals, journals, tokens, or worktrees during update. Use fake transport for deterministic acceptance and real Chrome for milestone UI; no live write is claimed without separately provisioned credentials and an authorized disposable target.

## Risks / Trade-offs

- **Normalizing an old plan changes its hash** → approval becomes visibly stale and requires human reapproval; no silent publication.
- **GitHub uses timestamps for milestone due dates** → accept only exact normalized calendar-date equivalence and reject malformed responses.
- **A lost create can leave an unjournaled remote record** → stable-key reread reconciles exact records before any new create.
- **Milestone and issue APIs can fail at different points** → journal each accepted identity, keep status uncertain/incomplete, and perform no dependent relationship early.
- **Remote edits can race non-atomic PATCH** → reread immediately before update and retain the documented residual race rather than claiming atomic remote compare-and-swap.

## Migration Plan

1. Add normalized model reads and revision-safe milestone mutations with compatibility tests.
2. Add guarded routes and native Plan controls, then extend no-write previews.
3. Add schema 2 journals and fixed milestone reconciliation/publication with schema 1 history tests.
4. Propagate managed files, run full quality gate, strict OpenSpec, real-browser smoke, and independent review.
5. Roll back code additively if necessary; project-owned normalized plans and journals are preserved and never destructively migrated by the updater.

## Open Questions

None. Live-write availability affects optional smoke evidence only.
