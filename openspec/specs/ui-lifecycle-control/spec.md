# ui-lifecycle-control Specification

## Purpose

Lets operators initiate and approve repository lifecycle work from the dashboard without weakening the existing provider, evidence, credential, or protected-branch controls.

## Requirements

### Requirement: Durable bounded lifecycle jobs

Dashboard initiation SHALL run through a bounded server-side job controller with one active job per repository, persistent stage/status/recovery identity, and no prompts, credentials, or raw transcripts in job records. Restart and repeated requests SHALL NOT duplicate an active or completed job.

#### Scenario: Start a bootstrap from the dashboard

- **WHEN** an operator supplies a bounded application name and description and confirms bootstrap initiation
- **THEN** the server starts one background job and returns its identity without holding the HTTP request open for provider completion

#### Scenario: Restart during provider work

- **WHEN** the dashboard process restarts while a job is active or completed
- **THEN** the persisted job and exact provider session remain correlated and no duplicate provider launch occurs

### Requirement: Exact human approval and confirmation

Dashboard approval SHALL require the existing action token, loopback Host/Origin checks, an identified human approver, and the exact current vision, architecture, plan, implementation, or PR evidence. Provider completion SHALL NOT count as human approval.

#### Scenario: Approve architecture from the dashboard

- **WHEN** synthesis is complete and the operator confirms the exact review with name and rationale
- **THEN** the server records that exact human decision before permitting planning

#### Scenario: Stale approval evidence

- **WHEN** the artifact, plan, implementation, or PR revision changes before confirmation
- **THEN** the approval or execution is refused without mutation

### Requirement: Guarded lifecycle execution and recovery

Dashboard actions SHALL support bootstrap run/resume/reconcile, approved plan publication, eligible implementation, independent review, and PR creation/merge using the same validators and recovery rules as their CLI equivalents. Each action SHALL have explicit eligibility, bounded outcomes, and exact-run correlation.

#### Scenario: Execute an approved plan item

- **WHEN** an eligible published item is selected for implementation and the operator confirms its exact issue and change
- **THEN** the server launches the isolated implementation job without rerunning completed stages

#### Scenario: Merge a verified pull request

- **WHEN** a PR has the exact intended head, all required checks pass, and the operator confirms the merge
- **THEN** the server performs only that authorized merge and reports the resulting identity

### Requirement: Authority and credential boundaries

Browser code and provider processes SHALL NOT receive GitHub read/write tokens, host-broker capabilities, unrestricted provider flags, terminal/session deletion, or protected-branch bypass authority. Publication and merge SHALL use only existing host-side credentials and explicit human confirmation. The dashboard SHALL run separately from provider processes and provider login volumes, and broker discovery metadata SHALL NOT be writable by providers.

#### Scenario: Provider attempts to obtain host-action authority
- **WHEN** a provider inspects its environment, mounted files, process environment, or repository runtime
- **THEN** no reusable host-broker capability or broker peer credential is available, and provider-writable metadata cannot redirect host operations

#### Scenario: Browser attempts to supply a credential or bypass

- **WHEN** a request contains a credential, unrestricted flag, terminal deletion, arbitrary upstream, or protected-branch override
- **THEN** it is rejected without being read into job state or executed

### Requirement: Accessible actionable lifecycle presentation

Every dashboard view SHALL expose its purpose, current state, attention condition, and available next action as readable text with visible focus and responsive controls. Lifecycle states SHALL include eligibility, submission, running, waiting-approval, failure, uncertainty, and completion. Ineligible or duplicate actions SHALL be refused without clearing unrelated evidence or operator drafts.

#### Scenario: Understand the current view

- **WHEN** an operator opens Workflow, Plan, Progress, History, Backlog, Agents, Activity, Review, or Statistics
- **THEN** the view identifies its purpose, current state, anything requiring attention, and any available next action without requiring knowledge of internal stage or job identifiers

#### Scenario: Read a bootstrap failure

- **WHEN** bootstrap discovery or another lifecycle stage fails
- **THEN** the current-work panel presents a plain-language cause, the exact selectable diagnostic, the current stage, and the recommended recovery action in readable wrapped text

#### Scenario: Distinguish current work from previous attempts

- **WHEN** one operation has repeated failed or completed attempts
- **THEN** the current attempt and its required action remain visually distinct from older attempts and their collapsible event history

#### Scenario: Announce a meaningful state change

- **WHEN** polling observes a new failure, recovery, or other meaningful status transition
- **THEN** the view announces the new text without repeatedly announcing unchanged content, moving keyboard focus, or relying on color alone

#### Scenario: Action cannot proceed

- **WHEN** an operator requests an action for which its evidence is missing, stale, already running, or already complete
- **THEN** the control reports the refusal without launching work or hiding the existing workflow and review data
