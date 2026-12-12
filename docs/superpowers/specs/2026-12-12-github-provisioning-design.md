# GitHub Provisioning and Delegated Council Operations Design

Status: Proposed for review. No provisioning or credential implementation has started.

Epic: [#102](https://github.com/lucianhanga/ai-council-github-template/issues/102)

## Intent

Give an operator one host-run setup flow that creates an AI Council repository from the template, configures protected `main` and CI, creates a GitHub Project, installs repository-scoped ongoing authority, clones/starts the isolated council, and manages approved issues, project state, branches, commits, and pull requests.

The desired result is automation without making a long-lived credential part of the repository or giving provider processes a cross-repository control plane.

## Goals

- Idempotent repository and Projects v2 provisioning with explicit human initiation.
- Separate one-time provisioning authority from ongoing repository authority.
- Host-only credential custody with short-lived, operation-scoped tokens.
- Managed issue, Project, branch, commit, and PR lifecycle using existing journals and exact-run evidence.
- Supervised merges first; narrowly delegated merges only after a separate policy milestone.
- Repeatable per-repository isolation for multiple repositories.

## Non-goals and anti-goals

- No long-lived token stored in Git, `.ai/council/project.json`, browser content, CAO provider environments, prompts, logs, issues, or journals.
- No direct push to protected `main`, ruleset bypass, automatic repository deletion, or unattended credential rotation.
- No ongoing Administration, Workflow-file, Secrets, or Variables authority by default.
- No public dashboard endpoint, webhook service, shared multi-tenant credential plane, or fleet-wide provider credential store in this iteration.
- No claim that an agent prompt is an access-control boundary.

## Existing foundation

Reuse rather than replace:

- `tools/council_github.py`: bounded read-only Projects snapshots and preserved last-complete observations.
- `tools/council_publish.py`: stable-key issue/milestone reconciliation, native dependencies, host-only read/write credentials, and recoverable journals.
- `tools/council_host_jobs.py`: host-only publication/PR broker with exact repository, run, head/base, and required-check evidence.
- `tools/council_automation.py` and `tools/council_runs.py`: isolated worktrees, fixed providers, and exact terminal/session/incarnation correlation.
- `tools/council_jobs.py`: durable bounded jobs, recovery, and sanitized event history.

The missing capabilities are provisioning, App authentication/credential lifecycle, and an explicit delegation policy.

## Approaches considered

### Repository-scoped personal access tokens

A fine-grained PAT restricted to one repository is a useful fallback and fits the current 0600 host-file adapter. It is not the preferred ongoing model: GitHub requires user interaction to create it, rotation/revocation remain manual, and fine-grained PATs have feature limitations including user-account Projects. Classic PATs are broader and are not recommended.

GitHub can prefill a fine-grained token form, but the operator must make the final authorization decision. PAT creation must not be represented as a fully unattended API capability.

Reference: [Managing personal access tokens](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens).

### Host-only GitHub App — recommended

Register or adopt a least-privilege GitHub App and install it only on approved repositories. The App private key remains in host-owned protected storage. The host broker mints installation tokens for one repository and the minimum permissions required by each operation. Tokens expire after one hour and are kept in memory where practical.

GitHub supports narrowing installation tokens to selected repositories and permissions. The App manifest flow can streamline registration while retaining explicit user registration and installation decisions.

References:

- [Authenticating as a GitHub App installation](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation)
- [Registering a GitHub App from a manifest](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-from-a-manifest)

### Hosted multi-tenant control service

Rejected for this iteration. It introduces public ingress, webhook/key custody, tenant isolation, availability, and operational complexity that conflict with the current loopback, one-host/per-repository design.

## Target operator flow

```text
Run host setup wizard
  → Confirm owner, repository name, visibility, template, and local path
  → Authorize one-time GitHub provisioning on the host
  → Create repository + protected main + required CI + Project
  → Register/adopt and install AI Council GitHub App for this repository only
  → Clone and start the repository's isolated council
  → Council manages approved issues, Projects, branches, commits, and PRs
  → Human merge initially; separately approved delegated merge later
```

No token is handed to the enabled repository. Host-side workers receive a short-lived credential only for a fixed operation.

## Authority and credential boundaries

### One-time provisioning identity

Used only for repository creation, initial ruleset/CI configuration, Project creation, and initial clone/setup. It is separate from ongoing council authority and may use the host GitHub CLI's own authenticated session. It is never mounted into either repository container.

### Ongoing GitHub App identity

Default repository permissions:

- Metadata: read.
- Contents: read/write for task branches and commits.
- Issues: read/write.
- Pull requests: read/write.
- Actions/checks: read for CI evidence.
- Projects: read/write where supported for the account type.

Excluded by default:

- Repository administration/rulesets.
- Workflow-file writes.
- Secrets and Variables.
- Repository deletion or transfer.
- Branch-protection bypass.
- App installation management.

Administration needed during provisioning belongs to the bootstrap identity, not the ongoing App installation.

### Secret storage

App private keys use an M0-approved host storage mechanism, such as an OS keychain or current-user-owned non-symlink 0600 files outside every repository. Installation tokens are memory-only where practical. Remote URLs, command arguments, job evidence, API diagnostics, and logs must not contain credentials. Git authentication must use a redacted ephemeral credential mechanism rather than persisting token-bearing remote URLs.

M0 must choose a reviewed JWT/signing implementation or verified external adapter; do not invent an ad-hoc cryptographic implementation or silently add an unpinned dependency.

## Proposed component boundaries

- `tools/council_provision.py`: host-only repository/Project preview, apply, status, and reconcile with fixed routes and bounded journals.
- `tools/council_github_app.py`: App registration/adoption, installation verification, JWT/token exchange, permission checks, rotation, and revocation support.
- Project provisioning adapter: exact Projects v2 fields/options and stable remote identity reconciliation.
- `tools/council_host_jobs.py`: consume the credential broker instead of ambient `gh` authentication; retain fixed PR evidence and add only reviewed operation families.
- Existing publisher/automation/job models: extend their current stable-key and exact-run contracts rather than adding a second orchestrator.

These names are design proposals for M0, not permission to create all components in one change.

## Provisioning and recovery model

Every provisioning run supports preview, apply, status, and reconcile. Preflight validates owner, repository name, visibility, template, local path, existing identities, and available permissions. Journals contain only operation identity, requested/accepted remote IDs, timestamps, status, and sanitized outcomes.

Repository names alone are not proof of an adoptable resource. Existing repositories/projects must match expected ownership and stable markers; human-owned or ambiguous resources conflict. Interrupted or uncertain operations are reread before retry. Partial resources are preserved for explicit reconciliation and never deleted automatically.

## Managed lifecycle and merge policy

M3 manages:

- Issue create/edit/close/reopen, comments, labels, and milestones.
- Project insertion, status, iteration, priority, and native dependencies.
- Branch creation, exact-worktree commits, and authenticated pushes to task branches only.
- PR create/update/checks/reconciliation with exact repository and run evidence.
- Plan item → issue → implementation run → commit → PR correlation.

M1–M3 retain human merge approval. M4 may add an explicitly human-approved policy for unattended merge only when the exact head/base, required checks, required reviews, and unchanged evidence are freshly verified. Protected files, workflows, security configuration, rulesets, and credential changes require separate approval. M4 requires an explicit update to `.ai/council/POLICY.md`; this design does not authorize that change.

## Multiple repositories

Repeat isolated onboarding for each repository. Each keeps its own Compose project, worktrees, provider home, host broker capability, and repository-scoped App access. A host registry may contain non-secret installation metadata for reconciliation, but providers must not gain a cross-repository fleet or credential API. A shared fleet dashboard is a separate future decision.

## Acceptance strategy

Use deterministic fake-transport/real-Git tests for every milestone and separately authorized disposable-live resources for external acceptance. Cover:

- Supported user/organization repository and Project creation.
- Repeated apply, partial creation, uncertain responses, rate limits, and concurrency without duplicates.
- Wrong installation, excessive/missing permissions, expired/revoked tokens, rotation, and reinstall.
- Repository rename/transfer/deletion/recreation and Project recreation identity conflicts.
- Issue/Project/branch/PR retries and human-edited/closed remote conflicts.
- Exact stale-head, missing-check, missing-review, protected-file, and policy-mismatch merge refusal.
- No credential leakage in Git, browser/API output, provider environments, logs, issues, journals, or process diagnostics.
- Untrusted issue text cannot select arbitrary routes, repositories, permissions, or credential operations.
- No direct protected-main writes or automatic resource deletion.

## Decisions requiring approval in M0

1. Approve GitHub App as primary and PAT as fallback.
2. Choose App ownership and host key storage for supported platforms.
3. Confirm user versus organization support for the first live acceptance.
4. Confirm webhook-less polling for the initial iteration.
5. Confirm supervised merges through M3 and a separately approved M4 delegation policy.

## Delivery milestones

- [#103](https://github.com/lucianhanga/ai-council-github-template/issues/103): M0 security design and permission contract.
- [#104](https://github.com/lucianhanga/ai-council-github-template/issues/104): M1 repository and Project provisioning.
- [#105](https://github.com/lucianhanga/ai-council-github-template/issues/105): M2 GitHub App onboarding and credential broker.
- [#106](https://github.com/lucianhanga/ai-council-github-template/issues/106): M3 managed development lifecycle.
- [#107](https://github.com/lucianhanga/ai-council-github-template/issues/107): M4 delegated merge policy and operational visibility.
