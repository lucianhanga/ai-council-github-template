# agent-workspaces Specification

## Purpose

Makes current and past CAO work inspectable and actionable through explicit run-to-issue/change links and safe exact-run dialogue without giving the dashboard autonomous launch or GitHub authority.

## Requirements

### Requirement: Explicit exact-run linking

The system SHALL record repository, issue/change references, terminal, session, incarnation, role, provider/model, worktree, and first/last-seen timestamps in a versioned run record. Linking SHALL verify the current CAO identity and repository; role SHALL be explicitly supplied rather than inferred from provider or model.

#### Scenario: Stale or reused terminal

- **WHEN** an operator links a terminal whose current session incarnation differs from the displayed run
- **THEN** linking fails closed and does not overwrite the previous run record

#### Scenario: Cross-repository worktree

- **WHEN** the reported worktree resolves outside the current repository's allowed worktree roots
- **THEN** the record is rejected rather than associating another repository's work

### Requirement: Current and past work

The dashboard SHALL distinguish current runs from past runs by exact terminal/session/incarnation identity and SHALL retain bounded record metadata after a run ends. It SHALL NOT infer completion from agent-writable metadata or retain raw prompt/transcript history by default.

#### Scenario: Terminal is replaced

- **WHEN** a terminal ID is reused with a new session incarnation
- **THEN** the previous record remains past work and the new incarnation is not treated as the same run

#### Scenario: Agent is unavailable

- **WHEN** CAO no longer reports a recorded terminal
- **THEN** the record appears as past or unavailable with its last-seen time instead of current healthy activity

### Requirement: Confined run reads

Run-record reads SHALL use bounded project-owned runtime files and confined paths. Dashboard GET requests SHALL NOT invoke GitHub, mutate run records, launch agents, or expose arbitrary repository files or credentials.

#### Scenario: Malformed run record

- **WHEN** a record is malformed, oversized, or contains an invalid link/path
- **THEN** the dashboard reports a bounded record error without serving its contents or blocking unrelated views

### Requirement: Exact-run dialogue outcomes

The UI SHALL distinguish unsent draft, submission in progress, accepted-not-observed, observed, refused, and delivery-uncertain states. Ask/guide and answer actions SHALL use current exact-run prechecks, preserve unsent drafts, and never automatically retry uncertain delivery.

#### Scenario: Provider does not support answer detection

- **WHEN** an operator uses a provider without verified waiting-for-answer detection, including current Kimi installations
- **THEN** answer intent is identified as unsupported rather than inferred from output

#### Scenario: Uncertain upstream response

- **WHEN** the upstream outcome is unknown or CAO does not confirm a dispatch boundary
- **THEN** the UI marks delivery uncertain, preserves the message, and requires reconciliation before another attempt

### Requirement: Accessible agent workspace view

The dashboard SHALL add an accessible Agents view while preserving Workflow as default and existing Progress/Backlog views. It SHALL render untrusted values as text, provide visible focus and responsive controls, and isolate run-read failures from Workflow, CAO, and delivery polling.

#### Scenario: Independent delivery outage

- **WHEN** delivery data is unavailable but CAO and run records are healthy
- **THEN** Agents remains usable and delivery independently reports its error

### Requirement: Ownership and future automation contract

Run records SHALL remain project-owned and survive template updates. Template-managed utilities, dashboard files, and tests SHALL propagate without overwriting run history or dirty worktrees. The run record SHALL contain the exact identity required by later M5 automation without granting that automation launch authority in this change.

#### Scenario: Apply template update

- **WHEN** an existing project applies a newer template
- **THEN** shared CR2 files update while run records, project configuration, and uncommitted work remain untouched

### Requirement: Verified agent-workspace acceptance

CR2 SHALL include deterministic schema/runtime/route tests, provider-specific dialogue regressions, real-browser accessibility and failure checks, independent review, strict OpenSpec validation, and a disposable exact-run smoke before integration.

#### Scenario: Exact-run disposable smoke

- **WHEN** a reviewer links a disposable issue/change to a real CAO run, replaces its incarnation, and exercises safe and uncertain dialogue
- **THEN** identity/current/past behavior and message outcomes match the recorded evidence without credential or raw-transcript disclosure
