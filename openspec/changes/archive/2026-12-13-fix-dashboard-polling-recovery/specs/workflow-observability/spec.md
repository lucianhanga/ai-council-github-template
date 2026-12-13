# Spec Delta

## ADDED Requirements

### Requirement: Independent workflow polling

Workflow polling SHALL remain independent of unrelated provider reads and SHALL recover after visibility changes without duplicate loops. Provider or workflow failures SHALL retain honest stale/error state without blocking unrelated views.

#### Scenario: Provider activity remains pending

- **WHEN** a provider terminal or output read remains pending beyond the polling interval
- **THEN** workflow polling continues to fetch and render current manifest state while provider activity retains honest pending or stale status

#### Scenario: Dashboard visibility changes

- **WHEN** the dashboard becomes hidden and later visible again
- **THEN** obsolete requests are cancelled and workflow polling resumes with at most one active request and one polling schedule

#### Scenario: Workflow read fails independently

- **WHEN** provider activity is healthy but the workflow read fails
- **THEN** the workflow retains its last valid state with an explicit error and provider activity remains usable
