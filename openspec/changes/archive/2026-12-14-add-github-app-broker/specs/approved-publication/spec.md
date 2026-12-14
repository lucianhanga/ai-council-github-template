# Spec Delta

## MODIFIED Requirements

### Requirement: Separate host credentials

Remote reconciliation and mutation SHALL use separately issued credentials scoped to their respective operations. Existing PAT flows SHALL retain distinct owner-only, non-symlink read/write files; App flows SHALL obtain distinct in-memory operation credentials from the verified broker. No credential SHALL reach the browser, journal, logs, or output.

#### Scenario: Read credential reused for write

- **WHEN** an existing PAT configuration uses the same file or value for read and write access
- **THEN** publication is refused before any remote mutation

#### Scenario: Broker-backed approved publication

- **WHEN** an identified human applies the exact approved plan revision for an App-enabled repository
- **THEN** the publisher obtains separate current credentials for its fixed read and mutation operation families, with exact repository and minimum permission scope

#### Scenario: Broker credential cannot be issued

- **WHEN** either operation credential is unavailable, expired, over-scoped, or bound to another repository
- **THEN** publication stops before using that operation and retains the approved plan and previous journal without exposing either credential
