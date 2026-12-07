# Proposal

## Why

Workflow initialization ignores the requested OpenSpec change, and optional CLI fields cannot be deliberately cleared because empty values are treated as omitted. These defects make the documented authoring workflow lose or retain incorrect metadata.

## What Changes

- Store the exact `init --change` value in the manifest's project metadata.
- Distinguish omitted stage/check options from explicitly empty owner, session, artifacts, command, and evidence values.
- Add CLI regressions for change binding, omitted-value preservation, and deliberate clearing; update usage/current-state guidance.
- Close #20 and #24 after reviewed integration.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workflow-observability`: add command-line authoring requirements for exact change binding and optional-field clearing.

## Impact

Changes only `tools/council_workflow.py`, its real CLI tests, OpenSpec artifacts, and documentation. No schema, API, UI, credential, dependency, or external-authority change.
