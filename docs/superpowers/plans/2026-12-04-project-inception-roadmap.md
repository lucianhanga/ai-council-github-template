# Project Inception and Observable Delivery — Phased Implementation Plan

> Status: M1 is implemented in PR #26 and awaits human integration. The companion delivery-control-room CR1–CR4 increments are proposed for human review in `docs/superpowers/specs/2026-12-04-delivery-control-room-design.md`. No companion implementation is authorized yet.

## 1. Objective and constraints

Turn a high-level product idea into an approved vision, architecture, dependency-aware backlog, and executable walking skeleton, then deliver features incrementally. Reuse the current GitHub + OpenSpec + CAO + Docker system and thin dashboard. Do not create another orchestration platform, project-management system, database, or frontend framework.

Mandatory constraints:

- Human approval applies to an exact artifact revision or content hash.
- No automatic GitHub publication, direct protected-main writes, or automatic merge.
- Preserve project-owned documents, runtime data, credentials, and every dirty worktree.
- Each milestone must produce a usable result and evidence before the next milestone.
- Use the current `quality-gate`, strict OpenSpec validation, and independent review where warranted.
- No dependency installation or implementation is included in this planning step.

## 2. Current-state reconciliation

The original PDF identified the baseline: protected GitHub workflow, OpenSpec 2.3.0, CAO 2.5.5, Docker isolation, a thin dashboard, and the manifest-based updater. The M1 branch now has 62 passing tests and the provider-qualified Kimi model `kimi-code/k3.1-pro`. The delivery-control-room companion adds a parallel CR1–CR4 roadmap without replacing M1–M5.

M1 now supplies the complete workflow read model, inception roles/templates, exact-revision approvals, and confined visualization on its implementation branch. Remaining gaps after M1 integration:

- The thin dashboard has no agent-launch form or stable issue ↔ OpenSpec change ↔ CAO run correlation.
- No dependency-aware backlog publication preview or reusable walking-skeleton implementation exists.
- GitHub Projects has no read-only mirror, freshness model, delivery history, or delivery/agent analytics.
- CAO provider capabilities differ; output, waiting, follow-up, and recovery semantics require pinned verification rather than assumptions.
- The dashboard must not infer approval from artifact presence or successful agent completion.

## 3. Design: one versioned workflow read model

Add a small, project-owned workflow manifest, `.ai/council/workflow.json`, validated by `.ai/council/workflow.schema.json`.

It is a **read model**, not another source of truth. It stores references and state needed for visualization, while canonical content remains in GitHub, OpenSpec, CAO, tests, and Git.

Proposed top-level shape:

```json
{
  "schema": 1,
  "project": {
    "name": "example",
    "issue": null,
    "change": "bootstrap-walking-skeleton"
  },
  "stages": [
    {
      "id": "D1",
      "kind": "discovery",
      "status": "in-progress",
      "owner": "kimi",
      "artifacts": ["docs/product/vision.md"],
      "revision": "<commit-or-content-hash>",
      "session": "<cao-session-id>"
    }
  ],
  "handoffs": [
    {
      "from": "D1",
      "to": "D2",
      "artifact": "docs/product/vision.md",
      "revision": "<hash>",
      "reason": "Approved product intent"
    }
  ],
  "gates": [
    {
      "id": "G1",
      "kind": "decision",
      "status": "pending",
      "artifact": "docs/product/vision.md",
      "revision": "<hash>",
      "decision": null,
      "approver": null,
      "decidedAt": null
    }
  ],
  "checks": [
    {
      "id": "quality-gate",
      "status": "not-run",
      "command": "bash .ai/scripts/quality-gate.sh",
      "revision": "<hash>",
      "evidence": null
    }
  ]
}
```

Validation must reject unknown stages/gates, invalid status transitions, missing artifact paths, self-links, dependency cycles, and approvals whose revision no longer matches the referenced artifact. The dashboard reads this file through a confined API; it never serves arbitrary repository files.

## 4. Visualization and user experience

The dashboard becomes a complete workflow view rather than only an implementation list:

```text
Intake → Discovery → Architecture → Planning → Skeleton → Delivery → Evolution
           |              |              |
           G1             G2             G3
           |              |              |
        handoff        reviewers       publication
           |              |              |
           +--------- implementation terminals ---------+
           |                                            |
           G4 focused-change approval                 G5 PR decision
           |                                            |
           +------- OpenSpec/tests/GitHub quality gates -------+
```

Each stage/node can expose:

- Current status and owner.
- Artifact path and exact revision.
- CAO session/terminal and current text output.
- Handoff source, destination, reason, and revision.
- Gate status, approver, decision, and timestamp.
- Quality-check command, result, revision, and evidence link.
- Reviewer findings and unresolved disagreements.
- Blocked/stale/failed reasons rather than a generic spinner.

Use the existing native disclosure UI, text-only output, responsive cards, accessible labels, and protected follow-up form. The dashboard remains informational; it must not fabricate approval or workflow state. A later launch form can submit a session request, but creating one is not silently implied by the current dashboard.

## 5. Usable product increments

### M1 — Manual inception and complete workflow visualization

**Usable outcome:** a human can take a small product brief through discovery and architecture approval and see every stage, agent, handoff, decision gate, and quality check in the dashboard. No GitHub writes or application implementation are required for this increment.

Template-managed additions:

```text
.ai/council/roles/discovery.md
.ai/council/roles/architect.md
.ai/council/roles/reviewer.md
.ai/council/roles/planner.md
.ai/council/workflows/inception.md
.ai/council/workflows/architecture-review.md
.ai/council/workflow.schema.json
.ai/council/templates/product/vision.md
.ai/council/templates/product/story-map.md
.ai/council/templates/architecture/blueprint.md
.ai/council/templates/architecture/quality-attributes.md
.ai/council/templates/architecture/risks.md
.ai/council/templates/architecture/decision.md
tools/council_workflow.py
tools/council_dashboard.py
tools/dashboard/index.html
tools/dashboard/app.js
tools/dashboard/style.css
tests/test_dashboard.py
tests/test_workflow.py
```

Project-owned generated artifacts:

```text
docs/product/vision.md
docs/product/story-map.md
docs/architecture/blueprint.md
docs/architecture/quality-attributes.md
docs/architecture/risks.md
docs/architecture/decisions/
docs/architecture/diagrams/
.ai/council/workflow.json
openspec/changes/<focused-change>/
```

`tools/council_workflow.py` should provide small utility actions to validate the manifest, record a gate decision, record a handoff, and record a quality result. It is not a new orchestrator and does not start agents. Gate decisions include gate ID, artifact, exact revision/hash, decision, approver, and timestamp. Changing the artifact after approval marks the approval stale and blocks dependent transitions.

Manual acceptance scenario: use a disposable repository for a small personal document manager. Produce a vision and architecture for an upload/retrieve MVP, explicitly defer AI search, and show the complete current workflow in the browser. No application code is required for M1.

### M2 — Independent architecture council and review visualization

**Usable outcome:** Claude and Codex independently review the exact M1 blueprint revision; Kimi synthesizes findings; the human resolves material disagreement and sees the result.

Implement structured review records, independent provider sessions/worktrees, synthesis, and dashboard findings. Test conflicting findings, unavailable reviewer, incomplete result, changed artifact revision, two-round limit, and explicit human escalation. Provider failure is never approval.

### M3 — Dependency-aware GitHub planning and approved publication

**Usable outcome:** convert the approved blueprint into a valid backlog preview and, only after explicit approval of that preview revision, create/update GitHub milestones, epics, and feature issues without duplicates.

Implement stable keys, native parent/sub-issue and blocked-by relationships, dependency-cycle detection, and preview revisions. Test cycles, missing keys, no-write dry run, stale approval, duplicate retry, interrupted publication, and human-edited remote content. GitHub remains authoritative after publication. Publish fields and relationships compatible with CR1, reuse CR1's read client for duplicate detection when available, and use a separate explicitly gated write credential; the read-only credential never gains mutation rights.

### M4 — Walking skeleton for a real product

**Usable outcome:** one working document upload/retrieve slice in a disposable repository, with no AI search yet. It exercises UI, application logic, persistence, tests, Docker, and the existing quality gate.

Use `openspec/changes/bootstrap-walking-skeleton/`, strict OpenSpec validation, independent review, and human PR approval. The dashboard shows focused-change approval, implementation, local quality checks, GitHub CI, PR decision, and archive evidence.

### M5 — Thin automation and recovery

**Usable outcome:** the operator can discover, architect, plan, publish an approved plan, select an eligible issue, implement it, and review it through thin launcher commands with explicit correlation and fail-closed approvals.

Candidate commands, subject to validation:

```text
./ai-council discover
./ai-council architect
./ai-council plan
./ai-council publish-plan
./ai-council next
./ai-council implement ISSUE
./ai-council review ISSUE
```

Test argument handling, missing/blocked issue, stale approval, provider failure, restart/recovery, updater safety, and no dirty-worktree loss. Write the CR2 run record at launch, including repository and terminal/session/incarnation identity, and optionally set CAO metadata/group/idempotency keys without treating agent-writable metadata as authoritative. Add a launch form only when its API and permissions are tested. Do not build all commands before M1–M4 prove the workflow.

## 5A. Companion delivery control room

The companion specification proposes Progress, Backlog, Agents, and Statistics. The integrated design preserves **Workflow** as the default view and renames companion increments CR1–CR4 to avoid collision with workflow stage IDs D0–D6. See `docs/superpowers/specs/2026-12-04-delivery-control-room-design.md` and the detailed `docs/superpowers/plans/2026-12-04-delivery-control-room-cr1.md`.

| Increment | Usable outcome | Dependency rule |
|---|---|---|
| CR1 — Read-only mirror | Host-synchronized GitHub Project v2 progress basics, sprint/unscheduled context, compact backlog, native links, and freshness/errors | After M1; independent of M3 publication and M5 automation. GET has no GitHub side effects. |
| CR2 — Safe agent workspaces | Explicit run records, past-work metadata, and exact-run question/guidance/answer states | Requires TD-1–TD-3 first. Defines the manual association contract that M5 later automates. |
| CR3 — Sprint history | Bounded observations, count-mode burndown/burn-up, velocity, and scope/reopen changes | Requires CR1 complete snapshots; points require an explicit estimate field. Does not require M3/M5. |
| CR4 — Statistics | Current role/provider counts, observed parallelism history, run health, and supported delivery metrics | Requires CR2 and CR3; outages are gaps, not zero. |
| E2E acceptance | Recovery, security, accessibility, updater, retention, and documented limitations | After M1–M5 and CR1–CR4; hardening is also required in every increment. |

The live AI Council Development project currently has no Iteration, Priority, or Estimate fields. CR1 shows unscheduled issue-count work rather than fabricating a sprint or points. Host-run sync keeps the classic read credential outside the agent container by default; dashboard GET reads only the local complete snapshot. Historical charts require complete observations, and failed collection is a gap, never zero.

Verified CAO follow-up safety/token/logging issues and inaccurate output-state assumptions are tracked as #27–#31 under epic #5, not hidden inside companion feature scope. CR2 (#34) has native blocked-by links to #15 and #27–#29.

## 6. M1 implementation record

1. Create one focused OpenSpec change for the approved M1 increment.
2. Validate its proposal, specifications, design, and tasks; obtain human specification approval.
3. Implement in a separate branch/worktree with no direct `main` writes.
4. Add schema/validation tests before implementation code.
5. Add dashboard read-model tests, including stale approval, missing artifacts, handoffs, quality checks, and output escaping.
6. Implement the role/workflow templates and workflow utility minimally.
7. Extend the dashboard to render the complete manifest and current CAO terminals.
8. Run the manual personal-document-manager scenario in a disposable repository.
9. Run strict OpenSpec validation, all tests, and independent review.
10. Open a PR for human integration; do not merge automatically.

## 7. Epic and GitHub Project updates

Current state:

1. Epic #5 is exclusively for technical debt and currently links the valid updater and deferred M1 review items.
2. Epic #14, **Project inception and observable delivery**, tracks #15–#19 in project 21.
3. Obsolete Cezar issues #4/#8 have been removed from the active project and epic; redundant #22 is closed.
4. Track work items rather than treating every PR as a separate feature card. Do not duplicate issue content in project cards.
5. Record deferred implementation limitations in epic #5, not in the delivery epics.

Companion planning:

- Epic #32, **Delivery control room**, tracks #33 (CR1), #34 (CR2), #35 (CR3), #36 (CR4), and #37 (E2E) in project 21 with native blocked-by relationships. Implementation remains subject to focused OpenSpec and human approval.
- CR1 must not add mandatory Iteration, Estimate, or other fields to the existing project. Configuration uses explicit live field IDs and reports missing mappings.
- Do not add stage/gate/session/quality fields to GitHub merely to mirror local workflow state; the existing read model and canonical links own those values.

## 8. Acceptance for the whole roadmap

- Every milestone delivers a usable result and reviewed evidence.
- All approvals bind to exact artifact revisions and stale approvals fail closed.
- All agents, handoffs, decision gates, and quality gates are visible without becoming new sources of truth.
- No unauthorized GitHub writes, secret exposure, or dirty-worktree loss.
- Updater preserves project-owned product, architecture, and workflow documents.
- The system remains simple enough to use without understanding CAO or OpenSpec internals.
- Human controls specification approval, GitHub publication, and PR integration.

## 9. Recommended starting point

Complete human review and integration of **M1 (PR #26)** first. After integration, **M2** and companion **CR1** are independent candidates: M2 deepens architecture review, while CR1 provides a host-synchronized read-only project/backlog mirror. Sequence their dashboard PRs because both touch shared files. Schedule the verified CAO safety/privacy fixes under epic #5, with TD-1 recommended first and TD-1–TD-3 mandatory before CR2. Do not start implementation until the relevant focused OpenSpec change is reviewed and approved.
