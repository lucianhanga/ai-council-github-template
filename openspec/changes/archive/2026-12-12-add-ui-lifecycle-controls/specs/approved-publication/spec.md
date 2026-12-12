# Spec Delta

## MODIFIED Requirements

### Requirement: Explicit approved execution

Publication SHALL require either the CLI `--apply` or a protected server-side dashboard action, in both cases bound to the exact current plan revision and current identified-human approval. Default invocation and UI preview SHALL produce only the existing no-write preview and SHALL NOT use either credential or network.

#### Scenario: Stale approval

- **WHEN** the requested revision differs from the current approved plan revision
- **THEN** no remote read or write occurs and publication is refused regardless of invocation channel

#### Scenario: Confirm publication through the dashboard

- **WHEN** an operator confirms the exact approved revision through the protected UI action
- **THEN** the server uses the existing host-only publisher and separate credentials with the same reconciliation, conflict, and recovery behavior as CLI `--apply`
