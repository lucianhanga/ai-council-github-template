# Architecture review workflow

1. Preserve the exact product brief and architecture draft revision with `council_review.py start`.
2. Give independent reviewers the same brief and context before sharing either reviewer's conclusions. Link their exact CAO runs as reviewers in separate worktrees and use `assign`.
3. Collect bounded structured findings using `roles/reviewer.md`; reviewers do not edit the source draft. Validate and store them with `record`.
4. Give both structured results to a distinct Kimi run. Record its explicit JSON synthesis with `synthesize`; every reviewer finding must be referenced exactly once.
5. Limit debate to two rounds. Escalate unresolved material disagreement or provider failure to the human.
6. Record the final human decision against the exact artifact revision with `resolve`; provider output never becomes approval.

Provider failure, incomplete output, or a missing finding is not approval. No review step authorizes application implementation, publication, or merge.
