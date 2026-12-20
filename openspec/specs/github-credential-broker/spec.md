# github-credential-broker Specification

## Purpose

Provides host-only, repository-scoped ongoing GitHub authority through a private App and short-lived installation tokens, with protected key custody, explicit recovery, and a narrowly verified expiring PAT fallback.

## Requirements

### Requirement: Explicit private App onboarding

The system SHALL register a private owner-scoped GitHub App through a bounded manifest flow or adopt an existing App only after exact App ID, owner, slug, and permission verification. Registration, adoption, and installation SHALL require separate explicit operator actions and SHALL NOT create a public App, webhook listener, or provider-accessible credential channel.

#### Scenario: Register an App manifest

- **WHEN** an operator previews and then confirms manifest registration
- **THEN** the flow uses bounded random state and inactive webhook settings, verifies the returned App identity, and stores no manifest code or private key in the repository

#### Scenario: Existing App is ambiguous or excessive

- **WHEN** an existing App lacks an exact identity match or requests permissions beyond the approved ceiling
- **THEN** adoption fails before key storage, installation, or configuration mutation

### Requirement: Repository-selective installation and permission ceiling

The broker SHALL verify the exact App installation and selected repository before every credentialed operation. App permissions SHALL be limited to approved operation families and SHALL exclude Administration, workflow-file writes, Secrets, Variables, deletion, transfer, and branch-protection bypass.

#### Scenario: Installation covers the selected repository

- **WHEN** the exact App installation selects only the approved repository with the approved permission ceiling
- **THEN** the broker records the non-secret App, installation, and repository identities for reconciliation

#### Scenario: Wrong or changed installation

- **WHEN** the installation is absent, ambiguous, belongs to another App, includes an unexpected repository, or has excessive permissions
- **THEN** credential issuance and configuration activation fail closed without broadening the installation

### Requirement: Protected host key custody and signing

App private keys SHALL exist only in the approved host-owned key store as current-user-owned, non-symlink, mode-0600 files below mode-0700 directories. Signing SHALL use the approved bounded external adapter without exposing key bytes through command arguments, output, logs, journals, Git, browser data, or provider environments.

#### Scenario: Store or use an App key

- **WHEN** an explicit onboarding or rotation operation accepts an App private key
- **THEN** the host writes it atomically through no-follow paths and the signing adapter reads only the verified key path

#### Scenario: Key path is unsafe

- **WHEN** the key path or any parent is missing, symlinked, wrongly owned, or improperly permissioned
- **THEN** signing and token issuance fail before network mutation or key-content disclosure

### Requirement: Operation-scoped short-lived token issuance

Each credentialed operation SHALL request a new installation token with exact repository IDs and only that operation's permissions. Tokens SHALL remain in memory, have at least five minutes of remaining validity when accepted, and SHALL NOT be persisted, refreshed in the background, or replaced automatically after an uncertain operation.

#### Scenario: Issue a read or write credential

- **WHEN** an approved fixed operation requires GitHub access
- **THEN** the broker verifies current App/installation/repository identity and returns only the in-memory credential and sanitized expiry evidence to that operation

#### Scenario: Token scope or expiry is invalid

- **WHEN** a token response is expired, near expiry, malformed, over-scoped, or associated with another repository or installation
- **THEN** the operation refuses it and records only sanitized failure evidence

#### Scenario: Credential expires during an operation

- **WHEN** an operation outcome becomes uncertain after credential expiry or revocation
- **THEN** the operation reconciles exact remote state and requires explicit later action rather than silently minting and retrying with a fresh token

### Requirement: Explicit credential lifecycle and recovery

Doctor, key rotation, revocation, reinstall, and recovery SHALL be host-only explicit operations with bounded sanitized journals. Rotation SHALL verify a replacement before revoking its predecessor, and credential changes SHALL NOT alter active remote work without exact reconciliation.

#### Scenario: Diagnose or recover an installation

- **WHEN** an operator runs doctor or explicitly reinstalls after removal or identity loss
- **THEN** the host reports only non-secret identity, permission, expiry, and recovery state and never duplicates or implicitly adopts an ambiguous App or installation

#### Scenario: Rotation or revocation is interrupted

- **WHEN** replacement verification, old-key revocation, or installation recovery is uncertain
- **THEN** the journal preserves the last verified custody state and a subsequent explicit operation reconciles before further mutation

### Requirement: Scoped classic PAT for user Projects

When App installation and user tokens cannot support a configured user-owned Project, the broker MAY accept a separately approved classic PAT only for that Project's operations. Read and write roles SHALL use separate host-owned 0600 credentials with exactly `read:project` or `project` scope respectively, and SHALL NOT include `repo` or any additional scope.

#### Scenario: Accept a Project credential

- **WHEN** an operator explicitly accepts a Project-read or Project-write credential
- **THEN** the broker verifies exact OAuth scope and user/owner/Project GraphQL identity before storing it separately with an operator-recorded expiration

#### Scenario: Repository or excessive scope is requested

- **WHEN** a Project credential includes `repo`, another scope, repository authority, or the same value for read and write roles
- **THEN** the broker rejects it before any Project or repository mutation

#### Scenario: Project credential expires

- **WHEN** the operator-recorded expiration passes or the credential cannot prove exact Project identity and scope
- **THEN** the affected operation stops and requires explicit renewal without a background refresh

### Requirement: Verified expiring PAT fallback

PAT fallback SHALL use an operator-confirmed token with a default 30-day and maximum 90-day expiration. Repository operations SHALL require positive fine-grained repository and permission evidence. A separately approved classic PAT MAY be used only for user-Project operations with exact `read:project` or `project` scope evidence and SHALL be rejected for repository operations or any broader scope.

#### Scenario: Prepare a PAT fallback

- **WHEN** an operator requests fallback onboarding
- **THEN** the host provides a bounded creation flow with the required expiration and role-specific minimum scope, and accepts the token only into the approved separate host credential file

#### Scenario: PAT scope cannot be verified

- **WHEN** available GitHub interfaces cannot positively establish the required repository or OAuth scope and resource identity
- **THEN** the broker rejects the PAT without treating a successful request as proof of least privilege

#### Scenario: Operator-recorded expiration cannot be API verified

- **WHEN** a classic user-Project PAT is accepted with an operator-recorded expiration
- **THEN** the host documents that GitHub does not expose that expiration through its API and never claims API-verified expiry evidence or per-Project narrowing

### Requirement: Exact configuration migration

An M1 `pending-app` configuration SHALL become App-enabled only after exact installation verification and successful fixed operation checks. Existing repositories with separately approved PAT credentials SHALL retain their behavior unless explicitly migrated; tracked configuration SHALL contain only non-secret broker identity and status.

#### Scenario: Activate a provisioned repository

- **WHEN** the exact M1 repository has a verified App installation and the required read and write operation checks succeed
- **THEN** an explicit host operation updates its configuration from `pending-app` to the approved App-enabled state without storing a token or key

#### Scenario: Activation check fails

- **WHEN** installation verification or any required operation check fails
- **THEN** the configuration remains `pending-app`, ambient host publication and PR operations stay disabled, and prior accepted remote state is preserved

### Requirement: Credential confinement and verified acceptance

M2 SHALL include deterministic fake-transport and real-Git tests, independent security review, strict OpenSpec validation, the complete quality gate, and separately authorized disposable-live acceptance. Evidence SHALL prove cross-repository denial, permission narrowing, expiry, revocation, rotation, reinstall, and no secret exposure without retaining production credentials in artifacts.

#### Scenario: Cross-repository credential use

- **WHEN** a credential issued for the disposable repository is presented for another repository
- **THEN** the fixed broker route refuses it before transport, and any external denial is recorded without exposing the credential

#### Scenario: Live App acceptance

- **WHEN** the authorized operator onboards and installs the App for the existing disposable repository
- **THEN** approved read, publication, and PR operations succeed with per-operation credentials while provider, browser, Git, logs, and journals contain no reusable secret
