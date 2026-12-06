# Design

## Context

See proposal.md. The existing Python suites provide real Git/workflow/review/planning/publication/history/statistics helpers, and `test_browser_regressions.py` provides a loopback CAO fake, real `DashboardServer`, and headless-Chrome runner. `spawn.sh` creates a clean repository without remotes, credentials, runtime state, or source dirty files. These building blocks already enforce the project's no-new-dependency and credential-isolation constraints.

## Goals / Non-Goals

**Goals:** one repeatable disposable-repository scenario covering all dashboard views; updater and server-restart preservation; explicit retention; native publication preview; human-gate integrity; browser accessibility/security; and honest external limitations.

**Non-Goals:** no production runtime changes, replacement test framework, live provider calls, GitHub mutations, persistent acceptance report, new secrets, or relaxation of optional Docker/live-write authorization. Existing focused subsystem suites remain authoritative for detailed edge cases.

## Decisions

### Integrated test instead of a new runtime command

Add `tests/test_e2e_acceptance.py` and `tests/control_room_acceptance.mjs` to the existing unittest/Chrome toolchain. A new `ai-council` command or standalone framework would add production surface and duplicate lifecycle/proxy code without improving acceptance. The focused module can be run directly and also participates in the normal quality gate when host prerequisites exist.

### Real repository and server, fake external boundaries

Use `spawn.sh new` to create the repository and actual managed code. Seed fixtures through existing models, then run the real updater and dashboard server. Only CAO transport and GitHub delivery snapshots are fixtures; no provider or GitHub write occurs. Start and stop dashboard instances to prove restart reads, and preserve a dirty project marker plus exact project-owned/runtime hashes through update.

### Cross-view acceptance sequence

Before browser launch, seed valid workflow/review/plan/delivery/history/statistics/bootstrap states and exact run records. The browser visits Workflow, Review, Plan, Progress, Backlog, Agents, History, and Statistics. It checks textual status, malicious text as inert content, visible keyboard focus, native disclosure, responsive overflow, external-link isolation, and independent CAO failure/last-valid behavior. The Python side verifies unauthorized/Origin-invalid actions, bounded APIs, no credential exposure, and no mutation on GET.

After the first browser pass, apply the updater and restart the dashboard. Verify project-owned artifacts, runtime evidence, dirty files, approvals, and plan revisions remain exact. A second browser pass checks the same essential views against restarted state. Exercise explicit history purge with regular expired records and symlink preservation, and verify run observations retain only bounded exact-run metadata; dashboard reads must never purge automatically.

### Native relationships and human gates

Build a small epic/feature/task plan with dependencies and a milestone. Publication preview must order native sub-issue and blocked-by operations while reporting `Publication: not-attempted` and using no credential transport. Architecture remains unresolved, bootstrap remains awaiting/uncertain as seeded, plan approval is absent or stale after edit, and no command in the scenario resolves approvals, publishes, commits, or merges.

### Docker and external acceptance

Reuse the existing explicit non-root document-manager Docker test rather than duplicating containers. Run it once with its opt-in environment flag during final acceptance. Live Kimi synthesis remains issue #70; live GitHub publication remains separately authorized and is reported as not exercised here.

## Risks / Trade-offs

- **Additional browser runtime slows the gate** → keep the script focused and reuse one browser/dashboard lifecycle; avoid repeating the full regression script.
- **Fixture setup can become brittle duplication** → import existing fixture/model helpers and assert behavior at public API/browser boundaries.
- **Prerequisites vary by host** → use the existing explicit skip conventions for rsync, Node, and Chrome; final local acceptance must record that the scenario actually ran rather than skipped.
- **A passing fake-external scenario could be misread as live success** → documentation and output must distinguish local E2E from provider, Docker opt-in, and GitHub-write acceptance.

## Migration Plan

1. Add failing Python acceptance lifecycle and browser assertions.
2. Implement the minimal fixture orchestration and cross-view script.
3. Run the focused scenario without skips, explicit Docker acceptance, full gate, and strict OpenSpec.
4. Obtain independent review, merge through PR, and close #37 only when evidence and limitations are recorded.
5. Roll back additively by removing the acceptance tests; no runtime migration or generated user state exists.

## Open Questions

None.
