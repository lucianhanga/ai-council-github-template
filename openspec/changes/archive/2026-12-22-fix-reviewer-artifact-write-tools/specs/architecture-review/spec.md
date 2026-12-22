# Spec Delta

## MODIFIED Requirements

### Requirement: Terminal-independent reviewer artifacts

Claude/Codex findings SHALL be requested as bounded, review-specific structured files from the original review turn and adopted only with exact review and run provenance. Each reviewer SHALL receive the narrow native file-write capability required to create that artifact inside its isolated review worktree, without shell or unrestricted tool authority. Terminal output SHALL NOT be parsed as reviewer findings.

#### Scenario: Native structured findings preserve content

- **WHEN** the original reviewer writes valid bounded JSON containing Unicode and the allowed number and size of findings
- **THEN** the exact content is validated and recorded for the current review and run without relying on terminal rendering

#### Scenario: Reviewer can create the required native artifact

- **WHEN** Claude Code or Codex is launched for an independent bootstrap review
- **THEN** its explicit tool policy permits native file creation while preserving read/search and CAO MCP access and granting neither shell nor unrestricted tool access

#### Scenario: Terminal-formatted findings are not evidence

- **WHEN** terminal output contains plausible JSON affected by ANSI controls, wrapping, mixed text, or truncation but no valid structured artifact exists
- **THEN** the reviewer remains incomplete and no terminal-derived or partial findings are recorded
