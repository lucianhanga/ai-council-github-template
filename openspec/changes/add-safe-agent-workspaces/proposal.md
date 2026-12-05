# Proposal

## Why

The dashboard shows live CAO terminals, but it cannot reliably associate an exact run with its repository, issue, OpenSpec change, or role. Current and past work are indistinguishable, and provider-neutral follow-up wording can mislead operators about what was sent, accepted, or observed. CR2 makes agent work inspectable and actionable without adding autonomous launch or GitHub writes.

## What Changes

- Add a versioned, project-owned run-record contract with repository, issue/change, terminal, session, incarnation, role, provider/model, worktree, and current/past timestamps.
- Add a manual link utility that validates the selected CAO run and creates or updates its record without treating agent-writable metadata as authoritative.
- Add an accessible Agents view for current and past runs, exact identity, issue/change links, role, provider/model, worktree, output availability, and explicit link errors.
- Extend the existing protected follow-up interaction with provider-specific ask/guide/answer state and visible draft, submitted, accepted, observed, uncertain, and refused outcomes.
- Preserve unsent drafts, exact-incarnation checks, no automatic retry, bounded reads, credential separation, and existing Workflow/Progress/Backlog behavior.
- Do not add autonomous launch, GitHub mutation, raw transcript retention, inferred Kimi waiting state, a new agent-reporting endpoint, a database, or a frontend framework.

## Capabilities

### New Capabilities

- `agent-workspaces`: explicit run-to-work linking and safe, exact-run operator dialogue for current and historical CAO activity.

### Modified Capabilities

None. Existing workflow and delivery requirements remain unchanged.

## Impact

- Adds a standard-library run-record utility and focused validation/runtime tests.
- Extends the existing Python dashboard with a confined run-read endpoint and current-run validation for linking.
- Extends vanilla JavaScript navigation and terminal interactions while preserving existing action-token, Host/Origin, CSP, and CAO proxy controls.
- Defines the run-record contract consumed later by M5; M5 automation remains a separate change.
- Adds fixture, updater, security, browser, and disposable smoke evidence.
