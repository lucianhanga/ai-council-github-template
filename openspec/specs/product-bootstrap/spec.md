# product-bootstrap Specification

## Purpose

Turns a short application description into a reviewed architecture and local planning baseline through one resumable command, eliminating repetitive CAO, Git, run-link, review, and synthesis commands while preserving human approval.

## Requirements

### Requirement: One-command bounded inception

`./ai-council bootstrap` SHALL accept a bounded application name and description and run discovery and architecture with fixed built-in CAO profiles and providers. It SHALL write only confined product/architecture artifacts and workflow evidence without application implementation.

#### Scenario: Bootstrap a new application

- **WHEN** an operator supplies a small application description
- **THEN** the runner produces a bounded vision and architecture or an explicit failed/paused state without requiring interactive provider attachment

### Requirement: Automatic independent review evidence

The runner SHALL create separate Claude/Codex worktrees, launch fixed reviewer profiles, collect bounded structured findings, and record exact CR2 run/review links automatically. Kimi synthesis SHALL reference every reviewer finding exactly once and preserve disagreement.

#### Scenario: Complete independent review

- **WHEN** both reviewers finish successfully
- **THEN** the dashboard shows their exact runs/findings and a complete Kimi synthesis without manual Git, CAO, linking, or recording commands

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

### Requirement: Human approval remains explicit

The runner SHALL pause after synthesis for human architecture review and SHALL NOT approve its own output, publish GitHub objects, create commits on protected main, merge, or use unrestricted provider flags. Only an identified human approval of the exact synthesized revision SHALL unlock planning.

#### Scenario: Synthesis completes

- **WHEN** automated synthesis is available
- **THEN** the runner reports awaiting-approval and does not advance to planning until the operator approves that revision

### Requirement: Local planning preparation

After exact architecture approval, the runner SHALL create a bounded OpenSpec proposal and local dependency-plan preview with epics/features/tasks, dependencies, and milestones when supported. It SHALL leave final human plan approval and GitHub publication to the existing M3 controls.

#### Scenario: Prepare a backlog preview

- **WHEN** the synthesized architecture is human-approved
- **THEN** the Plan view contains a validated editable backlog preview with no GitHub mutation or automatic publication

### Requirement: Read-only dashboard progress

The existing Workflow view SHALL display current bootstrap stage, revision, provider/session status, bounded diagnostics, and approval requirements without exposing prompts, raw provider output, credentials, or internal tokens.

#### Scenario: Bootstrap is running or failed

- **WHEN** the dashboard reads bootstrap state
- **THEN** it distinguishes running, waiting-approval, complete, and failed stages while other dashboard views remain usable

### Requirement: Verified ownership and acceptance

The increment SHALL include deterministic model/Git/provider/transport/resume/API/browser tests, strict OpenSpec validation, independent review, updater preservation, and real Post-it Wall validation. Runtime state, credentials, existing reviews, plans, and dirty worktrees SHALL survive updates.

#### Scenario: Apply template update

- **WHEN** an existing project receives bootstrap files
- **THEN** project-owned artifacts, provider credentials, review evidence, runtime state, and dirty worktrees remain unchanged
