# github-lifecycle-automation Specification

## Purpose

Automates the approved GitHub development lifecycle from plan item through issue, Project, implementation commit, and tested PR while preserving exact evidence, least-privilege host credentials, recovery, and human merge decisions.

## Requirements

### Requirement: Explicit approved lifecycle scope

Every lifecycle mutation SHALL require an explicit approved operation bound to the configured repository, exact plan item or run, and fixed operation family. Untrusted issue, Project, or plan text SHALL NOT select arbitrary repositories, API routes, credentials, permissions, worktrees, or merge policy.

#### Scenario: Approved lifecycle operation

- **WHEN** an operator applies an approved lifecycle request with exact repository and item identity
- **THEN** the host performs only the requested fixed operation with its minimum required credential and records sanitized evidence

#### Scenario: Untrusted lifecycle content

- **WHEN** issue or plan content names another repository, route, credential, permission, or protected-main action
- **THEN** the controller treats it as data and refuses any operation outside the configured fixed scope

### Requirement: Reconciled issue lifecycle

Approved issue create/edit and initial Project insertion SHALL reuse the existing publisher and its authoritative journal. Subsequent close, reopen, comment, label, milestone, and field operations SHALL reconcile exact stable keys and remote identities; changed, ambiguous, closed, recreated, or human-edited records SHALL conflict.

#### Scenario: Retry an interrupted issue operation

- **WHEN** an issue mutation may have succeeded before an interrupted response
- **THEN** the controller rereads exact remote state and either adopts the matching result or reports uncertainty without creating a duplicate

#### Scenario: Remote issue identity changed

- **WHEN** a previously accepted issue was recreated, closed unexpectedly, or edited outside the approved operation
- **THEN** subsequent lifecycle mutation stops as a conflict and preserves the remote record and prior journal

### Requirement: Verified Project credential feasibility

Delivery reads, publisher insertion, and lifecycle Project mutations SHALL first prove exact owner, Project, operation, and permission support for the current credential type. A user-account App installation that omits the required Projects grant SHALL fail closed without substituting broader PAT authority or claiming user-owned Project support.

#### Scenario: Repository App lacks user Project authority

- **WHEN** an installation token contains repository permissions but omits the required user-owned Project grant
- **THEN** Project reads or mutations are reported unsupported and no Project mutation or activation success is claimed

#### Scenario: Project credential path is verified

- **WHEN** a separately approved credential proves exact Project identity and minimum read or write support
- **THEN** only that credential and fixed Project operation is used, with no reusable secret in configuration, journals, logs, browser data, or provider environments

### Requirement: Exact Project and dependency lifecycle

Project insertion, status, iteration, priority, and native dependency operations SHALL use exact configured Project, field, option, item, and issue node identities. Retry SHALL reconcile existing membership and values without duplicate items or overwriting human changes.

#### Scenario: Project item already exists

- **WHEN** an approved issue is already linked to the configured Project
- **THEN** the controller reuses the exact item and reconciles only approved unset or previously accepted fields

#### Scenario: Project configuration changed

- **WHEN** a configured Project, field, option, or dependency identity is missing, ambiguous, or different from the accepted configuration
- **THEN** the operation fails closed before mutation and reports a configuration conflict

### Requirement: Exact implementation commits and task-branch pushes

Implementation commits SHALL occur only in a confined task worktree bound to an exact implementer run and baseline, after recording changed paths and rejecting unrelated pre-existing changes. Authenticated pushes SHALL target only the derived task branch on the canonical repository and SHALL NOT target protected main or persist credentials in Git configuration.

#### Scenario: Unrelated or mismatched implementation worktree

- **WHEN** the worktree contains unrelated changes, is outside its confined root, is on another branch, or differs from the exact run revision
- **THEN** commit or push is refused and existing work is preserved for reconciliation

#### Scenario: Push outcome is uncertain

- **WHEN** a task-branch push fails or its response is lost
- **THEN** the controller rereads the exact remote head before any later action and never force-pushes or retries blindly

### Requirement: Exact independent review before publication

Task-branch push and PR creation SHALL require an accepted independent reviewer and quality gate bound to the exact implementation commit and content hash. Review-driven changes SHALL create a new commit/review cycle and invalidate prior approval.

#### Scenario: Commit changed after review

- **WHEN** implementation content changes after an accepted review or before push
- **THEN** prior approval is stale and the controller blocks push and PR creation until the new exact revision passes review and checks

#### Scenario: Reviewer approves an earlier commit

- **WHEN** review evidence names an ancestor or different tree rather than the current implementation commit
- **THEN** the controller rejects the evidence and preserves the unpushed branch

### Requirement: Supervised PR lifecycle

PR create, update, checks, and reconciliation SHALL bind the exact repository, task branch, base branch, implementation commit, and required-check evidence. Merges SHALL remain explicit human decisions with no delegated-merge route or protected-main bypass.

#### Scenario: Create or recover a PR

- **WHEN** an exact implementation commit is ready for review or a prior PR response was lost
- **THEN** the controller creates or reuses only the matching task-branch PR and verifies its head, base, and commit identity

#### Scenario: Merge is requested

- **WHEN** a lifecycle operation requests a merge
- **THEN** the controller reports that human review is required and performs no delegated merge

### Requirement: Correlated recoverable lifecycle journal

The controller SHALL maintain bounded, atomic, secret-free journals linking plan item stable key, issue, implementation run, commit, task branch, and PR. Every accepted remote identity SHALL be persisted before dependent operations, and retries SHALL resume only unresolved work.

#### Scenario: End-to-end retry

- **WHEN** interruption occurs after issue, commit, push, or PR acceptance
- **THEN** retry reuses the accepted identities and does not duplicate issues, Project items, branches, commits, or PRs

#### Scenario: Journal contains credential-shaped data

- **WHEN** a lifecycle record contains a private key, token, authorization header, or unbounded diagnostic
- **THEN** the journal write is rejected without exposing or persisting the value

### Requirement: Verified disposable lifecycle acceptance

M3 SHALL include deterministic fake-transport and real-Git tests, independent security review, strict OpenSpec validation, the complete quality gate, and separately authorized disposable acceptance. Unsupported external credential combinations SHALL be recorded honestly rather than bypassed.

#### Scenario: Disposable end-to-end lifecycle

- **WHEN** an authorized operator supplies a supported disposable repository/Project and approves a brief and final PR merge
- **THEN** the system correlates the brief through a fresh Project snapshot, eligible issue selection, independently reviewed implementation commits, and a tested PR without duplicates before the human merge

#### Scenario: Required external credential is unsupported

- **WHEN** the disposable account or Project cannot prove a required permission with the approved credential model
- **THEN** the affected operation remains blocked and acceptance records the limitation without broader credentials or a false success claim
