# Spec Delta

## MODIFIED Requirements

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
