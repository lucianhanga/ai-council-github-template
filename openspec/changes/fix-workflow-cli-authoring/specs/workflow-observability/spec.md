# workflow-observability Delta

## ADDED Requirements

### Requirement: Workflow command-line authoring

The workflow CLI SHALL bind initialization to the exact requested OpenSpec change and SHALL distinguish omitted optional values from explicitly supplied empty values when editing stages and checks.

#### Scenario: Initialize a focused change

- **WHEN** an operator runs `init --change <name>`
- **THEN** the manifest project metadata stores exactly `<name>`

#### Scenario: Clear optional values deliberately

- **WHEN** an operator supplies an empty owner, session, artifact list, check command, or evidence
- **THEN** the corresponding stored value is cleared, while omitting that option preserves its previous value
