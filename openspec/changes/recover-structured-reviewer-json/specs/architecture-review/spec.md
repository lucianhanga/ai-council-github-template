# Spec Delta

## ADDED Requirements

### Requirement: Terminal-independent reviewer artifacts

Claude/Codex findings SHALL be requested as bounded, review-specific structured files from the original review turn and adopted only with exact review and run provenance. Terminal output SHALL NOT be parsed as reviewer findings.

#### Scenario: Native structured findings preserve content

- **WHEN** the original reviewer writes valid bounded JSON containing Unicode and the allowed number and size of findings
- **THEN** the exact content is validated and recorded for the current review and run without relying on terminal rendering

#### Scenario: Terminal-formatted findings are not evidence

- **WHEN** terminal output contains plausible JSON affected by ANSI controls, wrapping, mixed text, or truncation but no valid structured artifact exists
- **THEN** the reviewer remains incomplete and no terminal-derived or partial findings are recorded

### Requirement: Exact no-redispatch reviewer recovery

Reviewer recovery SHALL adopt a late structured artifact only after proving the original exact run and stable current content. Recovery SHALL NOT launch a replacement reviewer or resend a completed review prompt to repair output formatting.

#### Scenario: Late reviewer artifact is adopted without another provider call

- **WHEN** a failed artifact read is followed by a valid bounded file from the exact completed or idle original reviewer run
- **THEN** ordinary resume records that exact content and continues without launching, resuming, or messaging a provider

#### Scenario: Missing or unverifiable reviewer evidence fails closed

- **WHEN** the artifact is absent, malformed, partial, oversized, symlinked, unstable, from another review, or bound to mismatched terminal/session/incarnation/provider/worktree evidence
- **THEN** no findings or artifact hash are recorded and no original review prompt is resent
