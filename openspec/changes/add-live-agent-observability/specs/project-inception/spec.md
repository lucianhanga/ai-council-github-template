# Spec Delta

## ADDED Requirements

### Requirement: Exact late-artifact recovery

When a failed or uncertain provider stage has no recorded artifact hash but its expected artifact appears later, the workflow SHALL adopt that artifact only after proving the exact provider, session, incarnation, working directory, terminal status, and bounded current content. Adoption SHALL NOT send another provider prompt.

#### Scenario: Late artifact is adopted without another provider call

- **WHEN** a failed artifact stage has a recorded session and the exact completed or idle provider has subsequently written a regular, confined, bounded artifact
- **THEN** the workflow records its current content hash and continues without launching, resuming, or messaging a provider

#### Scenario: Late artifact cannot be verified

- **WHEN** the artifact is missing, changed, oversized, symlinked, or its provider/session/incarnation/working-directory evidence is unavailable or mismatched
- **THEN** adoption fails closed without recording a hash or issuing another provider request

#### Scenario: Existing artifact identity remains immutable

- **WHEN** an artifact already has a recorded hash
- **THEN** late recovery SHALL NOT replace it with different content or bypass the existing stale-artifact validation
