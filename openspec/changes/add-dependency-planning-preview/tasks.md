# Tasks

## 1. Validated planning model

- [x] 1.1 Add failing `tests/test_planning.py` cases for exact schemas, stable items, references, duplicate/self/cyclic relationships, deterministic revisions, and stale approval; run them before implementation.
- [x] 1.2 Implement `tools/council_planning.py` model validation, create/edit/delete, exact-revision approval, and dependency-ordered no-write preview; verify all focused model tests pass.
- [x] 1.3 Add failing two-process and failure-injection tests for stale base revisions, locked atomic updates, symlink refusal, and byte preservation, then implement the minimal locking/write behavior and document the plan boundary.

## 2. Guarded planning API

- [x] 2.1 Add failing route tests for every plan route, unauthorized Host/Origin/token, unknown fields/routes, body bounds, stale conflicts, malformed state, and no-network/no-partial-write behavior; run them before server changes.
- [x] 2.2 Implement the bounded planning GET/PATCH/POST/DELETE routes using the existing independent action token; verify route and existing dashboard suites pass and document the API.

## 3. Usable Plan workspace

- [x] 3.1 Add failing real-Chrome coverage for navigation/default preservation, create/edit/delete, invalid dependencies, stale polling drafts, approval/stale approval, preview text, keyboard/focus, mobile layout, and independent failures; run it before UI changes.
- [x] 3.2 Implement the native Plan navigation, create form, editable cards, confirmation/delete controls, approval, preview, and textual status using the approved visual theme; verify committed browser and syntax tests pass.
- [x] 3.3 Document the operator workflow and update current-implementation/roadmap guidance; verify every documented browser action against a live local plan without GitHub credentials.

## 4. Propagation and acceptance

- [x] 4.1 Add failing updater coverage for the planning utility, browser module, and tests, then update managed paths; verify plan state, approval history, runtime records, documents, and dirty worktrees survive.
- [x] 4.2 Run the full quality gate, real-browser suite, strict OpenSpec validation, and independent implementation review; fix verified findings and verify the final diff is scoped to this increment.
- [ ] 4.3 Commit and open a pull request linked to #17 with exact test/no-publication evidence, address feedback, and verify final GitHub checks pass.

## Workflow follow-up

- Integrate only after human review, then archive the change and sync the dependency-planning spec.
- Implement actual GitHub publication in a separate approved change with a write credential, duplicate detection, idempotency, and remote-conflict handling.
