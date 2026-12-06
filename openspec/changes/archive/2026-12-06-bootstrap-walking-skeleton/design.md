# Design

## Context

See proposal.md and the document-library delta. The repository already supplies Python unittest discovery, real-Chrome CDP tests, Docker tooling, a repository spawner, and workflow visualization. No application framework or package manifest exists. M4 must prove a product slice in a newly spawned repository without expanding the council's authority.

## Goals / Non-Goals

**Goals:** a reusable local document upload/list/download example, durable bounded storage, real browser and Docker evidence, and auditable M4 workflow records.

**Non-Goals:** no AI search, user accounts, sharing, remote object storage, production hardening, external packages, changes to the council image/CI, or automatic publication of a disposable repository.

## Decisions

### Application and API boundary

Use Python's `http.server.ThreadingHTTPServer` and `sqlite3`, both already in the runtime. The server binds `127.0.0.1` by default; Docker explicitly sets `0.0.0.0` inside the container while the documented run command publishes only to host loopback.

- `GET /` and fixed static filenames serve the native UI with a restrictive CSP.
- `GET /api/documents` returns at most 1,000 metadata records, newest first.
- `POST /api/documents?name=<url-encoded-original-name>` accepts raw bytes. `Content-Type` becomes the stored media type, defaulting to `application/octet-stream`. Require a valid Content-Length from 1 through 5 MiB; reject transfer encoding and oversized bodies before writing.
- `GET /api/documents/<uuid>/content` returns exact bytes with `Content-Disposition: attachment` and an ASCII fallback plus RFC 5987 encoded original filename.

The raw-body API avoids adding a multipart parser. JSON is used only for metadata/errors. Fixed routes, query allowlists, response bounds, generic logs, and inert `textContent` rendering prevent raw content, paths, and stack traces from becoming output.

### Persistence

Each accepted document gets a random UUID and a content file named only with that UUID under the configured data directory. SQLite stores ID, original filename, media type, byte size, and UTC created timestamp. Write content to a same-directory temporary file, flush and atomically replace it, then insert metadata in a transaction. If metadata insertion fails, remove the unreferenced content. Listing comes only from committed metadata, so an orphan is never presented as accepted.

Validate that the data directory and expected files are regular non-symlink paths. Do not use filenames as storage paths. Keep database/content files owner-only where the host supports modes. The data directory is explicit by CLI argument or `DOCUMENT_MANAGER_DATA`, never inside source static files.

### Browser UI

A native form contains a required labeled file input and explicit Upload button. JavaScript sends the selected `File` directly, announces progress/errors through a polite status region, disables only the submit control during a valid request, and refreshes metadata after success. Download links are normal keyboard-focusable anchors to exact IDs. Metadata is rendered as text, never HTML. CSS follows the approved dark navy/mint theme, responsive single-column mobile layout, visible `:focus-visible`, and coarse-pointer target sizes.

Tests drive real Chrome through the existing CDP approach, including file selection via `DOM.setFileInput`, upload/list/download, failed upload preservation, keyboard focus, mobile overflow, and restart persistence. API tests cover byte fidelity, Unicode filenames, bounds, malformed routes/IDs, unknown IDs, storage failure, and restart.

### Docker and quality gate

Add an example-local Dockerfile based on the pinned Python slim image, copy only application/static files, create a non-root user and owned `/data`, expose the HTTP port, and set `DOCUMENT_MANAGER_DATA=/data`. Do not alter the council Dockerfile or Compose security policy. Document host and Docker commands plus a named local volume restart smoke.

Add focused tests under the existing `tests/` discovery so the configured quality gate remains authoritative. Build and run the Docker image during M4 acceptance, not on every unit-test invocation.

### Disposable workflow evidence

Use `tools/spawn.sh smoke` only after the implementation is merged or explicitly copied by the normal update path; the new repository has no remote or credentials. Run the example tests and real browser/Docker flow there. Record the focused OpenSpec change, exact human approval, implementation revision, local checks, GitHub CI URL, PR decision, and archive result in the disposable repository's project-owned workflow records. Inspect those records in its existing dashboard. Never fabricate GitHub CI or archive evidence before the corresponding template PR events occur.

## Risks / Trade-offs

- **Loopback-only is not multi-user protection** → documentation limits the example to local personal use; remote exposure requires a separate authentication/design change.
- **Raw uploads need strict request framing** → require Content-Length, reject transfer encoding and oversize before allocation, and never log bodies.
- **File/database failure can leave an orphan** → metadata remains authoritative, failed inserts remove content, and orphans are never listed.
- **GitHub timestamps differ from local evidence** → record exact URLs/revisions and pending states rather than asserting unperformed CI, PR, or archive steps.
- **The example expands the template test runtime** → focused deterministic tests join the existing gate; Docker build/run remains an explicit acceptance step.

## Migration Plan

1. Add the example and focused tests additively; existing council runtime and configuration stay unchanged.
2. Run host API/browser tests and the full gate, then Docker and newly spawned repository acceptance.
3. Merge the reviewed implementation PR, record its real CI/decision evidence, and archive/sync the new capability.
4. Roll back by removing the example and docs; no existing project data requires migration.

## Open Questions

None. Production exposure and AI search are deliberately separate future product decisions.
