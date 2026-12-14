# Tasks

## 1. Host command, custody, and recovery foundation

- [x] 1.1 Add failing launcher tests for local-only `github-app` preview, every fixed subcommand, explicit confirmation, and unknown/duplicate/conflicting arguments before key reads, GitHub, providers, or configuration writes; implement thin dispatch and updater registration, document the command family, and verify launcher/update tests pass.
- [x] 1.2 Add failing tests for component-wise no-follow 0700/0600 App key storage, wrong owner/mode/symlink refusal, atomic replacement, bounded OpenSSL RS256 signing, fixed JWT claims, unavailable/unsafe adapter handling, and no key material in arguments/output/logs; implement the key/signing adapter and verify focused tests with a generated test-only key pass.
- [x] 1.3 Add failing tests for bounded secret-free App/repository journals, forbidden credential fields, App/repository interprocess locks, ordered lifecycle phases, deterministic compaction, and uncertain/recreated identity conflicts; implement the recovery model and verify focused concurrency/interruption tests pass.

## 2. App onboarding and installation verification

- [x] 2.1 Add failing fake-transport tests for private manifest previews, random state/inactive webhooks/minimum permissions, hidden transient-code handling, exact register/adopt identity checks, excessive/wrong App refusal, and protected returned-key storage; implement registration/adoption and verify no code/key enters Git, output, journals, or provider data.
- [x] 2.2 Add failing tests for exact installation ID/App/owner/repository-node matching, selected-repository and complete permission-ceiling verification, wrong/ambiguous/changed/recreated installation refusal, and sanitized doctor output; implement installation verification/doctor and verify focused tests and documented operator flow pass.

## 3. Token broker, lifecycle, and fallback

- [x] 3.1 Add failing fake-transport tests for every closed operation-permission map, exact installation/repository IDs, current App verification before minting, bounded JWT/token REST requests, exact response permissions/repository, near-expiry/malformed/revoked/over-scoped tokens, in-memory-only issuance, and no fresh-token retry after uncertainty; implement token issuance and verify focused security tests pass.
- [x] 3.2 Add failing tests for replacement-before-revocation rotation, interrupted rotation/revocation, explicit reinstall reconciliation, PAT preview/expiry bounds, exact repository/permission verification, classic/non-expiring/unverifiable PAT refusal, and separate read/write custody; implement lifecycle/PAT flows, document unsupported account/API limits honestly, and verify focused recovery tests pass.

## 4. Existing operations and protected activation

- [x] 4.1 Add failing collector tests proving App-ready delivery reads use broker-verified credentials without OAuth scope-header assumptions while PAT behavior, query bounds, stale snapshots, and dashboard side-effect freedom remain unchanged; implement the credential adapter, update operator guidance, and verify delivery tests pass.
- [x] 4.2 Add failing publication tests proving App-ready applies independently acquire publication-read/write credentials, issuance failures stop before the affected operation, and existing human approval/PAT separation/journals/conflicts remain unchanged; implement the publisher adapter and verify publication tests pass.
- [x] 4.3 Add failing host-job tests proving App-ready PR operations use only per-process operation credentials with prompting/tracing disabled, ruleset-aware required-check discovery fails closed, pending-app remains refused, legacy behavior is not silently migrated, and no merge authority is added; implement the adapter and verify host-job tests pass.
- [x] 4.4 Add failing real-Git/fake-transport tests for clean confined activation branches, exact non-secret configuration changes, operation prechecks, one migration commit/PR, dirty/changed/human-edited conflicts, lost-push/PR recovery, and awaiting/verified human merge; implement activation and status recovery, update usage/bootstrap/roadmap guidance, and verify activation/update tests pass.

## 5. Integration, review, and live acceptance

- [x] 5.1 Run focused suites, the complete quality gate, and strict OpenSpec validation; complete independent security/architecture review of manifest handling, key custody, OpenSSL/JWT claims, permission maps, token transport, PAT verification, activation authority, and recovery, fix every verified Critical/Important finding, and rerun affected checks.
- [x] 5.2 After separate operator confirmation for private App registration/adoption and selective installation, use the existing disposable `lucianhanga` repository/Project to exercise onboarding, delivery reads, approved publication, PR operations, activation PR, cross-repository denial, expiry/revocation, rotation/reinstall, and secret inspection; record unsupported external cases honestly, preserve the activation PR's human merge, and remove generated test artifacts without automatic remote deletion.

  Live-acceptance gate: planning creates no App, key, token, installation, or configuration mutation. The apply implementation must obtain the operator's explicit confirmation before these external writes. Real rate limiting and unsupported organization/PAT combinations must not be claimed without evidence.

  Live evidence (2026-12-14): App `6207742` was adopted and installation `192729436` verified for only `lucianhanga/ai-council-live-20261213t104348z`; doctor passed. Installation-wide token handling and the exact user-account repository-permission ceiling were regression-tested against GitHub's observed responses. Repository-scoped PR credentials created and read back draft PR #2, then closed it without merging. Cross-repository credential use was refused before transport. GitHub omitted `organization_projects` from the user installation and its token responses, so delivery-read, publication-read, and publication-write failed exact-scope validation. Activation stopped at that precheck before any remote branch, PR, or configuration mutation; the clean clone remains at the M1 merge commit with `pending-app`. Host key/journal/Git/configuration inspection found no reusable credential. The final 513-test quality gate and strict OpenSpec validation passed; real rate limiting was not deliberately induced, and PAT acceptance remains unsupported without positive complete-scope evidence. Installation `192729436` was then explicitly revoked, remote absence was verified, and subsequent credential issuance was refused. The operator reinstalled only the same repository as installation `192784753` and generated a distinct replacement key; reinstall reconciliation, replacement verification, local key rotation, doctor, and post-rotation PR-read issuance passed. GitHub provides no supported old-key revocation API here, so deleting the older UI-listed private key remains an explicit operator action. The temporary manifest server/HTML were removed; no remote repository, Project, App, installation, or branch was deleted automatically.

## Workflow follow-up

- Commit, open a protected PR, wait for required checks, merge after the authorized review decision, and clean up the task worktree/branch.
- After acceptance, archive the change and sync `github-credential-broker`, `delivery-visibility`, `approved-publication`, and `launcher-automation` main specs.
- Continue epic #102 with #106 through a separate M3 OpenSpec proposal; do not start M4 or change delegated-merge policy implicitly.
