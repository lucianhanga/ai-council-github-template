# workflow-observability Specification

## Purpose

Gives the operator one accessible, read-only workflow view of stages, CAO activity, handoffs, decision gates, and quality checks without creating another source of truth.

## Requirements

### Requirement: Validated workflow read model

The system SHALL store visualization state in a versioned JSON manifest containing stage, handoff, gate, and quality-check references. Validation SHALL reject invalid transitions, self-links, dependency cycles, missing artifact references, and stale approval revisions.

#### Scenario: Reject an invalid manifest

- **WHEN** a manifest contains a dependency cycle or an approval hash that no longer matches its artifact
- **THEN** validation fails with an actionable error and the dashboard does not present that state as approved

### Requirement: Complete workflow visualization

The dashboard SHALL display all manifest stages and their owners, artifacts, revisions, CAO session references, handoffs, decision gates, and quality checks. It SHALL also display current CAO terminal provider, model, status, worktree, and latest available output. Polling SHALL prune browser node state for manifest entries that were removed, preserve surviving native disclosure/focus state, and create fresh state if an entry is later re-added.

#### Scenario: Inspect an implementation agent

- **WHEN** an operator expands a CAO terminal node
- **THEN** the node shows its current status, worktree, latest text output, and protected follow-up form

#### Scenario: Manifest entry removed and re-added

- **WHEN** polling removes a manifest entry and a later response re-adds it
- **THEN** the removed browser node is pruned, unrelated surviving expansion/focus remains stable, and the re-added node does not resurrect stale expansion state

### Requirement: Honest and confined presentation

The dashboard SHALL render agent output as text, expose stale/error/truncated states, and SHALL NOT infer approval from artifact presence or successful agent completion. It SHALL NOT serve arbitrary repository files.

#### Scenario: Unavailable or incomplete output

- **WHEN** CAO output is unavailable, stale, or truncated
- **THEN** the dashboard displays that condition instead of claiming a complete successful result

### Requirement: Existing interaction and security controls

The dashboard SHALL preserve the existing CAO bearer authentication, loopback Host/Origin checks, action-token validation, bounded proxy requests, and follow-up message behavior. It SHALL NOT add terminal/session deletion controls.

#### Scenario: Protected follow-up

- **WHEN** an operator submits a follow-up through an expanded terminal node
- **THEN** the existing protected proxy delivers it to the selected CAO terminal without exposing the token

### Requirement: Workflow command-line authoring

The workflow CLI SHALL bind initialization to the exact requested OpenSpec change and SHALL distinguish omitted optional values from explicitly supplied empty values when editing stages and checks.

#### Scenario: Initialize a focused change

- **WHEN** an operator runs `init --change <name>`
- **THEN** the manifest project metadata stores exactly `<name>`

#### Scenario: Clear optional values deliberately

- **WHEN** an operator supplies an empty owner, session, artifact list, check command, or evidence
- **THEN** the corresponding stored value is cleared, while omitting that option preserves its previous value

### Requirement: Dashboard entry-point compatibility

The dashboard CLI SHALL support both direct script execution and module execution from the repository checkout. Both forms SHALL resolve all council imports before reaching the existing credential validation, without starting a server when required credentials are absent.

#### Scenario: Validate required credentials

- **WHEN** an operator invokes either `python3 tools/council_dashboard.py` or `python3 -m tools.council_dashboard` without required credentials
- **THEN** both commands reach the same explicit credential requirement rather than an import failure, and neither starts a server

### Requirement: Bounded lifecycle event history

The dashboard SHALL expose a bounded chronological history of lifecycle submissions, state transitions, recovery, failures, and completion with exact timestamps and evidence references. Event history SHALL NOT contain prompts, raw terminal output, credentials, or unbounded diagnostics.

#### Scenario: Inspect lifecycle progress

- **WHEN** a lifecycle job is accepted, executes, waits, recovers, fails, or completes
- **THEN** the operator can inspect ordered timestamped events instead of one unchanged status value

#### Scenario: Event history remains bounded

- **WHEN** a job produces repeated progress updates or restarts
- **THEN** history retains its configured bounds and malformed records fail closed without hiding unrelated jobs

### Requirement: Exact incremental provider activity

The dashboard SHALL read provider output through bounded byte ranges from CAO's append-only terminal log using the exact current terminal/session/incarnation identity. It SHALL preserve browser offsets across reads, reset identity when a run is replaced, render output as text, and not persist another transcript.

#### Scenario: Follow new provider output

- **WHEN** an operator opens a current agent's live activity
- **THEN** newly available byte ranges appear chronologically without duplicating or replacing earlier visible chunks

#### Scenario: Terminal identity or availability changes

- **WHEN** a terminal is replaced, its exact identity changes, or its output becomes unavailable
- **THEN** the view marks that state and never appends bytes from a different incarnation or claims the cached output is complete

### Requirement: Accessible live activity controls

Live activity SHALL provide keyboard-accessible agent selection, pause/follow controls, textual progress and communication states, responsive layouts, and visible focus. It SHALL disclose when token usage or complete historical output is unavailable instead of inventing those metrics.

#### Scenario: Pause and resume output

- **WHEN** an operator pauses or resumes following live output using only the keyboard
- **THEN** the control state is clear, incoming text is preserved, and scroll position never overrides the operator's choice

#### Scenario: Token usage is unavailable

- **WHEN** the provider or CAO exposes no structured token-usage evidence
- **THEN** the view identifies the visible text as output chunks rather than token counts or a complete transcript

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
