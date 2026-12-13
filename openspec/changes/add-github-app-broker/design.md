# Design

## Context

See proposal.md and the four capability deltas. M1 leaves generated repositories at `pending-app`; the setup PR has been merged for the authorized disposable repository. Existing snapshot and publication code accepts host PAT files, while host PR jobs use ambient `gh` authentication. The approved epic design permits a verified external signing adapter and requires host-only custody, repository-selective installation, short-lived tokens, supervised merges, and no provider/browser credential channel.

## Goals / Non-Goals

**Goals:**

- One bounded host controller for App registration/adoption, installation verification, token issuance, activation, doctor, rotation/revocation/reinstall, and PAT fallback.
- Exact App/installation/repository identity and operation-specific permission maps.
- No new package dependency, CI workflow change, public callback, persistent installation token, or direct protected-main activation.
- Small adapters into existing collection, publication, and host-job flows rather than a second orchestrator.

**Non-Goals:**

- No M3 issue/branch lifecycle expansion, M4 merge delegation, organization enablement, hosted service, automatic background refresh, unattended credential rotation, or automatic remote resource deletion.
- No change to provider containers, dashboard actions, Docker permissions, security policy, or workflow files.

## Decisions

### Use a focused host controller and fixed CLI family

Create `tools/council_github_app.py` with a fixed `./ai-council github-app` dispatch. Supported commands are `preview`, `register`, `adopt`, `install`, `doctor`, `activate`, `rotate`, `revoke`, `reinstall`, and PAT-specific preview/accept/revoke operations. Every command validates its complete argument set before reading keys or contacting GitHub. Preview is local-only; every registration, adoption, installation, activation, or credential-maintenance mutation requires its explicit apply/confirm flag.

The launcher remains a thin host dispatcher. The dashboard and provider harnesses receive no new route or command. Invalid or ambiguous App, owner, repository, installation, and credential identities fail before mutation.

Alternative: extend provisioning with all credential operations. Rejected because M1's one-time bootstrap authority and M2's ongoing credential custody have different lifecycles and review boundaries.

### Use the manifest flow without taking over the operator's browser

Registration preview emits a bounded manifest with a random state, `public: false`, inactive webhook configuration, and the minimum default permissions. The repository, intended App name, state, and creation time are persisted in a protected 0600 host-only preview record; registration requires an exact unexpired match before conversion. The operator explicitly submits GitHub's manifest form and supplies the resulting transient conversion code through a hidden host prompt, never a logged argument or artifact. The controller exchanges it through the fixed GitHub endpoint, verifies App ID/slug/owner/name/permissions, authenticates the proposed key through `/app`, and only then replaces the protected host key.

Existing-App adoption requires exact App ID/slug/owner and an operator-selected private-key input file. The controller verifies the remote App before accepting the key. Installation preview supplies the exact App installation URL; after the operator selects only the intended repository, the controller verifies the installation ID, App identity, selected repository node ID, account owner, and permissions.

Alternative: public callback/listener or browser automation. Rejected because it introduces unnecessary ingress, credential handling, and authority.

### Keep keys host-only and use bounded OpenSSL RS256 signing

Store keys at `$HOME/.config/ai-council/github-apps/<app-id>/private-key.pem` with 0700 parents and a current-user-owned non-symlink 0600 regular file. Use component-wise no-follow checks, locked atomic writes, and a separate protected replacement path during rotation. Reuse the M1 journal's size, permission, atomicity, and secret-field principles without duplicating credential content.

JWT generation uses canonical JSON, base64url encoding, and bounded `openssl dgst -sha256 -sign /dev/fd/<verified-descriptor>` execution with a fixed timeout and version check. JWT `iat` is backdated by 60 seconds and `exp` is no more than 10 minutes from issuance. Directory/key descriptors use no-follow ownership, type, and permission checks; the open descriptor prevents path replacement between validation and signing. Adapter output is read through bounded pipes with sanitized errors, and key bytes, authorization values, and tracing never enter arguments, logs, environment diagnostics, or journals.

Alternative: add a pinned Python cryptography dependency. Not selected because the approved external adapter satisfies the cryptographic boundary without introducing host packaging or CI workflow changes. Handwritten signing is prohibited.

### Maintain explicit non-secret installation records

Use a locked, bounded, atomic host journal keyed by canonical App ID and repository identity. Records contain App ID/slug/owner, installation ID, repository full name, GitHub node ID, and the distinct numeric repository ID required by installation-token creation, plus approved permissions, current lifecycle phase, timestamps, and sanitized errors. They exclude private keys, manifest codes, tokens, authorization headers, raw response bodies, and arbitrary diagnostics.

Reentrant App/repository locks wrap every onboarding, installation, issuance, activation, rotation, revocation, reinstall, doctor, and PAT transaction, including nested verification. Accepted remote identities are persisted before advancing phases. Lost responses become uncertain and are reread before retry; verified installation absence supports explicit revocation/reinstall recovery, while recreated or conflicting identities are never implicitly adopted.

### Use a closed operation-permission map

Every token request names one fixed operation family. Metadata read is explicit in every map so response permissions can be compared exactly.

| Operation | Repository permissions |
|---|---|
| `delivery-read` | Metadata read, Contents read, Projects read |
| `publication-read` | Metadata read, Contents read, Issues read, Projects read |
| `publication-write` | Metadata read, Contents read, Issues read/write, Projects read/write where configured |
| `pr-read` | Metadata read, Contents read, Pull requests read, Checks read, Actions read |
| `pr-write` | Metadata read, Contents read/write, Pull requests read/write, Checks read, Actions read |
| `activation-write` | Metadata read, Contents read/write, Pull requests read/write |

The App's approved ceiling also includes the issue permissions needed by the existing approved publisher. No operation receives Administration, workflow-file, Secrets, Variables, deletion, transfer, or bypass authority. If GitHub cannot support a required user/Project combination, that operation fails honestly and the PAT fallback is evaluated only through its verified flow.

Each operation mints its own token through `POST /app/installations/{installation_id}/access_tokens` with exact numeric `repository_ids` and `permissions`; GitHub wire values are only `read` or `write`. Require a parseable token, an expiry at least five minutes away when accepted, exact requested permissions, and exact numeric/node repository identity. Installation verification itself uses a metadata/content-read installation token for `/installation/repositories`, binding the selected repository set to the expected installation. Retain token values in memory only, with no background refresh or automatic fresh-token retry after an uncertain operation.

### Use fixed host transports without ambient credential leakage

Broker REST calls use bounded standard-library HTTPS to `api.github.com`, fixed routes, no redirects, bounded bodies/responses/timeouts, and sanitized error classification. GitHub App JWTs and installation tokens are passed only to the current host process request.

Existing host PR jobs may invoke `gh` with a per-process `GH_TOKEN` issued for the exact operation, `GH_HOST=github.com`, prompting and tracing disabled, and no token-bearing arguments or persistent config. App-ready repositories never use ambient `gh` login. Legacy repositories with no App status retain their existing behavior until explicit migration; M1 `pending-app` remains refused.

Required-check discovery for App-enabled repositories uses bounded ruleset pagination and exact include/exclude/default-branch applicability, with optional integration identity matching. Unknown, malformed, excessive, or unreadable evidence fails closed. Existing PR head/base/run/approval checks remain mandatory.

Alternative: put a general credential proxy on the dashboard or CAO. Rejected because fixed in-process host adapters expose less authority and fewer credential surfaces.

### Adapt existing collectors and publishers at credential acquisition only

`tools/council_github.py` receives a typed current credential from either the existing PAT file adapter or the broker. PAT scope-header checks remain unchanged; App credentials instead rely on the broker's exact repository/permission/expiry verification and do not require OAuth scope headers. Collection queries, pagination, runtime preservation, and dashboard behavior remain unchanged.

`tools/council_publish.py` keeps explicit injected credentials for deterministic tests. In App mode it independently obtains publication-read and publication-write credentials; existing PAT path separation and distinct-value checks remain for PAT mode. Human approval, stable-key reconciliation, idempotent journals, and remote-edit conflicts remain unchanged.

`tools/council_host_jobs.py` selects the fixed broker operation from each existing route and preserves exact run/head/base evidence. No new merge route is introduced.

### Activate through an exact migration PR, never direct main

Activation first verifies the M1 repository, complete pending-app Project configuration, App installation, delivery-read, publication-read/write, and PR read/write checks. It generates the expected non-secret `app-ready` configuration from the exact base commit, then requires one migration commit touching only `.ai/council/project.json` with exactly that content. Existing or human-edited branches conflict rather than being overwritten. The deterministic migration branch is installation-scoped, so reinstall recovery updates tracked identity through another protected PR.

Push uses the fixed canonical GitHub HTTPS URL directly, disables hooks, rejects local URL/HTTP/credential overrides, and uses a minimal environment with only the command-scoped `gh` helper and current activation credential. All failed/exceptional push outcomes reconcile the exact remote head without an automatic second push. REST PR states are normalized explicitly; closed-without-merge conflicts and merged status requires an exact merge commit.

The remote main configuration remains `pending-app` until that PR merges. Activation reports `awaiting-human-merge` and records exact base/head/PR identities. A later status/doctor operation verifies the merged PR and merge commit before treating activation as complete. Changed, dirty, ambiguous, or human-edited setup state conflicts rather than being overwritten.

Alternative: write `app-ready` directly to local or remote main. Rejected because local edits could be lost or bypass the protected source-of-truth PR.

### Keep PAT fallback explicit and verifiably narrow

The fallback uses GitHub's fine-grained-token creation flow with a default 30-day and maximum 90-day expiration. The operator manually selects only the intended repository. The host accepts the token through a hidden prompt or approved separate 0600 file and requires positive expiry, fine-grained type, repository-ID, and permission evidence before activation. The read role covers both delivery and publication reads. Non-expiring, classic, excessive, cross-repository, or incompletely observable tokens are rejected; a successful API call alone is not scope evidence, and the public CLI reports fallback acceptance as unsupported when no such verifier exists.

PAT read/write files remain separate. Rotation/revocation is an explicit host operation. If GitHub's available interfaces cannot prove complete scope, M2 reports PAT fallback as unavailable for that account/repository rather than claiming acceptance.

## Risks / Trade-offs

- **GitHub manifest/rotation capabilities can vary** → verify actual endpoints and account behavior during implementation; use explicit operator-guided revocation where no supported API exists and never claim unattended rotation.
- **OpenSSL differs across hosts** → doctor checks a fixed executable and bounded signing behavior; unsupported hosts fail before App activation.
- **App token responses may include default permissions** → include Metadata explicitly and compare the complete normalized permission map; excess or omitted permissions fail closed.
- **Projects support differs by owner/credential type** → test the authorized user-owned disposable Project and record unsupported combinations without substituting broader PAT authority.
- **Per-operation minting adds latency** → preserve explicit operations and do not introduce a shared background token cache.
- **Legacy ambient `gh` behavior remains for unmigrated repositories** → it is isolated to existing configurations, documented, and never selected for M1 pending-app or App-ready repositories.
- **Activation adds another human PR** → intentional protected-branch control; repeat/reconcile cannot duplicate the migration branch or PR.

## Migration Plan

1. Land the host controller, strict key/token validation, deterministic fake-transport/real-Git tests, and launcher/updater registration without changing existing repository configuration.
2. Independently review the App permission map, manifest/code handling, key custody, signing command, token transport, activation PR, rotation/revocation, and PAT verification.
3. Run strict OpenSpec validation and the complete quality gate before external acceptance.
4. With separate operator confirmation, register/adopt a private App and install it only on the existing disposable `lucianhanga` repository. No App or installation is created by this planning change.
5. Exercise delivery reads, approved publication, host PR reads/writes, cross-repository denial, expiry/revocation, rotation/reinstall, and secret inspection. Open the activation migration PR and preserve its human merge gate.
6. After the exact migration PR merges, verify activation status and leave the repository App-enabled with no persistent token. Preserve legacy repositories and all remote resources during rollback; rollback code/configuration only through the normal protected PR path.
