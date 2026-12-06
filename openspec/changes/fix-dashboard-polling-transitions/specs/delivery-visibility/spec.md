# delivery-visibility Delta

## MODIFIED Requirements

### Requirement: Accessible and independent presentation

The dashboard SHALL preserve Workflow as default and add accessible Progress and Backlog views using native controls, responsive layouts, text-only untrusted content, visible focus, and independent polling/error state. Workflow, CAO, and delivery failures SHALL NOT suppress one another. Polling SHALL leave polite Progress/Backlog live-region DOM text unchanged when the displayed text is unchanged, and SHALL update it for fresh errors, recovery, and other meaningful text transitions.

#### Scenario: Malicious issue title

- **WHEN** an issue title contains HTML or script markup
- **THEN** it is rendered as text and no executable element is created

#### Scenario: GitHub outage while CAO is healthy

- **WHEN** delivery data is stale or unavailable
- **THEN** Workflow and CAO terminals continue to render, while delivery shows its actual freshness/error

#### Scenario: Unchanged polling result

- **WHEN** repeated polling produces the same Progress/Backlog status text
- **THEN** the live-region nodes are not rewritten or re-announced, but a fresh error or recovery text still produces an update
