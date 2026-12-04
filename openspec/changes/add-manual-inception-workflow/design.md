# Design

## Context

See `proposal.md` for motivation. The current dashboard visualizes CAO implementation terminals but has no shared model for inception stages, handoffs, exact-revision approvals, or quality checks. The implementation must reuse the current Python-standard-library server, vanilla JavaScript, OpenSpec, CAO, Docker, and manifest updater.

## Goals / Non-Goals

**Goals:**

- Make M1 useful without GitHub writes or target-product implementation.
- Introduce a small versioned workflow read model for visualization.
- Preserve existing dashboard security and interaction behavior.
- Validate exact-revision approvals and invalid workflow references.
- Keep generated product and architecture content project-owned.

**Non-Goals:**

- No agent launch form or autonomous launcher commands.
- No GitHub backlog publication, workflow engine, database, frontend framework, or Cezar compatibility.
- No inference of approval, OpenSpec/CAO association, or complete output history.
- No M2–M5 implementation in this change.

## Decisions

### Versioned workflow read model

Use `.ai/council/workflow.json`, validated by `.ai/council/workflow.schema.json` using JSON Schema 2020-12 and explicit semantic checks in `tools/council_workflow.py`.

The manifest stores stage, handoff, gate, and quality-check references, exact revisions, and current status. Canonical content stays in GitHub, OpenSpec, CAO, tests, and Git. This avoids a new orchestration platform and gives the dashboard one bounded document to read.

Alternatives considered:

- **Infer all workflow state in the browser:** rejected because artifact presence and terminal status cannot prove approval or dependency relationships.
- **Add a database:** rejected as unnecessary operational complexity.
- **Duplicate full artifact content in the manifest:** rejected because it would create a competing source of truth.

### Thin workflow utility

Use `tools/council_workflow.py` for `validate`, `set-stage`, `record-gate`, `handoff`, and `record-check` utility actions. It applies the JSON Schema contract before semantic validation, validates paths, transitions, hashes, and references, and writes the manifest atomically. Manifest and approved-artifact reads are each bounded to 1 MiB. It does not launch agents or publish GitHub changes.

Approval records include gate ID, artifact, exact commit or SHA-256 content hash, decision, approver, and timestamp. `validate` recomputes referenced content hashes and marks changed approvals stale. Handoffs must reference an existing artifact at a matching approved hash. Renewing a gate after an edit rebinds existing handoffs for that artifact to the renewed hash so approval repair cannot deadlock. Utility actions fail closed on invalid input or stale dependencies and leave invalid mutations unwritten.

### Confined dashboard endpoint

Add `GET /api/workflow`, which reads only `.ai/council/workflow.json` from the repository root. It validates the resolved path and returns bounded JSON. Artifact paths remain text references; the server does not serve artifact contents or arbitrary files.

The existing CAO proxy continues to own terminal/session reads and follow-up delivery. No terminal or session deletion route is added.

### Accessible visualization

Extend the current dashboard with native `<details>` nodes for every manifest stage, gate, and check, plus handoff relationships. Use text-only output, visible status/reason text, responsive cards, accessible labels, and the existing protected follow-up form. Preserve node expansion and focus during polling. No new volatile browser API or frontend dependency is needed.

### Ownership and propagation

Template-managed files are role/workflow guidance, document templates, schema, utility, dashboard files, and tests. Generated `docs/product/`, `docs/architecture/`, OpenSpec changes, and `.ai/council/workflow.json` are project-owned. Add only shared files to `tools/adopt.py` managed paths and test fresh adoption plus preservation of customized project documents.

## Risks / Trade-offs

- **Manifest becomes stale after artifact edits** → recompute hashes on validation and show stale state instead of approval.
- **CAO status does not map cleanly to workflow stages** → keep the manifest explicit and never infer stage or approval from terminal status.
- **Manual utility updates are forgotten** → make validation and missing/stale state visible; automate only in a later increment.
- **Dashboard exposes private content** → serve only the bounded manifest, use text-only rendering, and keep Host/Origin/action-token checks.
- **M1 grows into a platform** → exclude launch, publication, memory, and custom workflow automation from this change.
- **Output is truncated or unavailable** → label the tail/error state rather than presenting it as complete history.

## Migration Plan

1. Add the new template-managed files and tests without removing existing behavior.
2. Rebuild the disposable project and initialize OpenSpec with project scope.
3. Run the M1 manual scenario and validate the generated manifest and artifacts.
4. Run strict OpenSpec validation, the complete quality gate, and independent review.
5. Roll back by removing the additive files and restoring the previous dashboard files; no runtime-data deletion or provider migration is needed.

## Open Questions

None. Questions that affect the specification, approach, or task breakdown are resolved before implementation approval.
