# Tasks

## 1. Least-privilege reviewer launch

- [x] 1.1 Add a failing focused launch test proving Claude and Codex receive the existing read/search/CAO grants plus `fs_write`, without `execute_bash` or `--yolo`; implement the reviewer-only launch arguments and verify the focused bootstrap suite passes.
- [x] 1.2 Update recovery/review operator guidance with the native-write requirement and verify the documented behavior matches the launch contract.

## 2. Review and live acceptance

- [x] 2.1 Run strict OpenSpec validation, focused suites, the complete quality gate, and independent security review; fix every verified Critical or Important finding and rerun affected checks.
- [x] 2.2 Update Post-it Wall non-destructively and verify a fresh Claude reviewer can write its native findings artifact, preserving existing review evidence and the human approval gate.

## Workflow follow-up

- Commit, open a protected PR, merge only after green required checks, and clean up the task worktree/branch.
- Archive the change and sync the `architecture-review` capability after acceptance.
