# Spec Delta

## ADDED Requirements

### Requirement: Exact-revision artifact inspection

The dashboard SHALL provide an on-demand, read-only view of a review artifact only when the requested review exists and the confined regular file's current SHA-256 hash matches the reviewed hash. Reads SHALL be valid UTF-8 text bounded to 1 MiB and SHALL NOT grant artifact mutation or approval authority.

#### Scenario: Operator reads the reviewed architecture

- **WHEN** an operator opens an artifact for an existing review whose current content matches its recorded hash
- **THEN** the dashboard presents the exact artifact text as inert content with its reviewed identity

#### Scenario: Artifact cannot be verified

- **WHEN** a review is unknown, its artifact is missing, stale, non-regular, outside the project, invalid UTF-8, or larger than 1 MiB
- **THEN** the read fails without returning artifact content or silently substituting another revision

### Requirement: Informative accessible review summaries

Collapsed review cards SHALL expose reviewer completion, finding count, synthesis status, and human-resolution state without requiring expansion. Waiting-approval bootstrap state SHALL provide a direct Review link, and reviewer/finding headings SHALL retain sequential semantic levels.

#### Scenario: Review outcomes are visible before expansion

- **WHEN** a review has two completed reviewers, a complete synthesis, and no human resolution
- **THEN** its collapsed summary identifies both completions, the finding count, completed synthesis, and pending human resolution

#### Scenario: Architecture approval is pending

- **WHEN** bootstrap is waiting for architecture approval
- **THEN** Workflow provides a direct link to the relevant Review view without granting approval through that link

### Requirement: Stable review reading during polling

Unchanged review payloads SHALL preserve existing review-body DOM nodes, text selection, disclosure state, and focus during polling. Changed payloads SHALL update the corresponding review without discarding valid historical evidence.

#### Scenario: Operator reads a long finding during polling

- **WHEN** an operator selects review text or focuses a disclosure and an identical review payload arrives
- **THEN** the selected text, DOM identity, disclosure state, and focus remain intact

#### Scenario: Review evidence changes during polling

- **WHEN** a review payload changes
- **THEN** the affected summary and body reflect the new evidence while other views remain available
