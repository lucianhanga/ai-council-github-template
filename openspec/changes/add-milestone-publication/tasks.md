# Tasks

## 1. Exact-revision milestone planning

- [x] 1.1 Add failing model tests for milestone CRUD, assignment, bounds, dates, duplicate/missing references, assigned deletion, revision/approval invalidation, and pre-milestone normalization; run them before implementation.
- [x] 1.2 Implement normalized milestone/item fields, complete-content revisions, locked mutations, and ordered no-write operations; verify focused model and existing planning tests and document migration semantics.

## 2. Guarded API and usable Plan workspace

- [x] 2.1 Add failing route tests for exact milestone CRUD routes, credentials/origin/token/base-revision checks, malformed bodies, conflicts, and preserved item behavior; implement the routes and verify the dashboard API suite.
- [x] 2.2 Add failing real-Chrome milestone create/edit/delete/assignment/preview, dirty-polling, keyboard/mobile, and failure tests; implement the native Plan controls and verify the browser suite.
- [x] 2.3 Exercise a local fixture through milestone planning, assignment, approval, and no-write preview; update usage/current-implementation documentation with the observable result.

## 3. Recoverable GitHub milestone publication

- [x] 3.1 Add failing fake-transport tests for milestone pagination/reconciliation, due dates, create/update ordering, assignment validation, human edits, closure, duplicates, credential separation, and no mutation before milestone reconciliation.
- [x] 3.2 Implement fixed bounded milestone reads/mutations and verified issue assignment; verify ordered publication tests and document the host command and live-write limitation.
- [x] 3.3 Add failing schema 1/2 journal, interrupted create/update, lost-response retry, later-revision assignment, and ownership tests; implement compatible journaling/recovery and verify publication/update suites.

## 4. Integration and review

- [x] 4.1 Propagate only managed planning/publication/UI/test files and verify existing plans, journals, credentials, runtime records, and dirty worktrees remain unchanged.
- [x] 4.2 Run the full quality gate, strict OpenSpec validation, and independent review; fix verified findings and inspect the final Plan workspace in real Chrome.
- [ ] 4.3 Commit, open, review, and merge the pull request linked to #17 after final GitHub checks pass; close #17 only when the complete M3 scope is integrated.

## Workflow follow-up

- Archive the integrated change and sync both modified main capability specs.
- Start M4 only after M3 is complete; final E2E still requires M1–M5 and CR1–CR4.
