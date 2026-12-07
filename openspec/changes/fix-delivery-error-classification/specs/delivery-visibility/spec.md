# delivery-visibility Delta

## ADDED Requirements

### Requirement: Secondary rate-limit classification

A GitHub 403 response carrying a nonempty `Retry-After` header SHALL be classified as rate-limited and retain the bounded retry hint for later explicit synchronization. Existing primary-quota 403 and HTTP 429 behavior SHALL remain unchanged.

#### Scenario: Secondary rate limit

- **WHEN** GitHub returns 403 with a `Retry-After` hint
- **THEN** the read model is classified as rate-limited and the hint is retained for a later explicit sync

### Requirement: Malformed delivery configuration presentation

Malformed project JSON or a non-object delivery configuration SHALL produce sanitized `config-invalid` state without network or runtime mutation. Malformed runtime snapshots/attempts SHALL retain generic error state.

#### Scenario: Malformed project configuration

- **WHEN** the project file is malformed JSON or its delivery value is not an object
- **THEN** the dashboard returns bounded sanitized config-invalid state without contacting GitHub or changing project/runtime bytes
