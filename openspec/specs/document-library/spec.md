# document-library Specification

## Purpose

Provides a small local-first document upload and retrieval product that proves the AI Council workflow can deliver a usable vertical slice with persistence, browser interaction, tests, Docker, and auditable acceptance evidence.

## Requirements

### Requirement: Bounded document upload

The product SHALL accept one nonempty document per request with an original filename, media type, and content up to 5 MiB. A successful upload SHALL return an opaque stable ID and metadata without exposing storage paths.

#### Scenario: Upload a text document

- **WHEN** a user selects a nonempty text file and activates Upload
- **THEN** the product stores the exact bytes and shows its filename, size, media type, timestamp, and download control

### Requirement: Metadata listing and exact retrieval

The product SHALL list stored documents newest first and retrieve a selected document by its exact opaque ID. Retrieval SHALL return the original bytes, media type, and a safe attachment filename without directory traversal or arbitrary file access.

#### Scenario: Retrieve after other uploads

- **WHEN** several documents exist and the user downloads an earlier item
- **THEN** only that item's exact original content and safe filename are returned

### Requirement: Durable consistent persistence

Metadata and content SHALL survive application restart and shall become visible together only after both are stored successfully. Failed writes SHALL NOT leave a listed document with missing or partial content.

#### Scenario: Restart the application

- **WHEN** the application stops and restarts with the same data directory
- **THEN** previously accepted documents remain listed and downloadable without reupload

### Requirement: Explicit bounded failures

Missing or oversized bodies, empty or overlong filenames, malformed IDs, unknown documents, unsupported routes, and storage failures SHALL produce bounded textual errors without stack traces, raw document content, credentials, or internal paths.

#### Scenario: Oversized upload

- **WHEN** a request exceeds 5 MiB
- **THEN** it is refused without adding a listed document or retaining uploaded content

### Requirement: Accessible browser workflow

The native browser UI SHALL provide a labeled file input, explicit upload button, textual progress/result status, keyboard-focusable download links, responsive layouts, visible focus, and inert metadata rendering. Existing documents SHALL remain usable if a later upload fails.

#### Scenario: Upload fails

- **WHEN** the server rejects a selected file
- **THEN** the UI announces the error without clearing existing documents or claiming success

### Requirement: Reproducible local and Docker execution

The example SHALL run with the project's existing Python runtime and no new external application dependency. Its Docker image SHALL run as a non-root user with a separate writable data directory, loopback-only host publication instructions, and the same upload/retrieve behavior as host execution.

#### Scenario: Run the Docker walking skeleton

- **WHEN** an operator builds and runs the documented image with an explicit local data volume
- **THEN** the loopback URL supports upload, listing, download, and container restart persistence

### Requirement: Verified M4 workflow evidence

The increment SHALL run deterministic application/API tests, real-Chrome browser checks, the existing complete quality gate, strict OpenSpec validation, independent review, and a newly spawned disposable-repository smoke. The existing dashboard SHALL be able to display the focused change's approval, implementation, local checks, GitHub CI, PR decision, and archive evidence without claiming unperformed steps.

#### Scenario: Inspect the disposable M4 run

- **WHEN** the operator opens the disposable repository's Workflow view
- **THEN** recorded gate and check evidence identifies the walking-skeleton change and distinguishes completed evidence from pending or unavailable steps
