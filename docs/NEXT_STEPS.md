# Next steps

Last updated: 2026-12-05.

## Current position

- M1 manual inception and workflow visualization merged in [PR #26](https://github.com/lucianhanga/ai-council-github-template/pull/26); issue [#15](https://github.com/lucianhanga/ai-council-github-template/issues/15) is complete.
- CR1 read-only delivery visibility merged in [PR #45](https://github.com/lucianhanga/ai-council-github-template/pull/45), including the authorized disposable GitHub smoke and revoked-token preservation.
- The CR1 OpenSpec change is archived in [PR #46](https://github.com/lucianhanga/ai-council-github-template/pull/46); `delivery-visibility` is now a main capability spec.
- CR2 safe exact-run workspaces merged in [PR #50](https://github.com/lucianhanga/ai-council-github-template/pull/50), adding the Agents view, manual run linking, provider-correct dialogue outcomes, and explicit uncertain-delivery reconciliation.
- The dashboard's approved visual language is registered in `AGENTS.md`, the control-room design, and `docs/images/ai-council-ui-theme.svg`.
- TD-1 [#27](https://github.com/lucianhanga/ai-council-github-template/issues/27) implements guarded follow-up delivery with exact run/state checks, provider-aware answers, and draft preservation.
- TD-2 [#28](https://github.com/lucianhanga/ai-council-github-template/issues/28) separates dashboard action and CAO admin credentials; TD-3 [#29](https://github.com/lucianhanga/ai-council-github-template/issues/29) redacts follow-up text/credentials and restricts controlled logs to 0600.
- CR1 review minors are tracked in #41–#44 under the technical-debt epic and development project.

## Recommended order

### 1. Address verified CAO technical debt

Continue with:

- [#30](https://github.com/lucianhanga/ai-council-github-template/issues/30): align output labels with actual CAO 2.5.5 responses; this is the next recommended correctness fix.
- [#31](https://github.com/lucianhanga/ai-council-github-template/issues/31): allowlist output query parameters.

#27–#29 are complete before CR2. CR1 deferred minors #41–#44 remain separate, lower-priority improvements.

### 2. Plan M2 against the integrated dashboard

M2 independent architecture review and future dashboard work should preserve the integrated Workflow, Progress, Backlog, and Agents views and their independent polling/error boundaries. Sequence dashboard implementation PRs rather than introducing unreviewed conflicts.

## Later increments

- CR3 starts after CR1 so real observations can begin accumulating.
- CR2 defines the run record used by M5 and is integrated.
- CR4 follows CR2 and CR3.
- Final E2E follows M1–M5 and CR1–CR4.

For current implemented behavior rather than planned work, read [Current implementation](CURRENT_IMPLEMENTATION.md). For operator actions, see [Usage](USAGE.md).
