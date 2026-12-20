# delivery-visibility Specification

## Purpose

Provides a read-only, repository-scoped GitHub Projects v2 mirror with accessible progress/backlog views, explicit coverage, and trustworthy freshness without transferring authority or credentials to the browser.

## Requirements

### Requirement: Explicit read-only project configuration

The system SHALL use project-owned configuration containing repository identity, Project v2 owner type/owner/number/ID, explicit field and status-option IDs, eligibility rules, iteration calendar, and refresh bounds. Missing optional configuration SHALL produce an unconfigured state. Invalid or mismatched live field/option IDs SHALL produce config-invalid rather than an empty healthy project.

#### Scenario: Project has no iteration or estimate field

- **WHEN** a valid configured project has no Iteration or Estimate mapping
- **THEN** the system displays Unscheduled issue-count work and does not fabricate a sprint, points, or zero estimates

#### Scenario: Mixed-repository project

- **WHEN** a project contains an issue outside the explicitly approved repository scope
- **THEN** the item is excluded and reported in coverage, or the configuration is rejected if the scope is invalid

### Requirement: Bounded read-only collection

The collector SHALL use fixed GraphQL query documents over HTTPS to `api.github.com/graphql`, explicit variables, cursor pagination, stable item-ID deduplication, and configured item/page/time/byte bounds. It SHALL reject mutation documents, cursor cycles, duplicate IDs, malformed responses, oversized payloads, and unverified credentials without exposing authorization material.

#### Scenario: Pagination failure

- **WHEN** a cursor repeats, a page limit is exceeded, or any response contains GraphQL errors
- **THEN** the collection is not complete and cannot replace the last-complete snapshot

#### Scenario: Credential scope validation

- **WHEN** a PAT file has insecure ownership/permissions, lacks required read access, or contains project-write scope without explicit reviewed permission
- **THEN** collection fails closed without printing the token or authorization headers

#### Scenario: Broker-issued read credential

- **WHEN** an App-enabled repository performs an explicit host snapshot collection
- **THEN** the collector uses a current broker-verified credential narrowed to the configured repository and read-only operation, without PAT scope-header assumptions or credential persistence

#### Scenario: Classic user Project read credential

- **WHEN** a configured user-owned Project requires a classic PAT because installation and App user tokens lack the required grant
- **THEN** the collector uses a current host-held credential with exactly `read:project` scope for the bounded collection and never uses it for repository operations

#### Scenario: Broker credential is invalid

- **WHEN** the broker cannot verify current repository, installation, owner, Project, permission, or expiry evidence
- **THEN** collection preserves the last-complete snapshot and reports sanitized stale/auth-error state without invoking a provider or browser credential channel

### Requirement: Complete atomic runtime snapshots

Only a fully paginated, schema-valid, error-free collection with the configured project/repository identity SHALL replace the last-complete snapshot. Runtime writes SHALL be atomic, confined, symlink-free, and restricted to directory mode 0700 and file mode 0600. Partial/failed attempts SHALL update only bounded attempt metadata.

#### Scenario: Failed refresh after success

- **WHEN** a complete snapshot exists and a later collection is partial, unauthorized, rate-limited, or unavailable
- **THEN** the last-complete snapshot remains available with its original observation time and a current stale/error reason

#### Scenario: Dashboard restart

- **WHEN** the dashboard restarts after a complete host-run sync
- **THEN** it can read the persisted snapshot without contacting GitHub

### Requirement: Side-effect-free dashboard read

`GET /api/delivery` SHALL read only confined configuration/runtime data and return a bounded derived model. It SHALL NOT invoke GitHub, execute shell commands, mutate runtime state, or provide a generic upstream proxy. No GitHub mutation route SHALL be added.

#### Scenario: Cross-site GET

- **WHEN** any local or cross-site caller requests `/api/delivery`
- **THEN** no GitHub request or runtime write occurs, and existing Host controls still apply

### Requirement: Current progress and iteration context

The system SHALL derive issue-count totals from mapped Status option IDs, not CAO state or issue closure alone. It SHALL display selected/current iteration title, start, exclusive end, and remaining days when available, with project link, observation time, coverage, and freshness. An explicit selected iteration SHALL take precedence; otherwise only an unambiguous current-by-date iteration SHALL be selected.

#### Scenario: Closed but not Done

- **WHEN** an issue is closed but lacks the mapped Done status
- **THEN** it is reported as a mismatch and is not silently counted Done

#### Scenario: Missing baseline or data

- **WHEN** no complete snapshot or iteration baseline exists
- **THEN** affected counts/chart guidance are omitted and the UI shows No data or Unscheduled rather than zero or a forecast

### Requirement: Compact eligible backlog and links

The backlog SHALL group eligible issues by selected/future/unscheduled/carry-over iteration and mapped status, with iteration/status/priority filters preserved in the URL hash. PRs, drafts, archived/redacted items, and configured parents/epics SHALL be excluded from delivery sums and reported in coverage. Native blocked-by dependencies SHALL remain distinct from mapped Blocked status.

#### Scenario: Ineligible and unmapped items

- **WHEN** the project contains PRs, drafts, parents, archived items, or an unmapped status
- **THEN** counts include only eligible items and coverage/attention identifies exclusions and unmapped work

#### Scenario: Canonical links

- **WHEN** an issue, parent, dependency, or project link is displayed
- **THEN** only a validated `https://github.com/` URL is used; missing or invalid links are omitted rather than constructed

### Requirement: Accessible and independent presentation

The dashboard SHALL preserve Workflow as default and add accessible Progress and Backlog views using native controls, responsive layouts, text-only untrusted content, visible focus, and independent polling/error state. Workflow, CAO, and delivery failures SHALL NOT suppress one another. Polling SHALL leave polite Progress/Backlog live-region DOM text unchanged when the displayed text is unchanged, and SHALL update it for fresh errors, recovery, and other meaningful text transitions.

#### Scenario: Malicious issue title

- **WHEN** an issue title contains HTML or script markup
- **THEN** it is rendered as text and no executable element is created

#### Scenario: GitHub outage while CAO is healthy

- **WHEN** delivery data is stale or unavailable
- **THEN** Workflow and CAO terminals continue to render, while delivery shows its actual freshness/error

#### Scenario: Unchanged polling result

- **WHEN** repeated polling produces the same Progress/Backlog status text
- **THEN** the live-region nodes are not rewritten or re-announced, but a fresh error or recovery text still produces an update

### Requirement: Ownership and update preservation

Template-managed collector, projection, dashboard, and test files SHALL propagate through the updater. Project configuration, workflow state, runtime snapshots/history, and run records SHALL remain project-owned and survive updates. Credentials SHALL NOT be stored in tracked configuration or runtime snapshots.

#### Scenario: Apply template update

- **WHEN** an existing project applies a newer template
- **THEN** shared CR1 files update without overwriting its delivery configuration, runtime observations, or dirty worktrees

### Requirement: Verified CR1 acceptance

CR1 SHALL include deterministic fixture tests, route/security tests, manual browser evidence, strict OpenSpec validation, the complete quality gate, independent review, and a human-authorized disposable live smoke before integration.

#### Scenario: Live read-only smoke

- **WHEN** the human provides approved disposable GitHub resources and a read-only credential
- **THEN** counts and exclusions match a manual tally, only read queries are sent, restart/update preserves data, and revocation produces stale/auth-error state without deleting the last snapshot

### Requirement: Secondary rate-limit classification

A GitHub 403 response carrying a nonempty `Retry-After` header SHALL be classified as rate-limited and retain the bounded retry hint for later explicit synchronization. Existing primary-quota 403 and HTTP 429 behavior SHALL remain unchanged.

#### Scenario: Secondary rate limit

- **WHEN** GitHub returns 403 with a `Retry-After` hint
- **THEN** the read model is classified as rate-limited and the hint is retained for a later explicit sync

### Requirement: Malformed delivery configuration presentation

Malformed project JSON or a non-object delivery configuration SHALL produce sanitized `config-invalid` state without network or runtime mutation. Malformed runtime snapshots/attempts SHALL retain generic error state.

#### Scenario: Malformed project configuration

- **WHEN** the project file is malformed JSON or its delivery value is not an object
- **THEN** the dashboard returns bounded sanitized config-invalid state without contacting GitHub or changing project/runtime bytes
