# Proposal

## Why

The real Post-it Wall council produced Claude and Codex findings that became unusable when ANSI control sequences and terminal wrapping corrupted the text consumed by `extract_json`. Recovery required manual transcript/base64 evidence, so the bootstrap workflow needs a durable structured-evidence path that does not interpret terminal formatting or rerun completed reviews.

## What Changes

- Require the original Claude/Codex review turn to write bounded findings JSON to a confined, review-specific provider-output path instead of returning findings only in terminal text.
- Bind each adopted artifact to the current review, exact terminal/session/incarnation/run, provider, and independent worktree; read stable regular-file bytes without following symlinks and hand those exact bytes to the existing architecture-review validators.
- **BREAKING:** Stop extracting reviewer findings from terminal output. ANSI styling, line wrapping, partial JSON, malformed JSON, and mixed terminal text must fail closed rather than selecting an embedded or partial object.
- Adopt a valid late artifact during ordinary resume without launching, resuming, or messaging a provider. If the original completed turn produced no usable artifact, refuse to resend the review prompt merely to repair formatting.
- Preserve all existing finding/review validators, immutable recorded evidence, independent worktrees, human approval, and bounded sanitized state. Do not persist prompts, credentials, or raw transcripts.
- Add deterministic real-Git/fake-provider recovery and adversarial coverage, update operator documentation, and record live-provider limitations honestly.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `architecture-review`: require terminal-independent structured reviewer artifacts with exact-run provenance, no-redispatch late recovery, and fail-closed handling of malformed or incomplete evidence.

## Impact

Primarily `tools/council_bootstrap.py`, `tests/test_bootstrap.py`, and bootstrap/review documentation. Reuses CR2 run records, M2 validators, bounded atomic runtime files, and existing CAO terminal/session APIs. No new dependency, browser credential channel, automatic review round, provider flag, publication authority, or human-approval change is introduced.
