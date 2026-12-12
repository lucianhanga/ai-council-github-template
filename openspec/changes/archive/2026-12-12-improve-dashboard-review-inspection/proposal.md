# Proposal

## Why

The Review dashboard records exact evidence but hides reviewer/synthesis outcomes inside anonymous collapsed cards and does not let the operator read the architecture being approved. Polling also replaces long review content, disrupting reading, while reviewer headings skip a structural level. These are verified approval-workflow and accessibility gaps.

## What Changes

- Add reviewer, finding, synthesis, and human-resolution outcomes to collapsed review summaries, plus a direct waiting-approval link from Workflow.
- Add a read-only, on-demand artifact viewer backed by a bounded endpoint that validates exact review identity, confinement, current content hash, regular-file type, UTF-8 decoding, and size before returning text.
- Avoid replacing review DOM when the review payload has not changed, preserving text selection and reading context during polling.
- Correct reviewer/finding heading levels and add API and real-Chrome regressions for summaries, artifact viewing, stable polling, keyboard use, and responsive behavior.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `architecture-review`: extend confined accessible review presentation with outcome summaries and exact-revision artifact inspection while preserving human approval and read-only boundaries.

## Impact

`tools/council_dashboard.py`, `tools/dashboard/app.js`, `tools/dashboard/review.js`, `tools/dashboard/index.html`, `tools/dashboard/style.css`, dashboard/API/browser tests, and review usage/implementation documentation. No new dependency, provider launch, credential, GitHub write, artifact mutation, or automatic approval is introduced.
