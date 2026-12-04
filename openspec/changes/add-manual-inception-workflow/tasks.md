# Tasks

## 1. Workflow schema and utility

- [ ] 1.1 Add `workflow.schema.json`, valid/invalid manifest fixtures, and failing tests for invalid transitions, self-links, cycles, missing artifacts, and stale approval hashes; verify each failure is actionable
- [ ] 1.2 Implement `tools/council_workflow.py` with `validate`, `set-stage`, `record-gate`, `handoff`, and `record-check`; verify atomic writes and all schema/semantic tests pass
- [ ] 1.3 Document the manifest contract and utility actions in the template documentation; verify examples validate as written

## 2. Inception guidance and ownership

- [ ] 2.1 Add discovery, architect, reviewer, and planner role guidance plus inception/architecture-review workflow documents; verify the manual workflow can be followed without application implementation
- [ ] 2.2 Add product vision/story-map and architecture blueprint/quality-attribute/risk/decision templates; verify the document-manager scenario covers upload/retrieve and defers AI search
- [ ] 2.3 Add shared files to `tools/adopt.py`, extend adoption tests for fresh and customized projects, and verify project-owned documents and workflow state are preserved
- [ ] 2.4 Document project-owned versus template-owned paths and exact-revision approval behavior in README/current implementation guidance

## 3. Confined dashboard read model

- [ ] 3.1 Add failing tests for `/api/workflow` covering bounded valid reads, invalid manifests, missing workflow state, path confinement, and no arbitrary artifact-content serving
- [ ] 3.2 Implement the bounded manifest endpoint and error states; verify all dashboard server tests pass and no token appears in output or logs

## 4. Accessible workflow visualization

- [ ] 4.1 Add failing rendering tests or browser checks for stages, owners, revisions, CAO sessions, handoffs, gate decisions, quality results, stale/error states, and text-only agent output
- [ ] 4.2 Implement responsive native-disclosure nodes while preserving expansion/focus and existing follow-up behavior; verify JavaScript syntax and keyboard accessibility
- [ ] 4.3 Verify the rendered page in a real browser with valid, empty, stale, failed, and truncated workflow examples

## 5. Manual M1 smoke and integration

- [ ] 5.1 Create a disposable repository and run the document-manager M1 scenario; verify all required artifacts, gate records, handoffs, CAO terminal activity, and quality checks are visible
- [ ] 5.2 Run `openspec validate --all --strict`, `bash .ai/scripts/quality-gate.sh`, Compose validation, and lockfile checks; verify all pass and no credentials or runtime artifacts are staged
- [ ] 5.3 Request independent review, reproduce and address credible findings, rerun the complete checks, and open a PR with evidence for human integration

## Workflow follow-up

- Archive the focused OpenSpec change only after the project's review requirements and human integration decision are satisfied.
- Verify the archived result and update the epic/project status.
