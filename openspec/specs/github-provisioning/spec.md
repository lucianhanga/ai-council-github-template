# github-provisioning Specification

## Purpose

Creates and configures isolated AI Council repositories and GitHub Projects through an explicit host-run workflow while separating provisioning credentials from ongoing council authority and preserving human integration controls.

## Requirements

### Requirement: Explicit bounded provisioning request

Provisioning SHALL accept a bounded owner, repository name, template, visibility, local path, and Project title. Preview SHALL validate and describe the request without remote mutation; remote mutation SHALL require explicit apply. Status and reconcile MAY perform fixed remote reads and write sanitized journals, but only a subsequent explicit apply MAY resume unresolved remote mutations.

#### Scenario: Preview a repository and Project

- **WHEN** an operator submits a complete valid request without apply
- **THEN** the intended repository, Project, protection, clone, and setup-PR operations are displayed without creating or changing remote resources

#### Scenario: Invalid or ambiguous request

- **WHEN** an owner, template, repository name, visibility, Project title, or local path is invalid, conflicting, or outside the approved boundary
- **THEN** the request fails before any remote mutation or local clone

### Requirement: Deterministic resource identity

The canonical request SHALL produce a deterministic 64-hex request key for journal lookup and a separate unguessable 64-hex request ID derived from its journaled random nonce for bounded repository description, ruleset name, Project identity, setup branch, and PR markers. Remote adoption SHALL require exact owner, marker, and remote identity; a name alone or a preexisting/ambiguous marker SHALL NOT prove ownership.

#### Scenario: Marker cannot be verified

- **WHEN** a resource lacks the expected request marker or a matching marker existed before the persisted preflight
- **THEN** reconcile fails closed for manual review instead of adopting the resource

#### Scenario: Retry before repository creation

- **WHEN** the original invocation crashes after the nonce and request ID are persisted but before repository creation
- **THEN** retry using the original request fields computes the deterministic request key, reuses the existing journal/nonce/request ID, and creates no second identity

### Requirement: Separated credential authority

One-time provisioning SHALL use host-owned authentication without exposing or persisting its token through the provisioned repository. Ongoing council operations SHALL NOT inherit that provisioning credential. Subsequent GitHub App installation and installation-token brokerage SHALL use the separately reviewed M2 contract.

#### Scenario: Provisioning completes

- **WHEN** repository, Project, and local clone setup finishes
- **THEN** no provisioning token, App private key, or reusable host credential is present in project configuration, Git, runtime journals, browser output, or provider environments

#### Scenario: Ongoing host operations are not yet App-enabled

- **WHEN** an M1 clone has only the provisioning identity and no separately configured ongoing credential
- **THEN** host publication/PR broker operations remain disabled until the M2 App path or a distinct approved credential is configured

### Requirement: Protected template-derived repository baseline

Provisioning SHALL verify the exact source is a GitHub template and SHALL configure the new repository's default branch for pull requests, required `quality-gate`, resolved review threads, no force pushes, and no deletion. Initial delivery configuration SHALL use a setup branch and human-reviewed PR, not direct protected-main mutation.

#### Scenario: New repository is configured

- **WHEN** the template and target repository are successfully provisioned
- **THEN** the default branch enforces the required quality gate and setup configuration waits for human PR integration

#### Scenario: Source is not a template

- **WHEN** the requested source repository is missing or is not marked as a template
- **THEN** target creation is refused

### Requirement: Linked Projects v2 configuration

Provisioning SHALL create or reconcile an exact Projects v2 project linked to the repository and SHALL record its project, field, and option IDs without credentials. The approved standard mapping SHALL include Status categories and explicit optional Iteration, Priority, and Estimate fields.

#### Scenario: Project is ready for delivery tracking

- **WHEN** Project creation and field discovery complete
- **THEN** the new repository has a linked Project and a valid delivery mapping for current Progress/Backlog reads

#### Scenario: Project identity changed

- **WHEN** an existing Project has a different identity, unexpected mapping, or ambiguous ownership
- **THEN** reconciliation conflicts rather than overwriting or adopting it implicitly

#### Scenario: Related existing clone is recovered

- **WHEN** an existing clone has the exact remote and expected revision but contains unrelated changes or a conflicting setup branch
- **THEN** provisioning preserves the clone and refuses to overwrite, clean, reset, or reuse the conflicting branch

### Requirement: Recoverable idempotent provisioning journal

Each accepted provisioning transition SHALL update a bounded, locked, atomic, secret-free journal with the canonical request identity, phase, exact remote identities, timestamps, and sanitized outcome. Repeated apply and reconcile SHALL NOT duplicate accepted resources, and uncertain outcomes SHALL require rereading before another mutation.

#### Scenario: Retry after a lost response

- **WHEN** GitHub accepted a repository, ruleset, Project, field, link, clone, or setup PR but the response was lost
- **THEN** reconcile records only the exact verified accepted resource, and a subsequent explicit apply resumes from the first unresolved phase

#### Scenario: Partial provisioning

- **WHEN** any phase fails or becomes uncertain
- **THEN** previously accepted resources and the journal remain available, no automatic deletion occurs, and unrelated existing resources are unchanged

#### Scenario: Concurrent requests target the same resources

- **WHEN** different request IDs target the same repository or local path
- **THEN** target-scoped locks serialize them and a conflicting request fails rather than passing a stale absence preflight

#### Scenario: Recover a resource after a lost creation response

- **WHEN** a deterministic request marker was absent in the persisted preflight and appears after an uncertain create
- **THEN** reconcile matches the marker, owner, exact request, and accepted remote identity before recording it; a preexisting or ambiguous marker fails closed

#### Scenario: Journal reaches its audit bound

- **WHEN** transition history approaches the configured byte or record bound
- **THEN** deterministic compaction retains current phase and accepted identities, or the next mutation is refused without writing if those identities cannot fit

### Requirement: Confined local clone and human setup integration

Provisioning SHALL clone into the explicit local path without overwriting an unrelated nonempty directory or existing repository. It SHALL create an isolated setup branch for generated delivery configuration and SHALL stop at awaiting human PR integration rather than claiming merged setup.

#### Scenario: Local path is unrelated or occupied

- **WHEN** the selected path contains unrelated files or belongs to another repository
- **THEN** cloning and configuration writes are refused without changing that path

#### Scenario: Setup PR is created

- **WHEN** generated configuration is committed on the setup branch and a matching PR is opened
- **THEN** provisioning reports the exact PR and awaits human integration before declaring setup complete

### Requirement: Verified account and security acceptance

Provisioning SHALL have deterministic validation, transport, Git, recovery, and secret-confinement tests. M1 supports only user-account owners, and authorized disposable-live acceptance SHALL cover that user owner, permission denial, partial recovery, repeated apply, and the protected branch/Project mapping without leaking credentials. Organization support SHALL remain disabled until separately authorized live acceptance is added.

#### Scenario: Disposable repository is provisioned

- **WHEN** an authorized operator provisions a disposable repository and Project
- **THEN** exact repository, protection, Project, clone, and setup-PR identities match the journal and no secret is exposed

#### Scenario: Permission is denied

- **WHEN** the authenticated identity lacks a required repository, ruleset, Project, clone, or PR permission
- **THEN** the affected phase fails honestly with the accepted journal preserved and no permission escalation

#### Scenario: Organization owner is requested in M1

- **WHEN** an owner resolves to an organization before explicit organization support is enabled
- **THEN** provisioning rejects the request as unsupported before any remote mutation or local clone

### Requirement: Template-generated content identity

Provisioning SHALL verify that the generated default-branch commit's Git tree equals the reviewed template commit's tree. GitHub MAY create a new root commit with a different commit OID; both commit identities SHALL be preserved without rewriting the generated branch.

#### Scenario: GitHub creates a new root commit from the template

- **WHEN** the generated default-branch commit OID differs from the template commit OID but its Git tree is identical
- **THEN** provisioning accepts the generated commit identity without rewriting it and continues with protection

#### Scenario: Generated content differs from the template

- **WHEN** the generated default-branch commit has a different Git tree from the reviewed template commit
- **THEN** provisioning refuses to accept the generated repository as the expected template result
