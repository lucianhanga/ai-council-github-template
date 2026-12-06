# Proposal

## Why

M1–M5 and CR1–CR4 have subsystem tests, but issue #37 still lacks one repeatable scenario that proves they work together in a newly spawned repository. Cross-view recovery, updater preservation, retention, native publication relationships, accessibility, and explicit human gates need integrated evidence rather than a checklist inferred from separate suites.

## What Changes

- Add a deterministic disposable-repository acceptance test using the existing spawn, dashboard, updater, planning/publication, history, statistics, review, and bootstrap helpers.
- Add a focused real-Chrome cross-view scenario for navigation, keyboard/focus, responsive behavior, malicious-text rendering, stale/error states, and restart/update survival.
- Exercise explicit retention purge, native sub-issue/blocked-by publication preview without GitHub writes, stale human approvals, CAO outage recovery, and dirty/project-owned file preservation.
- Record the exact operator command and remaining external provider/GitHub-write limitations; update stale roadmap/current-state documentation.
- No new runtime API, credential, provider call, GitHub mutation, dependency, scheduler, or automatic approval/publication behavior.

## Capabilities

### New Capabilities

None. This is acceptance tooling and documentation, not a new product behavior.

### Modified Capabilities

None. Existing capability requirements remain unchanged; this change verifies their integrated behavior.

## Impact

Adds focused Python and browser acceptance tests and updates development/usage/current-state documentation. It reuses the standard-library Python and vanilla JavaScript toolchain, existing Chrome runner, and current test fixtures. External live-provider and GitHub-write acceptance remain separate, explicitly authorized checks.
