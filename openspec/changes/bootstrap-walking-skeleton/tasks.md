# Tasks

## 1. Durable document application

- [x] 1.1 Add failing storage and real-HTTP tests for bounded raw upload, metadata ordering, Unicode filenames, exact byte retrieval, malformed routes/IDs, unknown documents, bounded errors, and restart persistence; run them before implementation.
- [x] 1.2 Implement the example-local SQLite/content store, fixed HTTP routes, safe download headers, and CLI startup; verify focused tests and document the host command.

## 2. Native browser and Docker slice

- [x] 2.1 Add failing real-Chrome coverage for file upload, listing, exact download, failed-upload preservation, inert metadata, keyboard focus, and mobile layout; implement the native UI and verify it.
- [x] 2.2 Add an example-local non-root Dockerfile and focused configuration tests without changing council Docker/CI settings; build and run it with an explicit data volume and verify upload/download/restart behavior.

## 3. Disposable workflow acceptance

- [x] 3.1 Spawn a new disposable repository and verify the example, no credentials/remotes, focused tests, browser flow, and Docker persistence there; record observed commands and limitations in usage/current-implementation documentation.
- [x] 3.2 Record exact M4 approval, implementation revision, local checks, and pending external evidence in the disposable workflow; inspect its dashboard and verify completed steps are not confused with pending CI/PR/archive states.
- [x] 3.3 Run the complete quality gate, strict OpenSpec validation, and independent review; fix verified findings and update roadmap status accurately.

## 4. Integration evidence

- [ ] 4.1 Commit, open, review, and merge the pull request linked to #18 after GitHub CI passes; record the actual CI and PR decision in the disposable workflow without claiming archive early.

## Workflow follow-up

- Archive the integrated change, create/sync the document-library main spec, and record the real archive evidence in the disposable Workflow view.
- Close #18 only after implementation, disposable acceptance, integration, and archive evidence are complete.
