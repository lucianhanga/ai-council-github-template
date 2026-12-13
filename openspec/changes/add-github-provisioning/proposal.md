# Proposal

## Why

AI Council currently requires operators to create and configure each GitHub repository, Project, branch protection, clone, and delivery mapping manually. Epic #102 requires a repeatable setup path for these resources without handing a long-lived token to the enabled repository or weakening existing human and protected-branch controls.

## What Changes

- Define the M0 security and permission contract for one-time host provisioning, ongoing GitHub App authority, host key/token custody, PAT fallback, account types, polling, and merge policy.
- Add a host-only `./ai-council provision` command with dry-run preview by default and explicit apply, status, and reconcile operations for a bounded repository/Project request. Only apply may perform remote mutations; status/reconcile use fixed reads, exact adoption/conflict classification, and sanitized journal writes.
- Preflight GitHub account type, token scopes, organization/SSO policy, plan/ruleset support, and Project permissions; deterministic request markers and repository/path-scoped locks make partial recovery and concurrent requests safe.
- Provision a template-derived repository, protected default branch with required `quality-gate`, a linked Projects v2 project with approved standard fields, and an isolated local clone.
- Reconcile exact existing resources through a bounded secret-free provisioning journal; partial or uncertain outcomes remain recoverable and never trigger automatic resource deletion.
- Generate the new repository's delivery configuration without credentials and route the initial configuration through a setup branch and human-reviewed PR.
- Add deterministic fake-transport/real-Git tests and separately authorized disposable-live acceptance for the supported user owner. Organization provisioning is designed but disabled and unverified in M1 until separately authorized acceptance exists.
- Preserve existing provider, publication, CAO, dashboard, and PR boundaries. Until M2 configures a distinct ongoing App credential, an M1 clone's ambient host publication/PR broker operations remain disabled. Ongoing App token brokerage is M2, full lifecycle automation is M3, and delegated merge policy is M4.

## Capabilities

### New Capabilities

- `github-provisioning`: explicit, recoverable creation and configuration of template-derived GitHub repositories, Projects, and isolated local council environments with separated credential authority.

### Modified Capabilities

- `launcher-automation`: add the bounded host provisioning entry point while preserving existing implementation/review command authority.

## Impact

Proposes `tools/council_provision.py`, focused `tests/test_provision.py`, a launcher dispatch, updater registration, and operator/bootstrap/roadmap documentation. Reuses GitHub CLI host authentication for one-time provisioning, fixed GitHub REST/GraphQL operations, existing delivery configuration, and current PR controls. No application dependency, browser credential channel, provider-mounted GitHub credential, automatic protected-main merge, or M2/M4 authority is introduced.
