# Spec Delta

## MODIFIED Requirements

### Requirement: Resumable exact-stage state

Persisted state SHALL identify each stage, artifact revision, provider session, and bounded outcome. Completed valid stages SHALL NOT be rerun; malformed output, provider failure, changed artifacts, and uncertain process outcomes SHALL fail closed without duplicate success records.

#### Scenario: Resume after provider failure

- **WHEN** a provider stage fails after earlier stages completed
- **THEN** retry preserves valid artifacts/evidence and resumes only the unresolved stage with exact session correlation

#### Scenario: Reconcile a vanished discovery session

- **WHEN** failed or uncertain discovery has a recorded session, the previous runner has ended, no vision artifact exists, and the operator explicitly requests `resume --reconcile`
- **THEN** the runner SHALL prove through CAO's structured active-session list that the recorded discovery session is absent before persisting and launching one unique replacement session
- **AND** an existing vision artifact, active recorded session, or active replacement session SHALL refuse reconciliation without launching or overwriting provider work
- **AND** an uncertain replacement launch SHALL retain its new exact session for ordinary resume rather than creating another replacement

#### Scenario: Reconcile a vanished synthesis session

- **WHEN** failed or uncertain synthesis has a recorded session, the previous runner has ended, no synthesis output exists, and the operator explicitly requests `resume --reconcile`
- **THEN** the runner SHALL prove through CAO's structured active-session list that the recorded session is absent before persisting and launching one unique replacement session
- **AND** completed artifacts, reviewer evidence, and historical run records SHALL be preserved
- **AND** an active or unprovable session SHALL refuse reconciliation without launching a provider
- **AND** an uncertain replacement launch SHALL retain its new exact session for ordinary resume rather than creating another replacement

#### Scenario: Record late replacement output without another prompt

- **WHEN** a replacement session fails because no valid JSON was available and its synthesis file appears afterward
- **THEN** ordinary resume SHALL validate the exact completed or idle replacement terminal, provider, worktree, and incarnation before recording the output
- **AND** it SHALL NOT send another provider prompt
- **AND** late output from any other session or failure SHALL NOT be adopted through this path
