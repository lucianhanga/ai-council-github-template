# dependency-planning Specification

## Purpose

Lets an operator turn an approved architecture into a validated local backlog, approve an exact preview revision, and inspect publication operations without giving the dashboard GitHub write access.

## Requirements

### Requirement: Stable editable work items

The system SHALL create, edit, and delete bounded work items with stable unique keys, titles, descriptions, kinds, priorities, optional parents, dependency lists, and an optional planned milestone. Each mutation SHALL preserve unrelated valid items and milestones.

#### Scenario: Operator creates a feature

- **WHEN** an operator submits a new unique feature with a title, dependencies, and milestone
- **THEN** the plan retains the exact fields and stable key for later edits and previews

### Requirement: Dependency and hierarchy integrity

Every parent or dependency reference SHALL identify an existing key. Self-links, duplicate keys, duplicate references, parent cycles, and blocked-by cycles SHALL be rejected without changing the stored plan.

#### Scenario: Dependency cycle

- **WHEN** an edit would make two items block each other
- **THEN** the edit is refused and the previous valid plan remains unchanged

### Requirement: Atomic revision-safe mutations

Each plan revision SHALL be derived from the complete work-item content. Mutations SHALL require the caller's base revision, use locked atomic replacement, and refuse stale revisions or concurrent lost updates.

#### Scenario: Two browser tabs edit the plan

- **WHEN** one tab saves after another tab has changed the same base revision
- **THEN** the second save receives a conflict and its unsaved input remains available

### Requirement: Exact-revision human approval

Approval SHALL require a current valid plan revision, an identified human approver, and a timestamp. Any content edit SHALL make earlier approval stale; provider identities and stale approvals SHALL NOT authorize publication.

#### Scenario: Edit after approval

- **WHEN** an approved plan is edited
- **THEN** the prior approval remains attributable to its old revision and the current plan is not approved

### Requirement: Guarded bounded planning API

Planning mutations SHALL require loopback host/origin checks and the independent dashboard action token. Reads and writes SHALL enforce exact routes, exact JSON fields, body/collection/string limits, confined paths, and bounded diagnostics.

#### Scenario: Unauthorized mutation

- **WHEN** a request lacks a valid origin, action token, or base revision
- **THEN** no plan bytes change and the response identifies the refusal

### Requirement: Accessible planning workspace

The dashboard SHALL provide a visible Plan view for work-item and milestone create, edit, delete, assignment, approval, validation errors, and preview while preserving Workflow as default and existing views. Polling SHALL NOT overwrite dirty editor input, and controls SHALL support keyboard, responsive layout, visible focus, and textual status.

#### Scenario: Polling while editing

- **WHEN** new plan state arrives while an operator has unsaved changes
- **THEN** the editor preserves the draft and announces the conflict instead of silently replacing it

#### Scenario: Operator plans a milestone

- **WHEN** an operator creates a milestone and assigns a work item to it
- **THEN** both controls show the stable milestone relationship and the exact changed plan revision before approval

### Requirement: No-write publication preview

A preview SHALL return validated milestone operations followed by dependency-ordered issue, parent, and blocked-by operations bound to the exact plan revision. Preview and approval SHALL NOT contact GitHub or claim that publication occurred.

#### Scenario: Preview a valid plan

- **WHEN** an operator requests a preview containing a milestone and assigned issue
- **THEN** the dashboard displays the milestone before its issue and the exact revision without a network write or success publication message

### Requirement: Ownership and verified acceptance

Plan state and approval history SHALL remain project-owned through template updates. The increment SHALL include deterministic model/API/concurrency tests, real-browser interaction and failure coverage, strict OpenSpec validation, independent review, and a live operator smoke.

#### Scenario: Apply template update

- **WHEN** an existing project receives the planning utility and UI
- **THEN** its plan, approval metadata, runtime records, documents, and dirty worktrees remain unchanged

### Requirement: Stable editable milestones

The system SHALL create, edit, and delete bounded milestones with stable unique keys, titles, descriptions, optional ISO calendar due dates, and open state. Milestone and assignment mutations SHALL use the same locked base-revision checks and exact-revision human approval as work items.

#### Scenario: Edit after approval

- **WHEN** a milestone or item assignment changes after approval
- **THEN** the complete plan revision changes and the previous approval becomes stale

### Requirement: Milestone reference integrity

Every item milestone reference SHALL identify an existing planned milestone. Duplicate milestone keys, malformed dates, missing references, and deletion of an assigned milestone SHALL be rejected without changing stored content.

#### Scenario: Delete an assigned milestone

- **WHEN** an operator deletes a milestone still referenced by a work item
- **THEN** the mutation is refused and the previous valid plan remains unchanged

### Requirement: Compatible explicit migration

A stored plan without milestone fields SHALL load with no milestones and no item assignments rather than inventing release data. If normalization changes its content revision, existing approval SHALL become stale and require explicit human reapproval before publication.

#### Scenario: Open an existing pre-milestone plan

- **WHEN** a valid existing plan has no milestone collection or item milestone fields
- **THEN** its work items remain intact, milestone controls are empty, and publication follows the normalized exact approval revision
