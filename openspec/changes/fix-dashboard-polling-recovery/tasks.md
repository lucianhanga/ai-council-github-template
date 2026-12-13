# Tasks

## 1. Reproduction and browser fixture contract

- [x] 1.1 Add a failing real-Chrome regression that holds a CAO terminal request open while requiring Workflow requests and rendered nodes to keep advancing; add route-level in-flight diagnostics without headers/bodies and verify the current implementation fails for the expected reason.
- [x] 1.2 Add request/readiness helpers and guaranteed fetch-mock restoration for the Activity/lifecycle/Workflow sequence; replace the affected fixed sleeps with observable conditions and verify the existing scenarios retain their assertions.

## 2. Independent bounded polling

- [x] 2.1 Implement a dedicated non-overlapping Workflow request/schedule lifecycle and remove its dependency on the CAO chain; verify the held-CAO regression passes and Workflow failure preserves honest stale/error state.
- [x] 2.2 Compose caller cancellation with a 10-second request deadline and deduplicate visibility stop/resume schedules; verify hidden/visible recovery leaves one active request and one schedule, and existing dashboard tests pass.

## 3. Remaining timing and documentation

- [x] 3.1 Convert the remote-plan-edit assertion and other readiness sleeps in the extended scenario to observable conditions; retain only documented negative-observation windows and verify the extended scenario no longer depends on timing-only readiness.
- [x] 3.2 Update current implementation and development guidance with polling independence, request deadlines, fixture synchronization, and diagnostic behavior; verify documentation commands and local links.

## 4. Acceptance and integration

- [x] 4.1 Run the focused real-Chrome regression three consecutive times and the full quality gate on the final tree; obtain independent code/security review, fix verified Critical/Important findings, and rerun affected checks.
- [x] 4.2 Open a protected PR, require a green GitHub quality-gate, merge after review, clean up the task worktree/branch, and verify issue #109 evidence before closing it.

## Workflow follow-up

- Rebase or merge the accepted #109 fix into PR #111 and rerun its required check.
