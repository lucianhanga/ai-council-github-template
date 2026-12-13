# Proposal

## Why

M1 provisions repositories and Projects but intentionally leaves their ongoing host publication and PR operations in `pending-app`; existing read/write paths otherwise depend on long-lived PAT files or ambient GitHub CLI authority. M2 must enable the approved ongoing operations without placing reusable credentials in the repository, browser, provider environment, or journals.

## What Changes

- Add a host-only GitHub App onboarding flow for manifest registration or exact existing-App adoption, explicit repository-selective installation, and exact App/installation/repository identity verification.
- Add protected host key custody and bounded OpenSSL-backed RS256 signing through the approved external-adapter option, without a new package dependency or CI workflow change.
- Mint short-lived installation tokens on demand for the exact repository and operation permission set, retain them in memory, and refuse stale, excessive, ambiguous, revoked, or wrong-installation credentials.
- Add explicit host CLI doctor, key rotation, revocation, reinstall/recovery, and expiring repository-scoped fine-grained PAT fallback flows with sanitized journals and no unattended credential mutation.
- Migrate an exact M1 `pending-app` configuration to an App-enabled state only after verified installation and operation checks; existing PAT-based repositories retain their current behavior unless explicitly migrated.
- Route existing delivery snapshot collection, approved plan publication, and host PR operations through fixed broker adapters while preserving human approval, idempotent journals, exact-run evidence, and supervised merges.
- Prove cross-repository denial, permission narrowing, expiry/revocation, rotation/reinstall recovery, and secret confinement with deterministic tests, independent security review, and separately authorized use of the existing disposable `lucianhanga` resources.
- Do not add browser/provider credential access, public webhook service, M3 lifecycle expansion, delegated merge, protected-main bypass, or ongoing Administration/Workflow/Secrets/Variables authority.

## Capabilities

### New Capabilities

- `github-credential-broker`: host-only GitHub App onboarding, installation verification, protected key custody, operation-scoped token issuance, credential recovery, and verified PAT fallback for approved repository operations.

### Modified Capabilities

- `delivery-visibility`: snapshot collection can use a verified broker-issued read credential without changing its read-only, side-effect-free dashboard boundary.
- `approved-publication`: approved reconciliation and mutation operations can use distinct operation-scoped broker credentials while preserving existing PAT separation and human approval.
- `launcher-automation`: expose bounded host-only App onboarding and credential-maintenance commands without granting provider, browser, or protected-main authority.

## Impact

Adds a focused host broker module, CLI dispatch, credential/installation journals, and tests. Modifies `tools/council_github.py`, `tools/council_publish.py`, `tools/council_host_jobs.py`, the launcher/updater manifests, and operator/roadmap documentation. Uses the existing Python standard library plus the operator's verified OpenSSL executable; no application package, workflow, Docker, dashboard API, provider permission, or merge-policy change is proposed. Issue #105 owns implementation acceptance; issue #102 remains the epic.
