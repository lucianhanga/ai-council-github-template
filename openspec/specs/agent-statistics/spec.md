# agent-statistics Specification

## Purpose

Provides trustworthy, repository-scoped agent and delivery summaries using exact run identity and observed evidence while keeping unknown health, gaps, censored durations, and unsupported metrics explicit.

## Requirements

### Requirement: Exact current and past run identity

Current runs SHALL match terminal ID, session, incarnation, and repository to CR2 records. Counts by explicit role and provider SHALL include Unknown categories without inferring roles from provider names.

#### Scenario: Terminal ID reused

- **WHEN** a terminal ID exists with a different incarnation
- **THEN** the old run is past/unavailable and never contributes to current counts

### Requirement: Separated run health

Current health SHALL distinguish processing, waiting, idle, completed, error, unknown, and unavailable states. CAO outage or unverified identity SHALL NOT become healthy, idle, or zero activity.

#### Scenario: CAO unavailable

- **WHEN** current terminal state cannot be read
- **THEN** run health and current counts are unavailable and exact past records remain visible

### Requirement: Duration coverage and censoring

Observed durations SHALL use valid first/last-seen timestamps. Current runs SHALL be marked right-censored at the observation cutoff, and averages SHALL disclose covered and censored counts and the exact cutoff.

#### Scenario: Current run is still active

- **WHEN** a run has no terminal completion evidence
- **THEN** its duration is censored rather than presented as a completed cycle time

### Requirement: Bounded observed parallelism

Explicit run observations SHALL retain only run ID, status, and timestamp with repository identity. Time-weighted parallelism SHALL use consecutive samples and expose gaps, coverage, and denominator; missing samples or outages SHALL NOT become zero concurrency.

#### Scenario: Observation gap

- **WHEN** two run samples exceed the allowed coverage interval
- **THEN** the gap is excluded or marked unknown rather than counted as zero parallel work

### Requirement: Supported delivery and integration evidence

Delivery throughput/velocity SHALL reuse CR3 frozen history without reinterpreting missing coverage. PR/CI outcomes, provider token usage, quota, and subscription cost SHALL be unavailable unless verified structured evidence exists.

#### Scenario: No PR/CI evidence

- **WHEN** only local run and history records exist
- **THEN** PR/CI and usage panels report unavailable rather than inferred success or zero

### Requirement: Confined bounded statistics reads

`GET /api/statistics` SHALL validate bounded run/observation records and use only the configured loopback CAO authority for current state. Reads SHALL NOT write history, contact GitHub, or expose credentials or raw output.

#### Scenario: Malformed observation

- **WHEN** one run observation is invalid
- **THEN** bounded diagnostics identify it without hiding unrelated valid current/history evidence

### Requirement: Accessible Statistics workspace

The dashboard SHALL add Statistics without replacing Workflow or existing views. Metric cards, role/provider/health tables, and described parallelism SVG/table SHALL render inert text, support keyboard/mobile use, and fail independently.

#### Scenario: Statistics read fails

- **WHEN** statistics data is unavailable
- **THEN** the view reports unknown metrics and other dashboard views remain usable

### Requirement: Ownership and verified acceptance

Run observations SHALL remain project-owned through updates/restarts. CR4 SHALL include deterministic model/transport/capture tests, real-browser chart/table/failure checks, strict OpenSpec validation, independent review, and explicit fixture evidence.

#### Scenario: Apply template update

- **WHEN** shared statistics files are updated
- **THEN** runs, observations, history, plans, credentials, and dirty worktrees remain unchanged
