# Proposal

## Why

The live Post-it Wall review proved that Claude reviewers receive only read/search tools and cannot write the required native findings file. This leaves every such review incomplete despite valid analysis, so bootstrap cannot reach synthesis or human approval.

## What Changes

- Give Claude and Codex bootstrap reviewers the narrow `fs_write` capability needed to create their review-specific native JSON artifact.
- Preserve read/search and CAO MCP capabilities; do not grant shell, unrestricted, publication, approval, or merge authority.
- Add deterministic launch-contract coverage proving both reviewer roles receive this capability and no `--yolo` or `execute_bash` grant.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `architecture-review`: require least-privilege native artifact write capability for independent reviewers.

## Impact

Affects bootstrap provider launch arguments, architecture-review requirements, focused tests, and operator guidance. No dependency, credential storage, Docker security, or workflow policy change is included.
