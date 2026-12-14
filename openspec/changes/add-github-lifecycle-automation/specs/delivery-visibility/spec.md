# Spec Delta

## MODIFIED Requirements

### Requirement: Bounded read-only collection

The collector SHALL use fixed GraphQL query documents over HTTPS to `api.github.com/graphql`, explicit variables, cursor pagination, stable item-ID deduplication, and configured item/page/time/byte bounds. It SHALL reject mutation documents, cursor cycles, duplicate IDs, malformed responses, oversized payloads, and unverified credentials without exposing authorization material.

#### Scenario: Pagination failure

- **WHEN** a cursor repeats, a page limit is exceeded, or any response contains GraphQL errors
- **THEN** the collection is not complete and cannot replace the last-complete snapshot

#### Scenario: Credential scope validation

- **WHEN** a PAT file has insecure ownership/permissions, lacks required read access, or contains project-write scope without explicit reviewed permission
- **THEN** collection fails closed without printing the token or authorization headers

#### Scenario: Broker-issued read credential

- **WHEN** an App-enabled repository performs an explicit host snapshot collection
- **THEN** the collector uses a current broker-verified credential narrowed to the configured repository and read-only operation, without PAT scope-header assumptions or credential persistence

#### Scenario: Interactive user Project read credential

- **WHEN** a configured user-owned Project requires a fresh interactive authorization because an installation token lacks the required grant
- **THEN** the collector uses the exact Project-read credential for the current bounded collection and persists neither the credential nor a refresh token

#### Scenario: Broker credential is invalid

- **WHEN** the broker cannot verify current repository, installation, owner, Project, permission, or expiry evidence
- **THEN** collection preserves the last-complete snapshot and reports sanitized stale/auth-error state without invoking a provider or browser credential channel
