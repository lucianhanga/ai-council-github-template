# Tasks

## 1. Browser polling corrections

- [x] 1.1 Add failing real-Chrome coverage for Workflow removal/re-addition with surviving node identity, expansion, and focus; implement cache pruning and verify the focused regression.
- [x] 1.2 Add failing MutationObserver coverage for unchanged Progress/Backlog polls and fresh failure/recovery transitions; implement conditional status writes and verify no unchanged live-region rewrite occurs.
- [x] 1.3 Update usage/current-state/roadmap documentation for #25/#43 and verify the documented behavior through the real-Chrome suite.

## 2. Integration

- [x] 2.1 Run the full quality gate and strict OpenSpec validation, obtain independent review, and fix verified findings.
- [x] 2.2 Commit, open, and merge the PR after GitHub checks pass; close #25/#43 and remove merged branches/worktrees.

## Workflow follow-up

- Sync the two modified capability deltas and archive the change after integration.
- Keep #70 authenticated provider acceptance separate.
