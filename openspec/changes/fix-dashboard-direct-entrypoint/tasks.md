# Tasks

## 1. Entry-point compatibility

- [x] 1.1 Add a failing real-subprocess test proving direct and module invocation reach the same credential guard without server startup; implement the established import guard and verify focused dashboard tests.
- [x] 1.2 Update usage/current-state/roadmap documentation for #21 and verify both documented invocation forms reach the credential guard when tokens are absent.

## 2. Integration

- [x] 2.1 Run the full quality gate and strict OpenSpec validation, obtain independent review, and fix verified findings.
- [ ] 2.2 Commit, open, and merge the PR after GitHub checks pass; close #21 and remove merged branches/worktrees.

## Workflow follow-up

- Sync the ADDED entry-point requirement and archive after integration.
- Keep #70 authenticated provider acceptance separate.
