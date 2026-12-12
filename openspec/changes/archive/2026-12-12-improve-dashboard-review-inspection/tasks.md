# Tasks

## 1. Exact artifact read boundary

- [x] 1.1 Add failing dashboard API tests for exact content, unknown/malformed IDs, stale hashes, missing/non-regular/out-of-project files, invalid UTF-8, oversize content, and no side effects; implement the bounded endpoint and verify `python3 -m unittest tests.test_dashboard.DashboardTests -v` passes.
- [x] 1.2 Document the new read-only artifact route and its hash/confinement/size limits in usage/current-implementation docs; verify the examples match the implementation and no approval authority is implied.

## 2. Accessible review inspection

- [x] 2.1 Add failing real-Chrome tests for collapsed outcomes, waiting-approval navigation, reviewer/finding heading levels, on-demand inert artifact display/error handling, and DOM identity/text selection across polling; implement summaries, the lazy viewer, stable rendering, and sequential headings, then verify `python3 -m unittest tests.test_browser_regressions.BrowserRegressionTests.test_dialogue_and_agents_regressions_in_real_chrome -v` passes.
- [x] 2.2 Verify keyboard disclosure, loaded-content persistence, responsive layouts at 375 px, empty/error states, and no arbitrary artifact links/HTML; update review usage documentation for the inspection workflow.

## 3. Integration

- [x] 3.1 Run strict OpenSpec validation, `bash .ai/scripts/quality-gate.sh`, and an independent architecture/adversarial review of the final diff; fix every verified critical or major in-scope finding and rerun the affected checks.
- [x] 3.2 Inspect the final diff and repository status, remove only generated audit artifacts, and record any remaining limitations honestly without claiming browser approval, transcript retention, or application implementation.

## Workflow follow-up

- Commit and merge the verified change locally after the user-approved audit fixes pass, then report fixed and open work.
