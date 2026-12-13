# Tasks

## 1. Request, identity, and journal contract

- [x] 1.1 Add failing tests for bounded owner/repository/template/visibility/Project/path validation, canonical case/control-character handling, escaped preview output, deterministic request-key journal lookup, and stable nonce-derived remote request IDs, and no runner/remote mutation/clone during preview; implement request validation/planning and verify focused tests pass.
- [x] 1.2 Add failing tests for secure locked host journals, owner/mode/no-follow checks, 64 KiB/100-transition bounds and deterministic compaction, ordered phases, and forbidden credential fields; implement the journal model and verify focused tests pass.
- [x] 1.3 Add failing tests for deterministic request-key journal lookup and unguessable nonce-derived repository/ruleset/Project/branch/PR markers, including retry with only the original request fields after a crash before repository creation, persisted marker absence, preexisting/ambiguous marker refusal, and repository-plus-path locks for different concurrent request IDs; implement identity/lock helpers, document status/reconcile versus apply authority, and verify focused tests pass.

## 2. Protected repository and setup integration

- [x] 2.1 Add failing fake-transport tests for fixed bounded `gh` calls, exact template node/head verification, account type, scope (`repo`/`project`), organization role/SSO/policy, private-plan/ruleset support, Project permission, rate-limit classification, and permission denial; implement host preflight and verify no host token is read or exposed.
- [x] 2.2 Add failing real-Git/fake-GitHub tests for the exact protected-main ruleset, exact preflight-template/generated-tree equality with distinct generated commit IDs, canonical HTTPS remote, command-scoped `gh auth git-credential` helper for clone/fetch/push with prompting/tracing disabled, no persisted Git credential/config change, lost-push head reconciliation, isolated setup branch/commit, exact setup PR, and awaiting-human-merge state; implement repository/setup integration and verify focused tests pass.
- [x] 2.3 Add failing tests proving an M1-generated `pending-app` configuration disables ambient host publication/PR operations until M2 or a distinct approved ongoing credential while preserving existing repositories; implement that guard and document the interim boundary.

## 3. Projects, clone, and orchestration

- [x] 3.1 Add failing fake-transport tests for exact user/organization identity, Project create/link and deterministic markers, Status/Iteration/Priority/Estimate field reconciliation, exact ID mappings, changed/recreated/preexisting identities, and permission failures; implement Projects v2 support and verify focused tests pass.
- [x] 3.2 Add failing real-Git tests for occupied/unrelated/symlinked paths, related dirty clones, conflicting setup branches, and no-follow configuration writes that preserve `profile`/`test_command`; implement confined cloning/configuration and verify existing files and Git state remain unchanged.
- [x] 3.3 Add failing orchestration tests for complete phase order plus repeated apply, lost repository/ruleset/Project/field/link/push/PR responses, partial recovery, ambiguous same-title resources, concurrent requests, and journal saturation; implement the resumable controller and verify no duplicate remote/local work or mutation during status/reconcile.

## 4. Integration and acceptance

- [x] 4.1 Add failing launcher tests for preview/apply/status/reconcile dispatch and invalid-argument refusal before mutation; implement the fixed `provision` dispatch, register managed controller/tests in the updater, update usage/bootstrap/roadmap links including ruleset-aware check integration deferred to M2/M3, and verify launcher/update regressions pass.
- [x] 4.2 Run strict OpenSpec validation and the full quality gate; complete independent architecture/security review of the permission matrix, rulesets, Projects, key/token custody, Git helper, clone paths, target locks, and recovery, fix every verified critical or major finding, and rerun affected checks.
- [x] 4.3 With separately authorized disposable `lucianhanga` user resources, exercise provision, repeat/reconcile, interrupted/partial recovery, rate-limit/permission denial, secret inspection, and setup-PR integration; record organization support as disabled/unverified unless a separate authorized enablement change adds it, record unverified external cases honestly, and remove generated test artifacts without automatic remote deletion.

  Acceptance note: authorized public live acceptance completed for `lucianhanga/ai-council-live-20261213t104348z`, Project #23, ruleset #29418619, and setup PR #1. Repeat apply and reconcile reused exact identities; initial/partial GitHub failures were recovered without duplicate resources. Live schema validation exposed and fixed complete ruleset parameters and required Project option color/description metadata. Invalid-credential status was denied with a sanitized error and recovered by normal status. Project configuration, Git config, and the locked 0600 journal contained no credential-shaped content; no persistent Git helper was stored. Setup PR quality-gate passed and the PR remains open for human merge. Real rate limiting was not deliberately induced; bounded fake-transport classification covers it. Organization support remains disabled/unverified, and no remote resources were deleted automatically.

## Workflow follow-up

- Commit, open a PR, wait for required checks, merge after human approval, and clean up task worktrees/branches.
- Archive the integrated change and sync `github-provisioning` plus `launcher-automation` main specs.
- Continue epic #102 with #105 and a separate M2 OpenSpec change; do not start M3/M4 implicitly.
