# Design

## Context

See `proposal.md` for motivation and `specs/agent-workspaces/spec.md` for behavior. The current dashboard already exposes exact CAO terminal reads and protected follow-up delivery, but run association is ephemeral and provider-specific outcomes are not modeled. CR2 must reuse the Python-standard-library server, vanilla JavaScript, existing CAO proxy, and non-destructive updater.

## Goals / Non-Goals

**Goals:**

- Define a small versioned run record suitable for manual CR2 linking and later M5 automation.
- Validate exact current CAO identity before writing a link.
- Derive current/past state rather than trusting stored activity claims.
- Make exact-run dialogue outcomes visible without retaining raw dialogue history.
- Preserve all existing security, polling, navigation, and updater boundaries.

**Non-Goals:**

- No launch form, autonomous launcher, GitHub mutation, database, frontend framework, or agent-reporting endpoint.
- No inferred role, approval, waiting state, completion, or issue correlation.
- No raw prompt, follow-up, output, or transcript persistence in run records.

## Decisions

### Versioned run record and storage

Use one JSON file per exact run under `.ai/council/runtime/runs/`. The record contains `schema`, `runId`, `repository`, `issue`, `change`, `terminalId`, `sessionName`, `incarnation`, `role`, `provider`, `model`, `worktree`, `firstSeenAt`, and `lastSeenAt`. `issue` uses a validated `owner/name#number` reference; `change` is a bounded OpenSpec change name. Role is one of discovery, architect, planner, reviewer, or implementer.

`runId` is the SHA-256 digest of canonical session name plus incarnation, and the same value is the filename. This avoids terminal-ID reuse collisions and path traversal. Runtime directories use mode 0700, files 0600, symlink refusal, same-directory flush/fsync, and atomic replacement. Current status is not stored; it is derived at read time from exact CAO identity.

Alternatives considered:

- **Terminal ID as identity:** rejected because terminal IDs can be reused.
- **One append-only history database:** rejected as unnecessary operational and retention complexity.
- **CAO metadata as authority:** rejected because agents can write it.

### Manual link utility

Add `python3 tools/council_runs.py link --terminal <id> --issue <owner/name#number> --change <name> --role <role>`. The utility reads the current terminal directly from container-loopback CAO using the local CAO token file, never a GitHub or provider credential. It requires nonempty session incarnation and validates the reported/default worktree against the current repository or its `.cao/worktrees/` directory.

Linking an existing `runId` with different immutable identity is rejected. Repeating the same link updates only `lastSeenAt`. Invalid input, stale identity, missing CAO state, cross-repository paths, and symlinked runtime paths leave existing records untouched.

### Confined read endpoint

Add `GET /api/runs`, which reads only `.ai/council/runtime/runs/*.json` through the confined runtime path, validates every record, and returns a bounded list. Invalid/oversized records become explicit errors; the endpoint never writes, launches, calls GitHub, or serves artifact contents.

The browser derives current/past state by matching `terminalId`, `sessionName`, and `incarnation` against the existing CAO terminal state. Missing or mismatched current identity is past/unavailable, never current. Workflow, CAO, delivery, and run-record polling retain independent error state.

### Accessible Agents view

Add native **Agents** navigation after Backlog while preserving Workflow as default. The view contains current and past run sections, issue/change/role/provider/model/worktree metadata, exact identity, last-seen time, and text-only errors. Existing terminal disclosure and follow-up forms remain in Workflow; Agents links to the matching current run instead of duplicating an unbound form.

Manual linking remains a host/container CLI action, not a new unreviewed browser mutation endpoint. The view documents the exact command for the selected run.

### Dialogue state machine

Keep the existing server-side precheck as the safety boundary. The browser explicitly models:

- `draft`: edited but not submitted;
- `submitting`: current-run validation and POST in flight;
- `refused`: current state, provider, intent, or identity rejected;
- `accepted`: CAO returned success and a nonnegative dispatch boundary, but no response is observed;
- `observed`: current-run `output_generation` advances beyond that boundary;
- `uncertain`: upstream/network outcome is ambiguous; the message is retained and no automatic retry occurs.

Only the current browser session retains this transient state. No message text is written to run records or controlled logs. Answer intent remains available only for providers with verified waiting-state support; current Kimi output never implies waiting.

### Ownership and propagation

Template-managed files are the run utility, dashboard files, and focused tests. Run records, workflow state, delivery configuration/snapshots, product/architecture documents, and worktrees remain project-owned. Add the shared files to `tools/adopt.py` and prove preservation through fresh/update adoption tests.

## Risks / Trade-offs

- **Manual linking is extra operator work** → acceptable CR2 tradeoff; M5 can write the same record after its own approval gates.
- **Output-generation observation is coarse** → report observed only after the exact run advances beyond CAO's dispatch boundary; never claim semantic compliance.
- **TOCTOU remains between precheck and CAO input** → retain the existing server precheck, exact incarnation/generation headers, and uncertain outcome handling.
- **Runtime records are agent-editable** → treat them as observational, validate all fields, and never use them for approval or routing authority.
- **More runtime files increase metadata exposure** → use restrictive modes, no raw dialogue, bounded reads, and project-owned preservation.

## Migration Plan

1. Add the record utility, schema validation, tests, and confined endpoint additively.
2. Add Agents navigation and dialogue states without changing Workflow default or existing delivery views.
3. Propagate template-owned files through the updater and verify project-owned state survives.
4. Run the disposable exact-run smoke, strict OpenSpec, full quality gate, real-browser checks, and independent review.
5. Roll back by removing the additive utility/routes/views; existing run records remain untouched unless the operator explicitly purges them.

## Open Questions

None. Provider-specific waiting behavior uses the already verified CAO 2.5.5 capabilities; unsupported providers remain explicit.
