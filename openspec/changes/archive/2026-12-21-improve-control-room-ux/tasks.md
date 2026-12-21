# Tasks

## 1. Shared operator orientation

- [x] 1.1 Add failing focused tests for purpose/current-state/attention/next-action rendering, changed-text-only updates, and meaningful-failure announcement; implement `tools/dashboard/orientation.js`, add it to managed updates, and verify the focused presentation tests pass.
- [x] 1.2 Add the approved responsive visual hierarchy and shared orientation elements/styles, then verify readable wrapping, visible keyboard focus, 320px layout, and the dark navy/mint/amber reference in real Chrome.

## 2. Bootstrap recovery presentation

- [x] 2.1 Add failing tests for known/unknown bootstrap diagnostics, current-stage labels, recommended actions, and no guessed guidance; implement the bootstrap current-work panel and verify its focused tests pass.
- [x] 2.2 Add failing tests for latest-attempt prominence and collapsible older attempts/event history; implement current-versus-recent rendering without losing bounded job evidence, then verify focus and polling preservation tests pass.
- [x] 2.3 Update operator documentation with the new current-step, failure, recovery, and recent-attempt presentation and verify the documented actions match the controls.

## 3. Consistent presentation across all views

- [x] 3.1 Add failing real-Chrome journey tests for Workflow, Plan, Progress, History, Backlog, Agents, Activity, Review, and Statistics; connect each existing model to the shared orientation renderer and verify purpose, current state, attention, and next action are visible without internal-ID dependence.
- [x] 3.2 Verify desktop/mobile layout, keyboard navigation, focus/draft preservation, meaningful-only announcements, independent polling, and Activity's cleaned terminal output through the browser regression suite.

## 4. Integration and live operator acceptance

- [x] 4.1 Run the focused suites, complete quality gate, strict OpenSpec validation, and independent UX/security review; fix every verified Critical or Important finding and rerun affected checks.
- [x] 4.2 Update the existing Post-it Wall instance non-destructively and verify the revised dashboard in real Chrome, including the current failed-discovery explanation, recovery action, recent attempts, and every other view at desktop and mobile sizes.

## Workflow follow-up

- Commit, open a protected PR, wait for required checks, merge after the authorized review decision, and clean up the task worktree/branch.
- Archive the change and sync the `ui-lifecycle-control` capability after acceptance.
