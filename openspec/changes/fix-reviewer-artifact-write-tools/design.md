# Design

## Context

CAO's built-in reviewer grant is `@builtin`, `fs_read`, `fs_list`, and `@cao-mcp-server`. The live Claude reviewer confirmed that this leaves no file-writing tool, while bootstrap requires a native review-specific JSON artifact. See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**

- Add only `fs_write` to Claude and Codex bootstrap review launches.
- Keep the existing provider, worktree, artifact, review, and no-redispatch safety boundaries.

**Non-Goals:**

- No shell grant, `--yolo`, provider credential change, or terminal-output fallback.
- No change to implementation agents or non-bootstrap automation.

## Decisions

Pass CAO's repeatable `--allowed-tools` options explicitly for bootstrap reviewer roles, preserving the existing grants and adding `fs_write`. This is narrower than changing CAO's global built-in reviewer policy or granting `execute_bash`. Alternatives such as copying terminal JSON into artifacts or changing Docker/CAO global configuration are rejected because they violate provenance or widen the blast radius.

## Risks / Trade-offs

- Native write access could alter other files → keep reviewers in their existing isolated worktrees and the prompt/artifact validators unchanged.
- Existing read-only sessions cannot gain the grant retroactively → use a fresh reviewer for live acceptance and preserve existing evidence.

## Migration Plan

Land through a protected PR, update the existing instance non-destructively, and launch a fresh reviewer for acceptance. Rollback removes the explicit grant and restores the previous launch contract.
