# Spec Delta

## ADDED Requirements

### Requirement: Host provisioning entry point

The launcher SHALL expose a bounded host-side `provision` entry point for preview, apply, status, and reconcile without adding provider, dashboard, browser, or protected-main authority. Invalid arguments SHALL fail before GitHub or provider mutation.

#### Scenario: Preview provisioning

- **WHEN** an operator invokes `provision` with a complete valid request and no apply flag
- **THEN** the launcher runs only the host provisioning preview and emits no remote mutation

#### Scenario: Invalid provisioning invocation

- **WHEN** provisioning arguments are unknown, duplicated, conflicting, malformed, or incomplete
- **THEN** the launcher rejects them before cloning, contacting providers, or changing GitHub resources
