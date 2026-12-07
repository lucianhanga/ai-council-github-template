# workflow-observability Delta

## ADDED Requirements

### Requirement: Dashboard entry-point compatibility

The dashboard CLI SHALL support both direct script execution and module execution from the repository checkout. Both forms SHALL resolve all council imports before reaching the existing credential validation, without starting a server when required credentials are absent.

#### Scenario: Validate required credentials

- **WHEN** an operator invokes either `python3 tools/council_dashboard.py` or `python3 -m tools.council_dashboard` without required credentials
- **THEN** both commands reach the same explicit credential requirement rather than an import failure, and neither starts a server
