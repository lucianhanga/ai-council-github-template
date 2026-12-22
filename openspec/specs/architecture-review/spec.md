# architecture-review Specification

## Purpose

Provides an independent, exact-revision architecture council with structured findings, bounded synthesis, and human-owned resolution instead of treating one agent response as approval.

## Requirements

### Requirement: Exact-revision independent review

Each review SHALL bind a confined blueprint path and its exact SHA-256 content hash to independent Claude Code and Codex reviewer identities, separate worktrees, and linked exact CAO run records. Starting or recording a review for changed content SHALL create a new review revision rather than mutating prior findings.

#### Scenario: Blueprint changes during review

- **WHEN** the blueprint content changes after a reviewer was assigned
- **THEN** that reviewer is stale for the new content and no result is presented as current

### Requirement: Structured reviewer evidence

Each reviewer SHALL have an explicit pending, running, complete, failed, unavailable, or stale state. Complete findings SHALL include severity, evidence, artifact location, and exact review identity. Provider failure, missing output, or malformed findings SHALL NOT count as approval or a complete review.

#### Scenario: Reviewer unavailable

- **WHEN** Claude Code or Codex cannot produce a valid result
- **THEN** the review is incomplete and the missing reviewer is identified explicitly

### Requirement: Bounded independent synthesis

Kimi synthesis SHALL summarize agreement, disagreement, and unresolved findings from both reviewers without inventing consensus or silently discarding minority findings. Synthesis SHALL be marked incomplete whenever a required reviewer is missing, stale, failed, or malformed.

#### Scenario: Material disagreement

- **WHEN** reviewers disagree on a material architecture issue
- **THEN** synthesis preserves both positions and requires human escalation rather than choosing a winner automatically

### Requirement: Two-round and human-resolution limits

A blueprint revision SHALL have at most two review rounds. A material disagreement, provider failure after the final round, or unresolved escalation SHALL remain unresolved until an identified human records a decision with timestamp and rationale. No agent state SHALL become human approval.

#### Scenario: Third review round requested

- **WHEN** two rounds are already recorded and a third is requested for the same blueprint revision
- **THEN** the request is refused and human resolution is required

#### Scenario: Human resolves disagreement

- **WHEN** an identified human records a decision and rationale for the exact review revision
- **THEN** that decision is shown as human-owned without changing the original reviewer evidence

### Requirement: Confined accessible review presentation

Review reads SHALL be bounded and confined to project-owned review records. The dashboard SHALL add an accessible Review view while preserving Workflow as default and Agents/Progress/Backlog behavior. Findings and diagnostics SHALL render as text, and provider/read failures SHALL NOT suppress unrelated views.

#### Scenario: Hostile finding text

- **WHEN** a finding contains markup or a link outside the approved canonical references
- **THEN** the dashboard renders inert text and does not create an arbitrary link

### Requirement: Ownership and run provenance

Review records SHALL remain project-owned and survive template updates. Shared utilities, dashboard files, and tests SHALL propagate without overwriting review history or dirty worktrees. Reviewer and synthesis records SHALL use CR2 exact-run links for provenance without granting launch, publication, or merge authority.

#### Scenario: Apply template update

- **WHEN** an existing project applies a newer template
- **THEN** shared review files update while review history, runtime state, and uncommitted work remain untouched

### Requirement: Verified architecture-council acceptance

M2 SHALL include deterministic schema/runtime/route tests, independent-provider and synthesis regressions, real-browser accessibility and failure checks, strict OpenSpec validation, independent implementation review, and a disposable exact-revision council smoke before integration.

#### Scenario: Disposable architecture council

- **WHEN** Claude Code and Codex review the same disposable blueprint, Kimi synthesizes their actual findings, and a material disagreement is escalated
- **THEN** the dashboard shows exact-revision evidence and human resolution without inventing approval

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

### Requirement: Exact no-redispatch reviewer recovery

Reviewer recovery SHALL adopt a late structured artifact only after proving the original exact run and stable current content. Recovery SHALL NOT launch a replacement reviewer or resend a completed review prompt to repair output formatting.

#### Scenario: Late reviewer artifact is adopted without another provider call

- **WHEN** a failed artifact read is followed by a valid bounded file from the exact completed or idle original reviewer run
- **THEN** ordinary resume records that exact content and continues without launching, resuming, or messaging a provider

#### Scenario: Missing or unverifiable reviewer evidence fails closed

- **WHEN** the artifact is absent, malformed, partial, oversized, symlinked, unstable, from another review, or bound to mismatched terminal/session/incarnation/provider/worktree evidence
- **THEN** no findings or artifact hash are recorded and no original review prompt is resent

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
