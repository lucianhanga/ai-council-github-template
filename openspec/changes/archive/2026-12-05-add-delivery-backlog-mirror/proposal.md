# Proposal

## Why

The dashboard exposes workflow and CAO activity but cannot show the product owner the current GitHub Project v2 backlog, iteration context, delivery counts, dependencies, or data freshness. The approved companion roadmap addresses this with CR1 without creating another project-management or orchestration authority.

## What Changes

- Add a fixed-query, read-only GitHub Projects v2 collector with explicit project/repository configuration, field/option mappings, pagination, bounds, and sanitized errors.
- Use host-run synchronization by default so the read credential remains outside the agent container. Only complete collections replace the last-complete runtime snapshot.
- Add pure delivery projection for eligibility, iteration calendar, issue-count status totals, native dependencies, coverage, and freshness.
- Add a confined, side-effect-free `GET /api/delivery`; GET never triggers GitHub activity and no GitHub mutation route is added.
- Add accessible Progress and Backlog views while preserving Workflow as the default view.
- Add fixture, security, updater, browser, and human-authorized disposable smoke evidence.
- Do not add charts/history, points sums, PR/OpenSpec correlation, agent dialogue, statistics, a framework, a database service, a daemon, or automatic GitHub writes.

## Capabilities

### New Capabilities

- `delivery-visibility`: read-only GitHub project/backlog snapshots and accessible progress views with explicit scope, coverage, freshness, and errors.

### Modified Capabilities

None. M1's `workflow-observability` capability remains unmodified until its own change is archived.

## Impact

- Adds template-managed `tools/council_github.py`, `tools/council_delivery.py`, dashboard changes, tests, and fixtures.
- Adds optional project-owned `delivery` configuration in `.ai/council/project.json`; changes require human approval under policy.
- Uses ignored, repository-isolated `.ai/council/runtime/` observations with restrictive permissions and updater preservation.
- Requires M1 integration before implementation. CR1 issue #33 is blocked by #15.
- Host-run credential placement is approved. Disposable live resources and an optional read-only run against project 21 require separate human authorization.
