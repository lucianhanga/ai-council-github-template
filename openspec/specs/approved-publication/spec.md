# approved-publication Specification

## Purpose

Publishes an exact, human-approved local plan to GitHub through an explicit host-only command while preventing duplicate work, stale approval, credential confusion, and silent remote overwrites.

## Requirements

### Requirement: Explicit approved execution

Publication SHALL require either the CLI `--apply` or a protected server-side dashboard action, in both cases bound to the exact current plan revision and current identified-human approval. Default invocation and UI preview SHALL produce only the existing no-write preview and SHALL NOT use either credential or network.

#### Scenario: Stale approval

- **WHEN** the requested revision differs from the current approved plan revision
- **THEN** no remote read or write occurs and publication is refused regardless of invocation channel

#### Scenario: Confirm publication through the dashboard

- **WHEN** an operator confirms the exact approved revision through the protected UI action
- **THEN** the server uses the existing host-only publisher and separate credentials with the same reconciliation, conflict, and recovery behavior as CLI `--apply`

### Requirement: Separate host credentials

Remote reconciliation and mutation SHALL use separately issued operation credentials. Existing PAT flows SHALL retain distinct owner-only 0600 files; App flows SHALL obtain distinct in-memory broker credentials. Project insertion MAY use a classic PAT with exactly `project` scope when App installation and user-token authority is insufficient. No credential SHALL reach the browser, journal, logs, or output.

#### Scenario: Read credential reused for write

- **WHEN** an existing PAT configuration uses the same file or value for read and write access
- **THEN** publication is refused before any remote mutation

#### Scenario: Broker-backed approved publication

- **WHEN** an identified human applies the exact approved plan revision for an App-enabled repository
- **THEN** the publisher obtains separate current credentials for its fixed read and mutation operation families, with exact repository and minimum permission scope

#### Scenario: Project-specific publisher credential

- **WHEN** approved publication inserts an issue into a user-owned Project that installation credentials cannot access
- **THEN** the publisher uses a current host-held credential with exactly `project` scope for that insertion while repository reconciliation and issue mutations retain their separate operation credentials

#### Scenario: Broker credential cannot be issued

- **WHEN** either operation credential is unavailable, expired, over-scoped, or bound to another repository or Project
- **THEN** publication stops before using that operation and retains the approved plan and previous journal without exposing either credential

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
