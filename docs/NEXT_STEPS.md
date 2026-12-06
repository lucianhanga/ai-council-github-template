# Next steps

Last updated: 2026-12-06.

## Current position

- M1 manual inception and workflow visualization merged in [PR #26](https://github.com/lucianhanga/ai-council-github-template/pull/26); issue [#15](https://github.com/lucianhanga/ai-council-github-template/issues/15) is complete.
- CR1 read-only delivery visibility merged in [PR #45](https://github.com/lucianhanga/ai-council-github-template/pull/45), including the authorized disposable GitHub smoke and revoked-token preservation.
- The CR1 OpenSpec change is archived in [PR #46](https://github.com/lucianhanga/ai-council-github-template/pull/46); `delivery-visibility` is now a main capability spec.
- CR2 safe exact-run workspaces merged in [PR #50](https://github.com/lucianhanga/ai-council-github-template/pull/50), adding the Agents view, manual run linking, provider-correct dialogue outcomes, and explicit uncertain-delivery reconciliation.
- M2 independent architecture review merged in [PR #55](https://github.com/lucianhanga/ai-council-github-template/pull/55); its accepted capability spec is archived.
- The M3 local dependency-planning preview merged in [PR #56](https://github.com/lucianhanga/ai-council-github-template/pull/56); its accepted capability spec is archived. Approved host publication is integrated in PR #58 and archived separately.
- The dashboard's approved visual language is registered in `AGENTS.md`, the control-room design, and `docs/images/ai-council-ui-theme.svg`.
- TD-1 [#27](https://github.com/lucianhanga/ai-council-github-template/issues/27) implements guarded follow-up delivery with exact run/state checks, provider-aware answers, and draft preservation.
- TD-2 [#28](https://github.com/lucianhanga/ai-council-github-template/issues/28) separates dashboard action and CAO admin credentials; TD-3 [#29](https://github.com/lucianhanga/ai-council-github-template/issues/29) redacts follow-up text/credentials and restricts controlled logs to 0600.
- CR1 review minors are tracked in #41–#44 under the technical-debt epic and development project.

## Recommended order

### 1. M2 is integrated and archived

PR #55 and the archive are complete. The provider-unavailable smoke is honest failure evidence, not a successful real review; rerun with authenticated providers when available.

### 2. M3 host publication is integrated

PR #58 adds approved host-run publication with separate write credentials, stable-key reconciliation, native relationships, optional project insertion, and recoverable journals. A separately provisioned token is still required for a real write smoke; no live-write success is claimed. Milestone modeling/publication remains separate and issue #17 stays open for that scope.

CR1 deferred minors #41–#44 remain separate, lower-priority improvements.

## Later increments

- CR3 delivery history merged in PR #60 with private observations, charts/tables, retention, and explicit purge; its accepted capability spec is archived. CR4 statistics follows its CR2/CR3 dependencies.
- CR2 defines the run record used by M5 and is integrated.
- CR4 exact-run statistics is implemented on `feat/agent-statistics` with health, censoring, observed parallelism, and accessible presentation; integration follows final review.
- Final E2E follows M1–M5 and CR1–CR4.

For current implemented behavior rather than planned work, read [Current implementation](CURRENT_IMPLEMENTATION.md). For operator actions, see [Usage](USAGE.md).
