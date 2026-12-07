# Tasks

## 1. Workflow CLI corrections

- [x] 1.1 Add a failing real-CLI assertion that init stores the exact requested change; implement assignment and verify it.
- [x] 1.2 Add failing real-CLI coverage for omitted-option preservation and explicit clearing of stage/check optional fields; implement None-default guards and verify focused workflow tests.
- [x] 1.3 Update usage/current-state/roadmap documentation for #20/#24 and verify the documented commands against the CLI tests.

## 2. Integration

- [x] 2.1 Run the full quality gate and strict OpenSpec validation, obtain independent review, and fix verified findings.
- [x] 2.2 Commit, open, and merge the PR after GitHub checks pass; close #20/#24 and remove merged branches/worktrees.

## Workflow follow-up

- Sync the ADDED workflow requirement and archive after integration.
- Keep #70 authenticated provider acceptance separate.
