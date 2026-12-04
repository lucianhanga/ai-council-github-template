# Next steps

Last updated: 2026-12-04.

## Current position

- M1 manual inception and workflow visualization merged in [PR #26](https://github.com/lucianhanga/ai-council-github-template/pull/26).
- Issue [#15](https://github.com/lucianhanga/ai-council-github-template/issues/15) is complete; merged `main` passes 62 tests and GitHub Actions.
- CR1 with host-run synchronization is approved. Its focused OpenSpec change `add-delivery-backlog-mirror` passes strict validation.
- The dashboard's approved visual language is registered in `AGENTS.md`, the control-room design, and `docs/images/ai-council-ui-theme.svg`.
- TD-1 [#27](https://github.com/lucianhanga/ai-council-github-template/issues/27) implements guarded follow-up delivery with exact run/state checks, provider-aware answers, and draft preservation.
- TD-2 [#28](https://github.com/lucianhanga/ai-council-github-template/issues/28) separates dashboard action and CAO admin credentials; TD-3 [#29](https://github.com/lucianhanga/ai-council-github-template/issues/29) redacts follow-up text/credentials and restricts controlled logs to 0600.

## Recommended order

### 1. Finish M1 record keeping

Reconcile the M1 task checklist and archive `add-manual-inception-workflow` through a separate reviewed change. Archiving is not a direct-to-`main` cleanup and is not a prerequisite for reading the merged code.

### 2. Address verified CAO technical debt

With TD-1–TD-3 #27–#29 implemented, continue with:

- [#30](https://github.com/lucianhanga/ai-council-github-template/issues/30): align output labels with actual CAO 2.5.5 responses; this is the next recommended correctness fix.
- [#31](https://github.com/lucianhanga/ai-council-github-template/issues/31): allowlist output query parameters.

#27–#29 must be complete before CR2. They are not hidden inside CR1 feature scope.

### 3. Implement CR1: read-only delivery mirror

Issue [#33](https://github.com/lucianhanga/ai-council-github-template/issues/33) is the next new product capability. Execute the [CR1 plan](superpowers/plans/2026-12-04-delivery-control-room-cr1.md) in a fresh feature worktree after the documentation update is integrated.

The approved implementation boundary is:

- Host-run `council_github.py sync`; no implicit `gh` credential reuse.
- Complete, atomic local snapshots with restrictive permissions.
- Side-effect-free `GET /api/delivery`; no GitHub mutation route.
- Workflow remains default; add Progress and Backlog only.
- Issue-count and Unscheduled behavior without requiring Iteration/Priority/Estimate fields.
- Fixture, security, updater, and real-browser evidence.

Before the live smoke, the human still chooses the authorized disposable GitHub repository/project, approves exact `project.json` mappings, and decides whether an optional read-only run against private project 21 is allowed.

### 4. Sequence M2 and CR1 review carefully

M2 independent architecture review and CR1 both touch dashboard files. They may be planned together, but sequence their implementation PRs to avoid unreviewed conflicts. Choose M2 first if architecture-review findings are the bottleneck; choose CR1 first if project visibility is more valuable.

## Later increments

- CR3 starts after CR1 so real observations can begin accumulating.
- CR2 follows the CAO safety prerequisites and defines the run record used by M5.
- CR4 follows CR2 and CR3.
- Final E2E follows M1–M5 and CR1–CR4.

For current implemented behavior rather than planned work, read [Current implementation](CURRENT_IMPLEMENTATION.md). For operator actions, see [Usage](USAGE.md).
