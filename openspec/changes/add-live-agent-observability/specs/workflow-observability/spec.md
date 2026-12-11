# Spec Delta

## ADDED Requirements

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
