# Spec Delta

## ADDED Requirements

### Requirement: Host credential-broker entry point

The launcher SHALL expose a bounded host-side `github-app` entry point for preview, registration, adoption, installation verification, doctor, activation, rotation, revocation, reinstall, and PAT fallback operations. It SHALL NOT invoke providers, expose browser credential actions, or grant protected-main or delegated-merge authority.

#### Scenario: Preview App onboarding

- **WHEN** an operator invokes a complete supported `github-app` request without its explicit apply/confirm option
- **THEN** the launcher performs only local validation and displays the intended authority and custody operations without remote or configuration mutation

#### Scenario: Invalid credential-broker invocation

- **WHEN** arguments are unknown, duplicated, conflicting, malformed, or incomplete
- **THEN** the launcher rejects them before contacting GitHub, reading a key, invoking a provider, or changing repository configuration

#### Scenario: Credential maintenance remains host-only

- **WHEN** an operator explicitly requests activation, rotation, revocation, reinstall, or PAT acceptance
- **THEN** only the fixed host controller performs the verified operation and returns sanitized identity/status evidence
