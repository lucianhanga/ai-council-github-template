# launcher-automation Specification

## Purpose

Moves an approved, published backlog item into isolated implementation and independent review through thin commands that reuse GitHub snapshots, Git worktrees, CAO, and exact CR2 run records without introducing another orchestrator.

## Requirements

### Requirement: Approved eligible issue selection

`./ai-council next` SHALL use only a complete fresh configured CR1 snapshot and a complete M3 journal mapping the selected stable key to the same open issue. Closed, blocked, parent, excluded, stale, unapproved, ambiguous, or unmapped work SHALL NOT be selected.

#### Scenario: Select the next leaf issue

- **WHEN** the snapshot contains a blocked item and an eligible published leaf item
- **THEN** the command selects the leaf with its exact issue and focused change without contacting GitHub or mutating runtime state

### Requirement: Strict command and change correlation

`implement` and `review` SHALL accept exactly one syntactically valid owner/repository#issue and identify one active focused OpenSpec change, with an explicit option to disambiguate multiple changes. Missing, foreign, malformed, or ambiguous input SHALL fail before Git, provider, or runtime mutation.

#### Scenario: Ambiguous active changes

- **WHEN** more than one active change exists and no `--change` option identifies the intended one
- **THEN** the command refuses launch and identifies the ambiguity without exposing file contents

### Requirement: Isolated role-specific worktrees

Implementation and review SHALL use separate task-specific Git branches/worktrees with exact issue/change/role correlation. Existing dirty work, unrelated branches, protected main, and project-owned runtime files SHALL remain unchanged during preparation.

#### Scenario: Prepare implementation and review

- **WHEN** an eligible issue is implemented and later reviewed
- **THEN** the reviewer uses a distinct worktree at the implementation revision and the existing CR2 records distinguish implementer from reviewer

### Requirement: Verified CAO launch and exact-run record

Provider launch SHALL use fixed CAO arguments, an explicit provider/profile, a unique session, bounded prompt text, and the selected worktree without unrestricted tool flags. The launcher SHALL write the CR2 record only after rereading and matching terminal, session, incarnation, provider, repository, role, and worktree.

#### Scenario: Provider or identity failure

- **WHEN** launch fails or the returned terminal identity cannot be verified
- **THEN** no successful result or exact-run record is claimed and the prepared worktree remains available for recovery

### Requirement: Honest retry and restart recovery

Retry SHALL validate and preserve existing exact worktrees/branches and run records rather than deleting or duplicating them. A failed process with possible remote terminal creation SHALL be reported uncertain and reconciled by exact session identity before another launch.

#### Scenario: Restart after a recorded launch

- **WHEN** the launcher or dashboard restarts
- **THEN** the existing run remains visible with the same identity and no second terminal is launched merely because of restart

### Requirement: Thin verified integration

The increment SHALL include deterministic selection, Git, CLI/provider, identity, concurrency, recovery, and updater tests, strict OpenSpec validation, independent review, and a disposable smoke. Implementation and review MAY also run through the bounded server-side lifecycle controller with exact evidence and explicit human confirmation. Browser code SHALL NOT grant arbitrary provider, commit/PR/merge, or unrestricted tool authority.

#### Scenario: Apply template update

- **WHEN** an existing project receives launcher files
- **THEN** snapshots, publication journals, run records, provider credentials, and dirty worktrees remain unchanged

#### Scenario: Start implementation through the dashboard

- **WHEN** an operator confirms an eligible published issue and focused change through the protected UI action
- **THEN** the server uses the same isolated worktree, fixed provider, exact-run record, and no-duplicate behavior as the CLI implementation path

### Requirement: Host provisioning entry point

The launcher SHALL expose a bounded host-side `provision` entry point for preview, apply, status, and reconcile without adding provider, dashboard, browser, or protected-main authority. Invalid arguments SHALL fail before GitHub or provider mutation.

#### Scenario: Preview provisioning

- **WHEN** an operator invokes `provision` with a complete valid request and no apply flag
- **THEN** the launcher runs only the host provisioning preview and emits no remote mutation

#### Scenario: Invalid provisioning invocation

- **WHEN** provisioning arguments are unknown, duplicated, conflicting, malformed, or incomplete
- **THEN** the launcher rejects them before cloning, contacting providers, or changing GitHub resources

### Requirement: Host credential-broker entry point

The launcher SHALL expose a bounded host-side `github-app` entry point for preview, registration, adoption, installation verification, doctor, activation, rotation, revocation, reinstall, and PAT fallback operations. It SHALL NOT invoke providers, expose browser credential actions, or grant protected-main or delegated-merge authority.

#### Scenario: Preview App onboarding

- **WHEN** an operator invokes a complete supported `github-app` request without its explicit apply/confirm option
- **THEN** the launcher performs only local validation and displays the intended authority and custody operations without remote or configuration mutation

#### Scenario: Invalid credential-broker invocation

- **WHEN** arguments are unknown, duplicated, conflicting, malformed, or incomplete
- **THEN** the launcher rejects them before contacting GitHub, reading a key, invoking a provider, or changing repository configuration

#### Scenario: Credential maintenance remains host-only

- **WHEN** an operator explicitly requests activation, rotation, revocation, reinstall, or PAT acceptance
- **THEN** only the fixed host controller performs the verified operation and returns sanitized identity/status evidence
