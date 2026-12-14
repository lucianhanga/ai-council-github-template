# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
