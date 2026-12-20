# Spec Delta

## MODIFIED Requirements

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
