# Spec Delta

## MODIFIED Requirements

### Requirement: Stable-key reconciliation

Before mutation, the publisher SHALL read all repository issues and milestones and reconcile the hidden stable key in each planned body or description. An exact open matching record MAY satisfy a retry; a changed, closed, ambiguous, or partially unreadable match SHALL stop publication as a conflict.

#### Scenario: Human edited a remote issue

- **WHEN** a matching key exists but its current title, body, milestone, or open state differs unexpectedly from the approved operation or previous accepted identity
- **THEN** the record is not overwritten and later mutations do not run

### Requirement: Ordered native publication

The publisher SHALL reconcile and create missing milestones before issues, create missing issues in dependency order with their milestone numbers, then add native parent and blocked-by relationships using the documented integer issue identifiers. Optional configured project insertion SHALL use exact configured project identity.

#### Scenario: Dependency-ordered publication

- **WHEN** an approved plan contains a milestone, an assigned epic, and a dependent feature
- **THEN** the milestone exists before either issue and the native issue relationship is recorded afterward

### Requirement: Recoverable idempotent journal

Each accepted remote milestone, issue, assignment, or relationship result SHALL update a bounded project-owned journal with exact plan revision and remote identity before the next operation. Retry SHALL resume only the same revision and SHALL NOT create duplicates after interruption.

#### Scenario: Retry after interruption

- **WHEN** a milestone or issue was created but a later assignment or relationship failed
- **THEN** retry reconciles the existing exact records and attempts only unresolved operations

#### Scenario: Publish a later approved revision

- **WHEN** a later approved revision follows a completed publication and the remote records still match the previous accepted content and assignments
- **THEN** the publisher archives the prior journal and updates them without overwriting human edits

## ADDED Requirements

### Requirement: Safe remote milestone changes

Milestone creation and update SHALL use only the separate write credential and fixed bounded GitHub routes. An exact open milestone MAY be reused; duplicates, human edits, unexpected closure, and ambiguous stable keys SHALL conflict rather than be overwritten or duplicated.

#### Scenario: Retry finds an existing milestone

- **WHEN** a prior create succeeded remotely but its response was lost
- **THEN** reconciliation reuses the exact stable-key milestone without creating another

### Requirement: Verified issue milestone assignment

Issue creation and approved later updates SHALL use the reconciled integer milestone number. A response that omits or changes the expected assignment SHALL NOT be accepted as successful; retry SHALL reconcile both issue content and milestone identity.

#### Scenario: Incorrect create response

- **WHEN** GitHub returns an issue without the approved milestone assignment
- **THEN** publication remains incomplete and does not advance to dependent relationships
