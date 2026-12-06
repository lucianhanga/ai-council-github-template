# approved-publication Specification

## Purpose

Publishes an exact, human-approved local plan to GitHub through an explicit host-only command while preventing duplicate work, stale approval, credential confusion, and silent remote overwrites.

## Requirements

### Requirement: Explicit approved execution

Publication SHALL require `--apply`, the exact current plan revision, and current identified-human approval. Default invocation SHALL produce only the existing no-write preview and SHALL NOT use either credential or network.

#### Scenario: Stale approval

- **WHEN** the requested revision differs from the current approved plan revision
- **THEN** no remote read or write occurs and publication is refused

### Requirement: Separate host credentials

Remote reconciliation SHALL use the existing read credential. Mutations SHALL use a distinct owner-only, non-symlink write credential supplied through its own file setting; neither credential SHALL be exposed to the browser, journal, logs, or output.

#### Scenario: Read credential reused for write

- **WHEN** the configured write credential is the same file or value as the read credential
- **THEN** publication is refused before any remote mutation

### Requirement: Stable-key reconciliation

Before mutation, the publisher SHALL read all repository issues and reconcile the hidden stable key in each planned body. An exact open matching issue MAY satisfy a retry; a changed, closed, ambiguous, or partially unreadable match SHALL stop publication as a conflict.

#### Scenario: Human edited a remote issue

- **WHEN** a matching key exists but its current title, body, or open state differs from the approved operation
- **THEN** the issue is not overwritten and later mutations do not run

### Requirement: Ordered native publication

The publisher SHALL create missing issues in dependency order, then add native parent and blocked-by relationships using the documented integer issue identifiers. Optional configured project insertion SHALL use exact configured project identity.

#### Scenario: Dependency-ordered publication

- **WHEN** an approved plan contains an epic and dependent feature
- **THEN** the epic exists before feature creation and its native relationship is recorded afterward

### Requirement: Recoverable idempotent journal

Each accepted remote result SHALL update a bounded project-owned journal with exact plan revision and issue identity before the next operation. Retry SHALL resume only the same revision and SHALL NOT create duplicates after interruption.

#### Scenario: Retry after interruption

- **WHEN** an issue was created but a later relationship failed
- **THEN** retry reconciles the existing exact issue and attempts only unresolved operations

#### Scenario: Publish a later approved revision

- **WHEN** a later approved revision follows a completed publication and the remote issue still matches the previous accepted content
- **THEN** the publisher archives the prior journal and updates the issue without overwriting human edits

### Requirement: Bounded fixed transport and honest failures

Remote requests SHALL use fixed GitHub routes, bounded bodies/pages/time, and no redirects. Credentials, arbitrary upstream errors, and unconfirmed mutations SHALL NOT be persisted as success; uncertain results SHALL require rereading and reconciliation.

#### Scenario: Uncertain relationship response

- **WHEN** a mutation outcome cannot be confirmed
- **THEN** the journal remains incomplete and reports an uncertain operation rather than claiming publication

### Requirement: Ownership and verified acceptance

Publication journals SHALL survive template updates and remain separate from planning approval. The increment SHALL include deterministic fake-transport acceptance, security and interruption tests, strict OpenSpec validation, independent review, and explicit disclosure of live-write evidence availability.

#### Scenario: Apply template update

- **WHEN** publication utilities are updated
- **THEN** existing plans, approvals, journals, credentials, and dirty worktrees remain unchanged
