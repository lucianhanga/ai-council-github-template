# Proposal

## Why

The documented dashboard module works as `python3 -m tools.council_dashboard`, but direct execution fails during council imports before credential validation because the repository root is absent from `sys.path`. This breaks the compatibility contract tracked in #21.

## What Changes

- Add the same direct-entry import guard used by sibling council CLIs.
- Verify both direct script and module invocation reach the same credential guard without credentials or server startup.
- Update usage/current-state guidance and close #21 after reviewed integration.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workflow-observability`: add dashboard entry-point compatibility for direct and module invocation.

## Impact

Changes only `tools/council_dashboard.py`, focused tests, OpenSpec, and documentation. No server behavior, API, dependency, credential, or UI change.
