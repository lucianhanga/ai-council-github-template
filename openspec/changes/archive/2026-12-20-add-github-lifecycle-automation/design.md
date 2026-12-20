# Design

## Context

See proposal.md and the `github-lifecycle-automation` delta. Existing publication reconciles exact approved plans, automation creates isolated role worktrees and run records, host jobs create/check PRs, and M2 issues operation-scoped credentials. These components do not yet form a correlated lifecycle journal. Live M2 evidence also shows that a user-account App installation can have repository authority while lacking user-owned Project authority.

## Goals / Non-Goals

**Goals:**

- One bounded host lifecycle controller composed with existing publication, automation, host-job, and credential adapters.
- Exact stable-key/issue/run/commit/PR correlation and recoverable, least-privilege mutations.
- A credential feasibility gate before any Project mutation, with no assumption that one credential covers repository and Project resources.
- Human-reviewed merges and no behavior change for legacy repositories until explicitly activated.

**Non-Goals:**

- No second orchestrator, provider/browser credential channel, generic GitHub proxy, or background credential cache.
- No delegated merge, direct protected-main push, force-push, automatic remote deletion, organization enablement, or M4 policy work.
- No organization migration, classic PAT repository authority, claim of exact Project narrowing, or claim that GitHub App user-access tokens support user Projects before a live spike proves it.

## Decisions

### Compose a focused lifecycle controller with existing adapters

Keep `tools/council_publish.py` as the sole owner of approved issue create/edit and initial Project insertion. The new `tools/council_github_lifecycle.py` starts by verifying a complete publication revision and its accepted stable-key/issue/Project identities; it does not migrate or fork `publication.json`. A bounded publication-lock read verifies the starting snapshot, then releases before the lifecycle repository/item lock is acquired. Later publication revisions conflict with an active lifecycle attempt rather than mutating the same correlation.

The lifecycle controller handles subsequent issue state/comments/labels/milestones, Project fields/dependencies, exact-run commits, pushes, and PRs. Reuse automation run/worktree identity, host-job PR/check evidence, and M2 credential custody without duplicating planning approval or provider launch logic.

Alternative: extend each existing module independently or reimplement publication in the lifecycle controller. Rejected because distributed or competing journals would undermine retry correlation and the existing `next` publication contract.

### Separate repository and Project credential contracts

Repository issue/branch/PR operations reuse M2 operation credentials. Delivery collection, publisher Project insertion, and lifecycle Project operations use separate `project-read`/`project-write` providers with exact user/owner/Project/scope/expiry evidence. The operator explicitly selected option 2, so classic PATs are permitted only for these user-Project operations and never for repository work.

Read credentials have exactly `read:project`; write credentials have exactly `project`. Any `repo` scope, additional OAuth scope, classic token used for repository operations, or reuse of one value for both roles is rejected. Credentials are accepted through a hidden host prompt into separate current-user-owned non-symlink 0600 files with 30-day default and 90-day maximum operator-recorded expiration. GraphQL verification proves the exact user/owner/Project identity and read or write operation. OAuth scope headers provide exact scope evidence; no claim of per-Project narrowing or API-verifiable expiration is made.

The authorized user-Project spike first evaluated GitHub App user-access tokens and proved that path unsupported. The classic PAT model replaces it under the operator's explicit approval. Organization-owned Projects remain outside this change. No refresh token, App key, or authorization header enters configuration or journals.

### Record the unsupported interactive App user-token result

The authorized 2026-12-14 spike used GitHub's device flow with an exact repository restriction and produced an eight-hour bearer token with empty OAuth scope and the expected viewer. No refresh token was persisted. The exact disposable user Project query returned `FORBIDDEN: Resource not accessible by integration`, so the fresh interactive GitHub App user-token approach is unsupported and must not reach a Project adapter.

Independent architecture review permitted deterministic repository-side work and repository/PR checks while the credential model was unresolved. The operator rejected organization ownership and explicitly approved option 2, so task 2.2 now uses the narrowly scoped classic PAT model above. Fresh delivery snapshots, publisher Project insertion, lifecycle Project mutations, activation, and acceptance require that model's exact scope and Project verification; repository-only work must still not be represented as full M3 acceptance.

### Use an item-scoped ordered state machine

Journal transitions are `planned` → `publication-verified` → `project-verified` → `run-linked` → `implementation-committed` → `review-approved` → `pushed` → `pr-created` → `awaiting-human-merge` → `complete`. A configured Project and fresh delivery snapshot are mandatory because existing eligible-issue selection depends on them; there is no repository-only `project-skipped` completion path. Each accepted publication, Project item, run, commit, review, push, and PR identity is written before dependent work.

Repository/item locks serialize mutations. Journals reuse bounded 0600 atomic writes, deterministic compaction, forbidden credential fields, exact schema validation, and sanitized error classes. Lost responses become uncertain and are reconciled by stable key and remote identity before retry.

Alternative: derive correlation from branch names or issue text on every retry. Rejected because journal-backed exact identities are required when text or remote state changes.

### Bind Git and PR operations to exact run evidence

Commit preparation accepts only the confined implementer worktree, expected branch, and exact baseline/run identity. The baseline must be clean before the implementer run; at commit time the controller records changed paths and the resulting commit/tree hashes and rejects unrelated pre-existing changes or symlink escapes. It does not claim that path-only approval proves safe content.

The existing independent reviewer runs after the implementer commit and before push. Push and PR creation require accepted review and quality evidence for the exact commit/tree. Review fixes create another implementer commit and return the journal to `implementation-committed`, invalidating the earlier approval; the lifecycle never pushes an ancestor merely because it was reviewed.

Push uses the canonical HTTPS remote, command-scoped credentials, disabled prompting/tracing/hooks, and exact remote-head reconciliation without force-push. PR create/update reuses host-job head/base/run/check validation and deterministic branch markers. Terminal state is `awaiting-human-merge` until a later status operation verifies the exact merged PR and merge commit. No lifecycle command exposes a merge action.

### Make activation and acceptance conditional on proved authority

Deterministic tests run entirely with fake transports and generated test keys. Live mutation starts only after separate operator confirmation and successful credential prechecks. Existing PAT configurations retain their current behavior; M1 `pending-app` remains refused until M2 activation and the required Project credential path both succeed. The same Project-read path must produce a fresh delivery snapshot before existing `next` selection and lifecycle launch are allowed.

Live acceptance uses disposable resources and records unsupported cases without broadening authority. Remote repositories, Projects, Apps, installations, and branches are not automatically deleted.

## Risks / Trade-offs

- **Classic PAT scope is broader than exact Project narrowing and expiration is operator-recorded** → permit only exact `read:project`/`project` scopes with no `repo` scope, separate roles, short expiration, and explicit documentation of those limits.
- **GitHub App user-access-token support differs from installation tokens** → the read-only spike proved that path unsupported, so no App user-token adapter or refresh-token design is used.
- **Issue and Project operations can partially succeed** → item-scoped locks, accepted-identity journals, stable-key reconciliation, and explicit uncertain states prevent blind retries.
- **Implementation worktrees contain intentional changes** → record exact paths and commit/tree hashes, reject unrelated pre-existing content, and require independent review of the exact revision before push.
- **Additional per-operation credentials add latency** → prefer explicit bounded operations over shared cached authority.
- **Human merge remains a manual boundary** → report exact PR/check evidence and never disguise it as complete automation.

## Migration Plan

1. Review and validate the credential feasibility design; run only the separately authorized read-only user-Project spike before committing to a Project credential adapter. Record the unsupported App user-token result and obtain explicit option-2 approval for scoped classic PATs.
2. Land journal and issue/Project reconciliation with deterministic tests, then exact commit/push and PR adapters, without changing existing repository configuration.
3. Complete independent security review, strict OpenSpec validation, and the full quality gate.
4. Run authorized disposable acceptance only after all required credential prechecks pass; preserve the human PR merge and record unsupported external cases honestly.
5. Roll back code/configuration through protected PRs. Preserve remote resources and prior journals during rollback; no automatic deletion.
