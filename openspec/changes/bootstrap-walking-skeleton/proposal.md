# Proposal

## Why

M1–M3 now cover inception, review, planning, and approved publication, but no real product slice proves that the workflow produces usable software. M4 needs a small document upload/retrieve product in a disposable repository, visible through the existing workflow rather than more control-room scaffolding.

## What Changes

- Add a reusable `examples/document_manager/` walking skeleton with a native browser upload/list/download UI and a small Python HTTP application.
- Persist bounded document content and metadata using local files plus SQLite, with stable opaque IDs, original filenames, media types, sizes, timestamps, restart recovery, and explicit errors.
- Add deterministic application/API tests and real-Chrome upload/download/accessibility/mobile coverage to the existing quality gate.
- Add an isolated non-root Docker image and documented host/container commands without changing the council container, credentials, workflows, or protected CI configuration.
- Exercise the example in a newly spawned disposable repository and record focused-change approval, implementation, local quality, GitHub CI, PR decision, and archive evidence through the existing workflow/dashboard mechanisms.
- Explicitly defer AI search, sharing, authentication beyond loopback-only local use, and production deployment.

## Capabilities

### New Capabilities

- `document-library`: local document upload, metadata listing, exact-content retrieval, persistence, bounded validation, accessible operation, and disposable M4 acceptance evidence.

### Modified Capabilities

None.

## Impact

Adds `examples/document_manager/` application, static UI, Dockerfile, focused tests, and operator/roadmap documentation. The existing test discovery runs the example tests; `tools/spawn.sh` carries the example into a disposable repository. No external Python/JavaScript dependency, provider credential, GitHub write token, or root Docker/CI configuration change is required.
