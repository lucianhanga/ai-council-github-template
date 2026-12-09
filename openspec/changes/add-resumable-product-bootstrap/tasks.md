# Tasks

## 1. Bounded state and provider adapter

- [x] 1.1 Add failing tests for bounded bootstrap state, fixed provider/profile/session mappings, headless polling, file/structured results, malformed outputs, timeouts, and uncertain exact-session recovery; run them before implementation.
- [x] 1.2 Implement the locked resumable state model and provider adapter; verify focused tests without persisting prompts, credentials, or raw replies.
- [x] 1.3 Add failing stale-processing/no-active-session recovery tests; implement explicit fail-closed `resume --reconcile` replacement sessions and verify refusal, launch, and crash-resume behavior.

## 2. Automated inception and council evidence

- [x] 2.1 Add failing real-Git/fake-provider tests for discovery, architecture, separate reviewer/synthesis worktrees, CR2 links, M2 findings/synthesis recording, and completed-stage skip/resume; implement orchestration and verify it.
- [x] 2.2 Add failing approval-gate and planning tests for exact human resolution, changes-required lockout, validated OpenSpec/backlog generation, and preserved plans on invalid output; implement the gates and verify them.

## 3. Command and dashboard usability

- [x] 3.1 Add failing launcher/API tests for bootstrap run/resume/approve/status, exact routes, bounded diagnostics, no browser provider mutation, and no credential/raw-output exposure; implement dispatch and read-only status.
- [x] 3.2 Add failing real-Chrome Workflow status/approval/failure/polling tests; implement the compact bootstrap card and verify responsive/keyboard behavior.

## 4. Ownership and acceptance

- [x] 4.1 Propagate only managed bootstrap/launcher/UI/test files; verify artifacts, reviews, plans, credentials, runtime state, and dirty worktrees survive update.
- [x] 4.2 Run the full quality gate, strict OpenSpec validation, and independent review; fix verified findings and update usage/current-implementation/roadmap documentation.
- [x] 4.3 Validate against the real Post-it Wall awaiting-synthesis state with authenticated providers, record honest outcomes, and verify resume avoids duplicate completed work.

## 5. Integration

- [x] 5.1 Commit, open, review, and merge the pull request after final GitHub checks pass; document remaining provider/approval limitations.

## Workflow follow-up

- Archive the integrated change and sync the product-bootstrap main spec.
- Keep M3 publication approval, M5 implementation, and final E2E acceptance as separate controls.
