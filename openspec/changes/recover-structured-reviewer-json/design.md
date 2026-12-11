# Design

## Context

See proposal.md and the `architecture-review` delta. `run_reviews` currently asks Claude/Codex not to write files, reads CAO terminal `mode=full`, extracts an embedded object, and then rewrites it for M2 validation. CAO's `agent result --json` is only an envelope around `mode=last`; it is not provider-native structured evidence. Reviewers run concurrently, while exact provider identity must be persisted before polling for crash/late-file recovery.

## Goals / Non-Goals

**Goals:** original-turn file evidence; exact review/run binding; stable byte-for-byte handoff to unchanged M2 validators; thread-safe identity persistence; no-redispatch late recovery; strict failure for terminal-formatted, partial, or malformed evidence.

**Non-Goals:** no ANSI stripping, line-reflow heuristics, terminal JSON fallback, post-completion formatting follow-up, automatic new review round, provider API expansion, raw transcript store, or change to synthesis/human resolution.

## Decisions

### Review-specific native file contract

For each current 64-hex review ID and fixed role, prompt the original Claude/Codex turn to write only `.ai/council/runtime/review-provider-input/<reviewId>/<role>.json` inside its exact independent reviewer worktree. From the coordination root this is `.cao/worktrees/<role>/.ai/council/runtime/review-provider-input/<reviewId>/<role>.json`, not a shared primary-repository output directory. The controller derives validated input `.ai/council/runtime/review-input/<reviewId>/<role>.json` for the existing M2 recording API. Provider output remains findings JSON, not prompts or transcripts. The existing 64 KiB input and 100-finding bounds apply, with review/count confinement inherited from M2. Independent worktrees correlate the writer's working directory with its exact run; the repository's existing same-container trust boundary is not represented as malicious-agent isolation.

The reviewer path does not require or read a terminal result. This differs from relying on `cao agent result --json`, which still exposes provider-rendered terminal text. The prompt permits only the one output file and forbids project/review modifications.

### Exact identity under concurrent launch

Pass an identity recorder to both reviewer launches so terminal/session/incarnation/provider/worktree are persisted before polling. A shared in-process lock serializes recorder writes; each recorder reloads the latest bootstrap state before updating its role, preventing Claude/Codex concurrent writes from losing one another. After both providers finish, reload coordination state before linking/recording. CR2 exact-run links and M2 reviewer assignment remain mandatory before findings can complete.

On recovery, match the recorded original identity and current review/run against exact terminal and working-directory evidence. Review-specific paths prevent an artifact from another review being adopted. Legacy unbound identities fail closed.

### Stable byte handoff and validation

Open the provider file through confined descriptor-relative no-follow traversal, reject non-regular/oversized files, read bounded bytes once, and verify descriptor/path identity, size, and timestamps before and after reading. Atomically write those exact bytes to the review-specific canonical input, then call the M2 `record_reviewer`/`read_findings` validators with the staged digest as additional required evidence. Only after successful recording persist the provider artifact hash and run evidence. Invalid or digest-mismatched content remains unrecorded and cannot block a later valid late write from the same original run.

Alternatives rejected: parsing an embedded object ignores trailing corruption; normalizing/re-serializing before validation loses exact byte provenance; recording the provider path directly leaves a read race between stability checks and M2 validation.

### Ordinary resume without redispatch

If a valid late provider file exists, adopt it after exact completed/idle original-run checks without calling `run_provider`. If the original turn is still processing, resume may poll that exact turn without sending another prompt. If the original terminal is completed/idle and no usable file exists, fail before `run_provider` so its normal resume behavior cannot resend the original review prompt. Failed, replaced, missing, or ambiguous sessions also fail closed.

A serialization follow-up to a completed reviewer was rejected: it creates another provider turn and can alter findings instead of recovering the original review. New review rounds remain existing explicit workflow decisions.

## Risks / Trade-offs

- **A provider ignores the file instruction** → the reviewer is unavailable/incomplete; no terminal fallback or duplicate review is attempted.
- **Concurrent identity persistence loses state** → lock plus reload-before-write, with a two-reviewer concurrency regression.
- **A partial file appears stable during a read** → exact JSON/M2 validation rejects it and no hash/reviewer completion is committed; a later valid late write may still be adopted.
- **Terminal-only historical runs lack the new file** → preserve their records and fail closed; no automatic formatting repair or re-prompt is claimed.
- **Per-review runtime files accumulate** → fixed role/review paths and existing review/count/size limits bound the model; no transcript content is added.

## Migration Plan

New reviewer launches use the file contract immediately. Existing completed review records and canonical M2 inputs remain unchanged. In-flight terminal-only reviews that lack exact native artifacts fail closed on resume rather than receiving the original prompt again; operators use the existing human/new-round workflow. Rollback restores the previous controller while leaving accepted M2 evidence readable.
