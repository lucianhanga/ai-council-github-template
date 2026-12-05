# Tasks

Implementation remains blocked until M1 (#15) is integrated. Follow `docs/superpowers/plans/2026-12-04-delivery-control-room-cr1.md` for exact interfaces, fixtures, commands, and commit boundaries.

## 1. Configuration and pure projection

- [x] 1.1 Write failing configuration, eligibility, status-mapping, iteration-calendar, coverage, and no-data tests with literal fixtures
- [x] 1.2 Implement `load_delivery_config`, `validate_delivery_config`, `normalize_project`, and `derive_delivery` in `tools/council_delivery.py`; verify pure tests pass
- [x] 1.3 Verify mixed repositories, missing fields, unknown options, exclusions, native dependencies, timezone boundaries, and no-iteration behavior

## 2. Read-only collector

- [x] 2.1 Write failing fake-transport tests for fixed queries, pagination, duplicate IDs/cursors, bounds, malformed/partial responses, scopes, auth/rate limits, and mutation refusal
- [x] 2.2 Implement token-file validation, bounded HTTPS transport, `discover`, `check`, and `collect` in `tools/council_github.py`; verify no credential disclosure
- [x] 2.3 Run collector and delivery tests together and verify complete-snapshot semantics

## 3. Runtime persistence and dashboard endpoint

- [x] 3.1 Write failing tests for atomic complete/attempt writes, restrictive modes, symlink refusal, stale preservation, identity invalidation, restart, and side-effect-free GET
- [x] 3.2 Implement `sync` and the confined `GET /api/delivery`; verify GET never calls the collector and no mutation/generic proxy route exists
- [x] 3.3 Run runtime, endpoint, Workflow, and CAO regression tests

## 4. Accessible Progress and Backlog views

- [x] 4.1 Add failing browser checks for valid, Unscheduled, empty, unmapped, stale/partial/rate-limited/auth/config/error, and malicious title/URL examples
- [x] 4.2 Implement `tools/dashboard/delivery.js` and exact static-route/navigation/styles changes while preserving Workflow as default
- [x] 4.3 Verify JavaScript syntax and record Chrome desktop/mobile, keyboard/focus, URL-hash filter, text-only, unsent-draft, and independent-outage evidence

## 5. Propagation, documentation, and acceptance

- [x] 5.1 Add updater tests proving shared files propagate and project configuration/runtime/workflow/dirty files survive
- [x] 5.2 Update README, bootstrap guidance, and architecture diagram; document host sync, credential boundaries, and limitations
- [x] 5.3 After separate human authorization, run the disposable public project live smoke and optional approved project-21 read-only check
- [x] 5.4 Run strict OpenSpec, complete quality gate, Compose/lockfile checks, and independent review; address findings with regressions
- [ ] 5.5 Open a PR for human integration, then archive only after acceptance and checklist reconciliation

## Follow-up dependencies

- CR2 (#34) requires TD-1–TD-3 (#27–#29) and defines the run record consumed by M5.
- CR3 (#35) requires CR1 and should begin soon enough to collect real history.
- CR4 (#36) requires CR2 and CR3.
- Final E2E (#37) follows M1–M5 and CR1–CR4.
