# Proposal

## Why

The control room exposes detailed state but does not consistently answer the operator's basic questions: what is happening now, what failed, what needs attention, and what should I do next? Internal stage names, dense cards, buried diagnostics, and equally weighted historical failures make even an experienced developer feel lost.

## What Changes

- Add a consistent operator-orientation hierarchy across Workflow, Plan, Progress, History, Backlog, Agents, Activity, Review, and Statistics: current purpose, current state, attention required, and available next action.
- Make bootstrap failures readable with plain-language cause, exact selectable diagnostic, recommended recovery action, and a compact current-stage summary.
- Separate current work from recent attempts and historical evidence instead of presenting every failed attempt with equal prominence.
- Improve responsive typography, spacing, status labels, and actionable error presentation while preserving the approved dark navy/mint/amber visual language.
- Preserve existing data ownership, provider/credential boundaries, native controls, keyboard focus, and independent polling.
- Add real-Chrome desktop/mobile and keyboard regression coverage for the revised operator journey.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ui-lifecycle-control`: require a clear current state, attention reason, and next action across dashboard views, including readable failure diagnostics and distinct current-versus-historical presentation.

## Impact

Affects dashboard HTML, CSS, lifecycle/presentation JavaScript, documentation, and browser tests. No backend authority, dependency, provider, credential, or GitHub policy change is included. The separate `recover-bootstrap-discovery-session` change owns the underlying replacement-session implementation.
