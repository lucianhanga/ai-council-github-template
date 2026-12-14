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
- No implicit classic-PAT exception, organization migration, or claim that GitHub App user-access tokens support user Projects before a live spike proves it.

## Decisions

### Compose a focused lifecycle controller with existing adapters

Keep `tools/council_publish.py` as the sole owner of approved issue create/edit and initial Project insertion. The new `tools/council_github_lifecycle.py` starts by verifying a complete publication revision and its accepted stable-key/issue/Project identities; it does not migrate or fork `publication.json`. A bounded publication-lock read verifies the starting snapshot, then releases before the lifecycle repository/item lock is acquired. Later publication revisions conflict with an active lifecycle attempt rather than mutating the same correlation.

The lifecycle controller handles subsequent issue state/comments/labels/milestones, Project fields/dependencies, exact-run commits, pushes, and PRs. Reuse automation run/worktree identity, host-job PR/check evidence, and M2 credential custody without duplicating planning approval or provider launch logic.

Alternative: extend each existing module independently or reimplement publication in the lifecycle controller. Rejected because distributed or competing journals would undermine retry correlation and the existing `next` publication contract.

### Separate repository and Project credential contracts

Repository issue/branch/PR operations reuse M2 operation credentials. Delivery collection, publisher Project insertion, and lifecycle Project operations depend on a narrow `project-read`/`project-write` provider that returns exact user/owner/Project/operation/expiry evidence. Credential values remain in memory and no App key, token, refresh token, device code, or authorization header enters configuration or journals.

Each Project transition requires fresh interactive user authorization scoped to that bounded collection or mutation sequence. There is no background renewal or persisted refresh token; expiry requires another explicit operator action. If the authorization response includes a refresh token, it stays out of every returned value and artifact. If GitHub cannot provide a short-lived user credential with positive scope evidence under those constraints, the path is unsupported.

The first implementation task is a separately authorized, read-only user-Project credential spike. It evaluates this model against the disposable user Project without persistent browser automation or Project mutation. If exact GraphQL read support cannot be proved, the user-Project adapter remains unsupported and the design/tasks must be reviewed again before selecting another credential model. Repository-only work must not be represented as full M3 acceptance.

Alternatives: organization-owned Projects fit the existing installation-permission model but require separately approved organization provisioning. Classic PATs are GitHub's documented user-Project path but are broader and conflict with M2's positive fine-grained scope-verification boundary. Neither is silently substituted.

### Record the unsupported interactive App user-token result

The authorized 2026-12-14 spike used GitHub's device flow with an exact repository restriction and produced an eight-hour bearer token with empty OAuth scope and the expected viewer. No refresh token was persisted. The exact disposable user Project query returned `FORBIDDEN: Resource not accessible by integration`, so the fresh interactive GitHub App user-token approach is unsupported and must not reach a Project adapter.

Independent architecture review permits deterministic repository-side work and repository/PR checks, while fresh delivery snapshots, publisher Project insertion, lifecycle Project mutations, activation, and full acceptance remain blocked. Before task 2.2, the proposal, credential deltas, and tasks must be revised for a separately approved supported model. Organization-owned repository/Project resources with exact `organization_projects` verification are the review recommendation and require explicit organization provisioning approval. Classic OAuth/PAT scope is not approved because it does not meet the M2 least-privilege evidence boundary.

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

- **User-access-token support or OAuth lifecycle differs from installation tokens** → begin with a read-only spike and stop before Project mutations or persistent refresh-token design when support is absent.
- **Issue and Project operations can partially succeed** → item-scoped locks, accepted-identity journals, stable-key reconciliation, and explicit uncertain states prevent blind retries.
- **Implementation worktrees contain intentional changes** → record exact paths and commit/tree hashes, reject unrelated pre-existing content, and require independent review of the exact revision before push.
- **Additional per-operation credentials add latency** → prefer explicit bounded operations over shared cached authority.
- **Human merge remains a manual boundary** → report exact PR/check evidence and never disguise it as complete automation.

## Migration Plan

1. Review and validate the credential feasibility design; run only the separately authorized read-only user-Project spike before committing to a Project credential adapter.
2. Land journal and issue/Project reconciliation with deterministic tests, then exact commit/push and PR adapters, without changing existing repository configuration.
3. Complete independent security review, strict OpenSpec validation, and the full quality gate.
4. Run authorized disposable acceptance only after all required credential prechecks pass; preserve the human PR merge and record unsupported external cases honestly.
5. Roll back code/configuration through protected PRs. Preserve remote resources and prior journals during rollback; no automatic deletion.
