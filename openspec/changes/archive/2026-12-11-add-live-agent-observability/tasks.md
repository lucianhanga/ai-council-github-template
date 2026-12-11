# Tasks

## 1. Exact late-artifact recovery

- [x] 1.1 Add failing bootstrap tests that reproduce a provider artifact appearing after the failed read; implement exact terminal/session/incarnation/working-directory/content validation and hash adoption without redispatch, then verify focused tests pass.
- [x] 1.2 Add failing rejection tests for missing, changed, oversized, symlinked, unavailable, and wrong-identity evidence; verify no hash or provider request occurs and document exact recovery behavior.

## 2. Bounded lifecycle history

- [x] 2.1 Add failing job-model tests for creation, transitions, recovery, event bounds, legacy normalization, and forbidden content; implement locked atomic event history and verify focused tests pass.
- [x] 2.2 Add dashboard/browser checks for chronological lifecycle events, accessible disclosure, failure/recovery visibility, and existing job compatibility; update usage and implementation documentation.

## 3. Live agent activity

- [x] 3.1 Add failing proxy tests for exact byte-range queries, invalid offsets/lengths/IDs, bounded responses, and CAO service authentication; implement the fixed range route and verify route tests pass.
- [x] 3.2 Add real-Chrome tests for incremental chunks, UTF-8 boundaries, stale/out-of-order responses, terminal replacement, pause/resume/follow behavior, keyboard/mobile use, text-only output, and token-metric disclosure; implement the Activity view and verify it passes.
- [x] 3.3 Document live-output scope, communication states, unavailable history, and lack of token accounting; verify links and documented controls match the browser behavior.

## 4. Integrated acceptance

- [x] 4.1 Run strict OpenSpec validation and the full quality gate; complete independent architecture/adversarial review, fix every verified critical or major finding, and rerun affected checks.
- [x] 4.2 Run disposable UI recovery/activity acceptance and resume the preserved Post-it failure without a duplicate discovery prompt when real provider availability permits; record external limitations and remove generated artifacts.

## Workflow follow-up

- Commit, open a PR, wait for required checks, merge after human approval, and clean up task worktrees/branches.
