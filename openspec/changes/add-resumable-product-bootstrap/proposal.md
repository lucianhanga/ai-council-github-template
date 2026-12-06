# Proposal

## Why

The current workflow works but requires dozens of manual CAO, Git, run-link, review, and synthesis commands. This makes the intended agent-assisted product process tedious and error-prone; the manual Post-it Wall exercise also exposed incorrect profile assumptions and fragile terminal-result handling.

## What Changes

- Add one resumable `./ai-council bootstrap` entry point that accepts an application name/description and runs discovery, architecture, independent Claude/Codex review, and Kimi synthesis using fixed built-in CAO profiles.
- Automate Git worktrees, bounded provider prompts, headless launch/polling, exact CR2 links, review assignment/recording, synthesis references, and workflow-stage/check evidence.
- Persist bounded stage/session/revision state and resume completed work without duplicate providers or overwriting human edits; provider failure remains visible and recoverable.
- Pause at explicit human approval boundaries; never auto-approve architecture, publish GitHub objects, merge, or enable unrestricted provider tools.
- Add read-only bootstrap status to the existing Workflow dashboard and generate a local dependency-plan preview after approved architecture; existing M3 publication and M5 implementation remain separate commands.
- Include deterministic fake-provider/Git/API/browser tests and validate against the real Post-it Wall review state before claiming success.

## Capabilities

### New Capabilities

- `product-bootstrap`: resumable provider-backed product inception, architecture review/synthesis, exact evidence correlation, human approval pauses, and local planning preparation through one thin command.

### Modified Capabilities

None.

## Impact

Adds `tools/council_bootstrap.py`, focused tests, small launcher/dashboard read-model changes, managed-file propagation, and usage/roadmap documentation. Reuses CAO, CR2, M2, M3, and workflow utilities. No new dependency, credential, GitHub write authority, scheduler, unrestricted provider flag, or protected Docker/CI change.
