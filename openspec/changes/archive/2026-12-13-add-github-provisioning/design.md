# Design

## Context

See proposal.md, both capability deltas, and the saved epic roadmap. No repository provisioning controller exists today. Existing GitHub read/publish/PR operations run on the host with separate credential files or ambient `gh` authentication; each repository has isolated CAO/dashboard services. This change records the complete M0 authority contract and implements only M1 repository/Project provisioning.

## Goals / Non-Goals

**Goals:** explicit least-privilege provisioning; operation-level permission and threat contracts; deterministic remote identity/recovery; protected repository and Project setup; safe clone/setup PR; portable host secret custody; clear M2/M3/M4 boundaries.

**Non-Goals:** no M2 token broker implementation, M3 lifecycle expansion, M4 delegated merge, public App/service, webhook listener, multi-tenant credential plane, automatic remote deletion, or direct protected-main setup.

## M0 operation permission contract

The following matrix is normative. Every implementation task and live denial test maps to one row.

| Operation | M1 one-time host bootstrap | M2 ongoing App | PAT fallback |
|---|---|---|---|
| Read exact template metadata/content | Public read or repository Contents/Metadata read | Metadata + Contents read | Metadata + Contents read; no broader scope |
| Create repository from template | Authenticated user with repository-create right for the owner; `repo` for private creation | Not performed through an installation token | Same user right; App installation is still preferred for ongoing work |
| Configure repository ruleset | Repository administration right, supported plan tier, `repo`, and any required org/SSO authorization | No ongoing Administration permission | Separate one-time Administration permission only when explicitly required; never the ongoing default |
| Create/link/mutate Projects v2 and fields | Project write (`project`, not merely `read:project`) plus owner-appropriate rights | Projects read/write for the exact owner | Projects write only where GitHub supports that account type; otherwise require App |
| Read delivery Project/snapshot | `read:project` plus minimum repository read | Projects read + Metadata/Contents read | `read:project` + Metadata/Contents read, without Project write |
| Clone/fetch repository | Private repository read through host `gh`; no token inspection | Contents read | Contents read |
| Push setup/task branch | Contents write through the constrained host Git credential helper | Contents write | Contents write restricted to the exact selected repository |
| Create/read setup or task PR | Pull requests write plus Contents read | Pull requests write + Contents read | Pull requests write + Contents read |
| Publish approved issues/milestones/dependencies in M3 | Not part of M1 ongoing authority | Issues read/write + Projects write when configured + Metadata read | Issues write + minimum Project permission where supported |
| Merge PR in M4 | Disabled by default | Disabled until explicit M4 policy; then Pull requests write + Contents write with exact evidence | Disabled by default |
| Modify workflows, secrets, variables, security settings, or rulesets after setup | Separate explicit human operation | Never granted by default | Never granted by default |

Organization repository creation additionally requires the organization role/policy to permit creation and any applicable SSO authorization. Project mutations and private-repository rulesets must not be attempted with an unspecified scope or unsupported account/plan.

## Account and prerequisite preflight

Support user owners through exact API identity and permission checks, never inferred owner type. Reject organization owners in M1 as unsupported rather than attempting provisional acceptance. Organization provisioning is designed for a later milestone and must not be claimed before explicit resources and acceptance exist.

Preview performs only local validation. Apply/reconcile preflight uses bounded fixed reads to establish:

- authenticated account and exact owner type;
- source repository node ID, `is_template`, default branch, and current default-branch head OID;
- required token scopes (`repo` for private repository operations, `project` for Project writes, and minimum organization scopes where applicable);
- organization role, repository-creation policy, SSO authorization, and PAT restrictions;
- owner plan/tier support for private-repository rulesets. If the target is private and rulesets are unavailable on that tier, fail before repository creation and explain that public visibility or an upgraded plan is required;
- Project read/write capability for the exact owner.

These checks establish evidence, not permission to escalate. Mutation-time denial still records the accepted phase and does not trigger a broader credential fallback.

The first and only M1-supported disposable-live target is a unique repository and Project under the authenticated `lucianhanga` user account, created only when that live run is separately authorized. M1 rejects organization owners as unsupported before mutation. Organization support is designed for a later milestone and remains disabled until an explicit owner, disposable resources, and live acceptance are authorized. No live resource is created by this planning change.

## Account, App ownership, and ongoing authority

M2 registers or adopts one private App per operator-selected user/organization owner, not a public shared App. App registration uses GitHub's manifest flow with random state and an inactive webhook configuration; no public callback/webhook service is introduced. Installation is explicit and repository-selective. The same owner-scoped App may serve multiple approved repositories, with repository-narrowed tokens and no provider-visible cross-repository authority.

M1 uses the host GitHub CLI only for one-time provisioning. It never reads or prints the host token and never copies host authentication into a provisioned container. M2 replaces ongoing read/publish/PR use of that bootstrap identity with the App broker. Until then, an M1-generated delivery configuration marks host publication/PR operations as `pending-app`, and the host broker refuses those operations unless a distinct approved ongoing credential is configured. Missing this field on existing repositories preserves current behavior.

## Key custody, token lifetime, and PAT fallback

The portable M2 baseline stores App private keys at `$HOME/.config/ai-council/github-apps/<app-id>/private-key.pem` with 0700 directories and a current-user-owned non-symlink regular 0600 file, written atomically with no-follow traversal. Private keys are persisted **only** in that approved key store and are never copied into metadata, journals, logs, command output, Git, or diagnostics. OS keychain storage may be added later.

Installation tokens are created with exact `repository_ids` and operation-specific permissions, retained in memory only, and expire within GitHub's one-hour maximum. Mint on demand before each operation, require at least five minutes of remaining validity, and never refresh in the background. If a token expires during an operation, classify the outcome as uncertain, reconcile exact remote state, and require a new explicit operation; never retry automatically with a fresh token. Host-only App-key rotation creates and verifies a replacement before revoking the old key; key loss or suspected compromise revokes/replaces the key without involving providers. Installation-token revocation/uninstall remains a host-only explicit operation, and all active outcomes reconcile before credential changes.

The PAT fallback is a prefilled fine-grained-token creation link with default 30-day and maximum 90-day expiration and minimum owner permissions. GitHub's prefill interface does not select an exact repository; the operator must manually select only the intended repository, and the broker must verify repository and permission scope before accepting the PAT. If available interfaces cannot positively verify that complete scope, the PAT is rejected; a successful operation is not proof that excessive scope is absent. Non-expiring tokens are refused. PAT files use the existing current-user-owned non-symlink 0600 host-file contract, separate read/write files, host-only rotation, and documented revocation. Unsupported account/Project combinations fail honestly and require the App path.

## Host transport and input/output safety

Use fixed argument arrays for `gh`, `gh api`, `gh project`, `gh repo`, and `git`; never interpolate a shell command. Reuse existing API host/version conventions, cap command time and output, sanitize diagnostics, and reject unexpected hosts, redirects, or identities. Preview performs local validation only. Status and reconcile may use fixed remote reads and sanitized journal writes; only apply performs remote mutations.

Validate and canonically serialize owner/name, template, visibility, Project title, and local path. Owner and repository syntax is bounded; Project titles and paths reject control characters/newlines and are escaped for terminal output. Visibility defaults to private with an explicit public option. Canonical request JSON uses sorted keys and UTF-8; owner/repository identity comparison follows GitHub case-insensitive behavior while preserving the accepted remote spelling. The SHA-256 of that canonical request is the deterministic `requestKey` used to locate the journal before any remote resource exists. A 128-bit random creation nonce is generated once and persisted in that journal before any remote mutation. The separate remote request ID is the SHA-256 of canonical request JSON plus that nonce, making it stable for that journal and unguessable before creation. Every retry using the original request fields computes the same requestKey, locates the journal, and reuses its nonce/request ID; missing or mismatched nonce data fails closed.

## Deterministic resource identity and target concurrency

Use the full request ID in non-secret remote markers:

- Repository description: `AI Council managed repository [request:<request-id>]`.
- Ruleset name: `AI Council protected main [request:<request-id>]`.
- Project title: the requested title plus ` [ai-council:<request-id>]`; the full ID is also written to the Project's description when supported.
- Setup branch: `chore/ai-council-provisioning-<first-12-request-id>`; a same-prefix different-full-ID branch conflicts.
- Setup PR title/body: exact full request marker.

Persist marker absence and expected target identities before every create. After an uncertain create, reconcile requires owner, marker, remote metadata, and the persisted prior absence. A preexisting or ambiguous marker fails closed for manual recovery; marker text alone is never adoption evidence.

Journal the template node ID plus reviewed template head OID and tree ID, the generated repository node ID plus generated default-branch head OID and tree ID, ruleset ID/name, Project node ID/number, exact field/option IDs, local path, setup base/head SHAs, PR number, and merge commit when observed. A name or owner alone is insufficient.

Acquire interprocess locks for both the canonical target repository and canonical local path before absence preflight, using stable host lock files, fixed acquisition order, and no-follow 0600 files. Different request IDs targeting either the same repository or same local path therefore cannot both pass an absence preflight. Locks protect the local provisioning controller; remote uniqueness still requires marker/identity reconciliation.

## Journal and authority phases

Store host journals at `$HOME/.config/ai-council/provisioning/<request-key>.json` with 0700 directories and 0600 regular non-symlink files. Use request and target locks, atomic writes, a 64 KiB bound, and at most 100 transition records. Journal data excludes tokens, keys, credentials, raw command errors, and remote response bodies.

Phases are ordered: `validated`, `repository-created`, `repository-protected`, `project-created`, `project-configured`, `cloned`, `setup-pr-created`, `awaiting-human-merge`, and `complete`. Persist exact accepted identity before advancing. A lost/failed command is `uncertain` until reread. Reconcile performs only fixed reads, exact adoption/conflict classification, and journal writes; a subsequent explicit apply resumes unresolved mutations. Status may remotely read the exact setup PR and update the sanitized journal but never mutates GitHub/Git resources.

When transition history approaches its byte/record bound, deterministically compact to current phase, accepted resource map, and latest transition per phase. If those required identities cannot fit, refuse the next mutation without writing or dropping accepted identity. No automatic remote deletion occurs.

## Protected repository and setup Git transport

Preflight verifies `is_template` on the exact source and refuses an unrelated existing target. Create the repository from the template, read its exact node ID/default branch, and require the generated default-branch commit's Git tree to equal the preflight template commit's tree. GitHub may generate a new root commit with a different OID; record both commit identities and never rewrite the generated branch to force OID equality. A tree mismatch is a conflict/uncertain outcome that is never adopted as the expected generation. The explicit template request establishes operator trust; no separate human-reviewed-head claim is made. Create the deterministic active ruleset targeting that branch with pull requests, resolved review threads, required `quality-gate`, zero required approvals only for existing solo-development parity, non-fast-forward protection, and deletion protection. No bypass actor or automatic merge is configured.

Clone through host `gh repo clone` into the explicit path using the canonical HTTPS remote with no embedded credential. Every clone, fetch, and push uses the same command-scoped Git controls: clear ambient helpers, select only `!gh auth git-credential`, enable `credential.useHttpPath`, disable interactive prompting and tracing/credential debugging, and never persist helper configuration. The controller does not read the helper's returned credential.

For the setup branch push, retain all of those controls and additionally:

- Keep the canonical `https://github.com/<owner>/<repository>.git` remote with no token/user info.
- Use command-scoped Git configuration to clear other helpers and select only `!gh auth git-credential`, with `credential.useHttpPath=true`.
- Set noninteractive Git/GitHub prompting off and disable tracing/credential debug output.
- Do not persist helper configuration in `.git/config`; inspect the resulting config, remote, arguments, environment, and diagnostics for credential leakage.
- Read the exact remote branch after push and verify the accepted head SHA before opening the PR. A lost push response is uncertain until that remote read; reconcile never blindly repushes.

Create the setup branch from the exact default-branch head, write only generated delivery configuration, commit using a fixed local provisioner identity, and open the deterministic setup PR after verifying remote head. Provisioning stops at `awaiting-human-merge`; status must verify the exact merged PR and merge commit before `complete`.

M2/M3 must replace the legacy branch-protection-only required-check read in `tools/council_host_jobs.py` with ruleset-aware discovery before using that evidence for the new repository.

## Projects v2 provisioning

Create the deterministic Project through fixed GitHub CLI/GraphQL operations, verify its ID/owner/number and request marker, link it to the exact repository, and create/reconcile:

- Status single-select: Todo, In Progress, Review, Blocked, Done.
- Iteration with 14-day cadence.
- Priority single-select: High, Medium, Low.
- Estimate numeric field.

Discover exact field/option IDs and write delivery mapping only from those IDs. Existing fields are reusable only when identity, type, title, and required options match. Missing permission fails without substituting a partial mapping. No token is written into `.ai/council/project.json`.

## Clone and configuration confinement

The local path must be the explicit canonical destination. Refuse an unrelated existing/nonempty directory, final symlink, or repository. For a related existing clone, verify exact remote and expected revision, preserve dirty worktrees/untracked files, and refuse conflicting setup branches/commits; never clean or reset it.

After clone, use component-by-component no-follow traversal for `.ai`, `.ai/council`, and `.ai/council/project.json`, following the existing updater's `safe_dest` pattern. Refuse any symlinked parent or target. Preserve existing project-owned fields including `profile` and `test_command`; replace only the reviewed delivery object. A template-controlled symlink cannot redirect configuration outside the clone.

The provisioner does not start the host publication/PR broker for the new clone. Generated `pending-app` status causes existing host operations to refuse until M2 or a distinct approved ongoing credential is configured.

## Threat model

| Threat | Required control |
|---|---|
| Malicious or changed template | Record exact template node/head/tree and generated head/tree, require human-reviewed source, do not execute product code during provisioning, and use no-follow configuration writes |
| Untrusted owner/Project/path text | Bounded canonical JSON, fixed argv/API routes, escaped terminal output, and no arbitrary host/endpoint selection |
| Credential theft from host or provider | Never inspect the `gh` token; use host-only key store, memory-only installation tokens, no secret command arguments/logs/Git config, and provider/container exclusion |
| Cross-repository access | Exact remote node IDs, selected App installations, token `repository_ids`, and repository/path locks; no fleet credential API |
| Repository/Project hijacking or stale adoption | Journaled 128-bit creation nonce makes request markers unguessable; combine persisted prior absence and exact accepted identities, conflict on any unexpected remote creation race, and fail closed on ambiguous/preexisting markers |
| Concurrent duplicate work | Request plus repository/path interprocess locks and accepted-operation journals before advancing |
| Protected-branch bypass | Active ruleset, no bypass actor, setup PR, no direct push, and no M4 authority by default |
| Malicious remote error/output | Bounded/sanitized diagnostics, fixed GitHub hosts/routes, no redirects, no raw response persistence |
| Journal saturation | Deterministic compaction retaining accepted identity or fail before mutation without losing accepted state |

## Risks / Trade-offs

- **Account/plan/scope differences** → exact preflight matrix, honest denial, and no broader fallback.
- **Host key files are portable but sensitive** → strict key-store hygiene and optional later keychain support.
- **A lost response can duplicate resources** → deterministic markers, persisted absence, target locks, exact identity reconciliation, and read-before-retry.
- **Git credential helpers vary by host** → command-scoped `gh auth git-credential`, noninteractive bounded tests, and explicit live verification; no token inspection or persisted helper changes.
- **A setup PR adds a manual step** → intentional protection of source-of-truth `main`.
- **No webhooks means slower freshness** → retain current explicit host sync/polling and no public listener.
- **M2 introduces signing risk** → one reviewed pinned `cryptography` dependency and fixed RS256 implementation, separate from M1.

## Migration Plan

Existing repositories are unchanged. The updater adds only the provisioning command and controller/tests after review; updates do not contact GitHub or change project configuration. Rollback removes the launcher path while preserving remote resources and host journals for explicit reconciliation. M2/M3/M4 each require a focused OpenSpec change after the predecessor is accepted.
