# Design

## Context

See the proposal and approved-publication delta. Merged M3 supplies exact-revision plans and dependency-ordered previews. CR1 supplies repository/project configuration and a separate read-token convention. This change adds a host-only publisher; no dashboard route receives either credential.

## Goals / Non-Goals

**Goals:** fixed GitHub issue/relationship requests, exact approval, separate credentials, remote reconciliation, resumable journals, and honest no-write defaults.

**Non-Goals:** no browser publish mutation, write-token creation, automatic merge, milestone model, M4 product implementation, or unattended scheduler. Actual live publication requires a separately provisioned token and disposable target; fake-transport evidence is not represented as live evidence.

## Decisions

### Command and authority

`python3 tools/council_publish.py` returns the validated preview. `--apply --revision <sha256>` loads the current plan and requires `approvalStatus == approved` and an exact revision match. Repository/project identity comes from the existing project-owned delivery configuration. An explicit host override is accepted only when configuration is absent or the identities match.

The read token uses `AI_COUNCIL_GITHUB_TOKEN_FILE` or its existing default. The write token uses `AI_COUNCIL_GITHUB_WRITE_TOKEN_FILE` or `~/.config/ai-council/github-write-token`. Both files must be current-user-owned, non-symlink, regular 0600 files. Paths and values must differ; values are compared in memory without logging. Dry-run never reads either file.

### Fixed remote protocol

Use `https://api.github.com` with explicit timeout, response/body bounds, and redirect refusal. Tests inject a transport; production cannot select an arbitrary host.

- Read `GET /repos/{owner}/{repo}/issues?state=all&per_page=100&page=<n>` until a short page, with page/item/aggregate bounds.
- Create `POST /repos/{owner}/{repo}/issues` with title and a body containing the description plus `<!-- ai-council:key=<stable-key> -->`.
- Add parent with `POST /repos/{owner}/{repo}/issues/<parent-number>/sub_issues` and integer `sub_issue_id`, as documented by GitHub.
- Add blockers with `POST /repos/{owner}/{repo}/issues/<issue-number>/dependencies/blocked_by` and integer `issue_id`, per GitHub's issue-dependencies API.
- When project insertion is configured, use fixed GraphQL `addProjectV2ItemById` with the exact configured project ID and created issue node ID.

Only expected 200/201 responses are accepted. Redirects, malformed identities, duplicate keys, ambiguous matches, non-open or edited existing issues fail closed. Expected title/body/state comparison detects remote human edits; no automatic overwrite occurs.

### Journal and recovery

Store `.ai/council/runtime/publication.json` with schema, repository, plan revision, status (`in-progress`, `complete`, `uncertain`, `conflict`), item mappings, completed operation keys, timestamps, and bounded error category. No titles/descriptions or credentials are required in the journal.

A process lock covers a publication run. Every accepted issue/relationship result is atomically recorded before the next operation. Retry is allowed only for the same repository and revision. On retry, bounded remote rereads reconcile created issues, paginated relationships, and project membership before deciding what remains. Unknown response outcomes are uncertain and must be reconciled rather than blindly repeated. A later approved revision archives the prior journal and may update an issue only when its remote content hash still matches the previously accepted content; otherwise it conflicts. All operations come from one immutable approved plan snapshot, and a concurrent plan edit prevents final success.

### UI and ownership

The Plan preview displays the exact host command with its revision and states that credentials stay on the host. It does not add a publish button. The updater manages the publisher and focused tests but never plans, journals, or credentials.

## Risks / Trade-offs

- **Interrupted HTTP result may hide a successful mutation** → journal is uncertain; retry rereads remote state before any new create.
- **Issue markers can be edited** → any title/body/state difference is a conflict requiring human reconciliation.
- **GitHub issue PATCH has no documented atomic compare-and-swap** → reconcile content immediately before an approved update and disclose that a concurrent remote edit can still race the write; do not claim `If-Match` support or absolute race elimination.
- **Project insertion and issue relationships have different permissions** → failures remain incomplete and never downgrade to a success message.
- **No live write token is assumed** → deterministic fake-transport acceptance and explicit disclosure; a later authorized smoke can use a disposable repository.

## Migration Plan

1. Add publisher, tests, preview command text, and documentation additively.
2. Propagate only managed files; preserve project-owned state and credentials.
3. Run fake-transport acceptance, full quality gate, strict OpenSpec, and independent review.
4. Roll back by removing the additive publisher/UI text; publication journals remain untouched.

## Open Questions

None. Live-write availability affects optional smoke evidence, not the fail-closed command contract.
