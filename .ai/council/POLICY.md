# AI Council policy

- The GitHub repository's protected default branch is the single source of truth.
- The orchestrator must use a task-specific Git worktree, not in-place edits to the protected branch.
- Default routine work to Kimi (planning, implementation, fixes and tests); use Codex for independent challenge and Claude for architecture or high-risk escalation. Rotate reviewers when a task warrants it.
- Reviewers must cite concrete files/tests and distinguish verified issues from speculation.
- Run objective quality checks; never accept a model's 'looks good' as a substitute for CI.
- No auto-push/auto-merge to the default branch. Human decides whether to open or merge PRs.
- Do not change `.github/workflows/`, `.ai/scripts/`, `.ai/council/project.json`, Docker permissions or security configurations without explicit human approval.
- No production secrets in Git, prompts, artifacts, CI logs, or environment files.
- Agent prompts are not access controls; restrict actual tools, filesystem permissions, GitHub tokens and container mounts.
- The council container has access to its own provider logins. Never mount host `$HOME`, Docker socket, other repositories or credential stores.
