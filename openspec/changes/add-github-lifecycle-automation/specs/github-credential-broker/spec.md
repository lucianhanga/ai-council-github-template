# Spec Delta

## ADDED Requirements

### Requirement: Fresh interactive user Project authorization

When an installation token cannot support the configured user-owned Project, the broker SHALL use a separately approved, fresh interactive user authorization for one bounded Project transition. It SHALL verify exact user, owner, Project, operation, and expiry evidence and SHALL NOT persist or automatically renew a refresh token.

#### Scenario: Authorize a Project transition

- **WHEN** an operator explicitly approves a delivery-read, publisher, or lifecycle Project transition
- **THEN** the broker obtains a short-lived user credential through the fixed host flow and uses it only for that transition after exact scope verification

#### Scenario: Credential expires or renewal is required

- **WHEN** a Project credential expires, lacks required evidence, or a later transition needs renewal
- **THEN** the operation stops and requires a new explicit authorization without a background refresh or persisted refresh token

#### Scenario: Authorization returns a refresh credential

- **WHEN** the provider response includes a refresh token or other reusable secret not required for the current transition
- **THEN** the broker neither writes nor returns it through journals, logs, configuration, browser data, provider environments, or command output
