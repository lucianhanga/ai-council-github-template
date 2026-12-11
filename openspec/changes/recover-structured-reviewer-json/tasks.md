# Tasks

## 1. Stable structured-artifact handoff

- [x] 1.1 Add failing tests for bounded descriptor-relative no-follow reads covering exact Unicode/max-size findings JSON plus ANSI/control bytes, terminal wrapping, mixed text, malformed/partial JSON, oversize, symlink, non-regular, and unstable files; implement stable byte-and-hash reads and verify the focused bootstrap tests pass.
- [x] 1.2 Add failing tests proving review-specific canonical handoff supplies identical bytes to unchanged M2 validators and commits no artifact hash/reviewer completion on invalid content; implement the atomic handoff, document the file/validation contract, and verify focused tests and documentation match.

## 2. Original-turn reviewer evidence

- [x] 2.1 Add failing real-Git/fake-provider tests for fixed per-review Claude/Codex output paths, no terminal result read or `extract_json` fallback, thread-safe pre-poll identity persistence without lost concurrent updates, and exact CR2/M2 linking; implement the original-turn file contract and verify focused tests pass.
- [x] 2.2 Add failing tests where terminal output contains plausible formatted JSON but the provider file is absent or invalid; enforce incomplete/no-findings behavior without a provider retry, document the terminal-only limitation, and verify both reviewers preserve independent evidence.

## 3. Exact no-redispatch recovery

- [x] 3.1 Add failing tests for valid late files from exact completed/idle original runs and still-processing ordinary resume; implement late adoption with zero launch/resume/send calls and same-turn polling without redispatch, then verify focused recovery tests pass.
- [x] 3.2 Add failing rejection tests for missing files after completed turns, wrong review/terminal/session/incarnation/provider/worktree, replaced/ambiguous sessions, and invalid late content; implement fail-closed guards with no original-prompt resend or hash mutation, document historical-run/new-round behavior, and verify no regression to existing synthesis/planning recovery.

## 4. Integrated acceptance

- [x] 4.1 Run strict OpenSpec validation and the full quality gate; complete independent architecture/adversarial review, fix every verified critical or major in-scope finding, and rerun affected checks.
- [x] 4.2 Run disposable real-Git/fake-provider original and late-file council acceptance with exact run/state/no-duplicate assertions; when authenticated providers permit, exercise one real file-backed Claude/Codex review without claiming unavailable success, record outcomes honestly, and remove generated artifacts.

## Workflow follow-up

- Commit, open a PR, wait for required checks, merge after human approval, and clean up task worktrees/branches.
- Archive the integrated change and sync the `architecture-review` main spec.
