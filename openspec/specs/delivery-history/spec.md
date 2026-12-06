# delivery-history Specification

## Purpose

Builds trustworthy, repository-scoped delivery history from explicit complete snapshots and presents progress, scope, and corrections without turning missing observations into zero activity.

## Requirements

### Requirement: Bounded privacy-preserving observations

Each observation SHALL come from a complete valid snapshot and contain stable item IDs, status, iteration, numeric estimate, counts, and timestamp. Titles, links, prompts, output, and credentials SHALL NOT be retained.

#### Scenario: Capture complete snapshot

- **WHEN** an operator captures a complete repository snapshot
- **THEN** a versioned observation stores only bounded delivery facts and stable item metadata

### Requirement: Atomic idempotent capture

Observation identity SHALL bind repository, project, observation time, and content hash. Repeated identical capture SHALL be a no-op; writes SHALL use confinement, locking, fsync, atomic replacement, 0700 directories, and 0600 files.

#### Scenario: Repeat identical capture

- **WHEN** the same snapshot is captured twice
- **THEN** one observation exists and its bytes remain unchanged

### Requirement: Bounded retention and explicit purge

The system SHALL identify observations older than 90 days and keep no more than the configured bounded maximum. Deletion SHALL occur only through an explicit purge command with a valid cutoff or retention request; failed collection SHALL NOT delete history.

#### Scenario: Purge expired observations

- **WHEN** an operator explicitly purges observations before a supplied UTC cutoff
- **THEN** only confined expired regular files are removed and remaining history is preserved

### Requirement: Complete cutoff and baseline coverage

Historical reads SHALL identify the selected iteration and expose baseline, cutoff, observation coverage, and gaps. Missing baselines, incomplete cutoffs, and collection outages SHALL remain unknown rather than zero.

#### Scenario: No baseline exists

- **WHEN** history begins after the selected iteration started
- **THEN** the model marks the baseline missing instead of inventing initial scope

### Requirement: Truthful count-based progress

Burndown SHALL show remaining counts, burn-up SHALL show done and total scope, throughput SHALL count observed done transitions, and velocity SHALL use frozen cutoff snapshots with explicit time denominators.

#### Scenario: Scope grows

- **WHEN** a later complete observation adds an item
- **THEN** burn-up separates total scope from completed counts and burndown does not imply backward progress

### Requirement: Corrections and estimate coverage

The model SHALL expose additions, removals, reopen transitions, and estimate changes. Numeric point metrics SHALL require explicit estimate configuration and complete numeric coverage; otherwise points SHALL be unavailable with a reason.

#### Scenario: Done item reopens

- **WHEN** an item changes from done to another status in a later observation
- **THEN** a reopen event is visible and throughput does not double-count its earlier completion

### Requirement: Confined accessible history presentation

`GET /api/history` SHALL use bounded confined reads and an optional exact iteration query without writes or network calls. The History view SHALL provide descriptive SVG charts, equivalent accessible tables, textual status, keyboard/responsive controls, and independent failures.

#### Scenario: History read fails

- **WHEN** history storage is malformed or unavailable
- **THEN** diagnostics remain visible without suppressing Workflow, Plan, Progress, Backlog, Agents, or Review

### Requirement: Ownership and verified acceptance

History SHALL remain project-owned through updates and restarts. CR3 SHALL include deterministic model/API/retention tests, real-browser chart/table and failure coverage, strict OpenSpec validation, independent review, and live fixture capture/restart evidence.

#### Scenario: Apply template update

- **WHEN** shared history files are updated
- **THEN** observations, snapshots, runtime state, documents, and dirty worktrees remain untouched
