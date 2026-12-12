# Design

## Context

See proposal.md for motivation. Review reads already use the active bootstrap root, bounded project-owned records, inert text, and loopback/Host checks. Artifact content is deliberately not embedded in `/api/reviews`, and review bodies are currently rebuilt on every poll.

## Goals / Non-Goals

**Goals:** enable informed approval through exact artifact inspection and visible outcomes; preserve bounded read-only behavior; eliminate unnecessary review DOM replacement; retain the existing dark navy/mint/amber responsive design.

**Non-Goals:** no transcript retention, arbitrary repository-file browser, artifact editing, browser approval action, new dependency, automatic disclosure expansion, or changed provider/review lifecycle.

## Decisions

### Lazy exact-content endpoint

Use `GET /api/review-artifact?review=<64-hex-id>` with exactly one query value. Load reviews from the active bootstrap root and select the exact ID. Resolve only the recorded confined artifact, reject symlink/non-regular files, read at most 1 MiB plus one byte, and hash the actual returned bytes. Return content only when that digest equals `artifactHash` and UTF-8 decoding succeeds. Unknown identities, stale/mismatched content, malformed queries, oversize files, and read failures return bounded errors without content.

A lazy route avoids inflating every polling response and preserves the existing review-list contract. Hashing the returned bytes avoids a stat-then-read mismatch. The artifact and review record always come from the same active root.

### On-demand inert viewer

Each expanded review includes a closed native `<details>` viewer labeled with the artifact path. On first expansion, browser code fetches the exact review route once, displays the text through `textContent` in a labeled, keyboard-scrollable `<pre><code>`, and retains it across unchanged polls. Errors remain textual and do not expose server paths or unrelated content. No HTML, links, or approval controls are derived from artifact text.

### Outcome-first summaries

Keep cards collapsed by default but add a secondary summary line with completed reviewer count, total findings, synthesis status, and human decision or pending resolution. Waiting-approval bootstrap state reveals a normal `href="#review"` link; other states hide it. Reviewer headings use `<h3>` and finding headings `<h4>` to follow the Review page's `<h2>`.

### Stable rendering

Store a bounded review-payload signature on each card. Rebuild its summary/body only when that signature changes; map reconciliation and error handling remain unchanged. This preserves selection, disclosure, focus, and loaded artifact state while still updating changed evidence. The browser regression asserts DOM identity and selection across a real poll.

## Risks / Trade-offs

- Artifact content expands the read surface → exact review ID, same-root confinement, regular-file checks, 1 MiB bound, hash-of-returned-bytes, UTF-8 validation, and inert rendering; no arbitrary paths.
- Signature comparison still serializes bounded reviews → acceptable because `/api/reviews` is already size-bounded and avoids repeated DOM layout/selection loss.
- Lazy loading requires one explicit expansion → keeps polling light and leaves long artifact content under user control; no automatic expansion.
- File can change after a successful read → response is exact for the bytes read and still refuses later stale reads; approval remains bound to the recorded hash.

## Migration Plan

Add the endpoint and client behavior additively with API/unit tests first, then browser regressions, documentation, strict OpenSpec validation, and the full quality gate. Roll back only these files; existing review records, artifacts, runtime state, and user worktrees require no migration.
