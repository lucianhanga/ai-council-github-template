# Next steps

Last updated: 2026-12-14.

## Current position

- M1 manual inception and workflow visualization merged in [PR #26](https://github.com/lucianhanga/ai-council-github-template/pull/26); issue [#15](https://github.com/lucianhanga/ai-council-github-template/issues/15) is complete.
- CR1 read-only delivery visibility merged in [PR #45](https://github.com/lucianhanga/ai-council-github-template/pull/45), including the authorized disposable GitHub smoke and revoked-token preservation.
- The CR1 OpenSpec change is archived in [PR #46](https://github.com/lucianhanga/ai-council-github-template/pull/46); `delivery-visibility` is now a main capability spec.
- CR2 safe exact-run workspaces merged in [PR #50](https://github.com/lucianhanga/ai-council-github-template/pull/50), adding the Agents view, manual run linking, provider-correct dialogue outcomes, and explicit uncertain-delivery reconciliation.
- M2 independent architecture review merged in [PR #55](https://github.com/lucianhanga/ai-council-github-template/pull/55); its accepted capability spec is archived.
- The M3 local dependency-planning preview merged in [PR #56](https://github.com/lucianhanga/ai-council-github-template/pull/56); approved host publication merged in PR #58. Milestone planning, assignment, and recoverable publication merged in PR #64, completing issue #17; all M3 capability changes are archived.
- The dashboard's approved visual language is registered in `AGENTS.md`, the control-room design, and `docs/images/ai-council-ui-theme.svg`.
- TD-1 [#27](https://github.com/lucianhanga/ai-council-github-template/issues/27) implements guarded follow-up delivery with exact run/state checks, provider-aware answers, and draft preservation.
- TD-2 [#28](https://github.com/lucianhanga/ai-council-github-template/issues/28) separates dashboard action and CAO admin credentials; TD-3 [#29](https://github.com/lucianhanga/ai-council-github-template/issues/29) redacts follow-up text/credentials and restricts controlled logs to 0600.
- CR1 review minors are tracked in #41–#44 under the technical-debt epic and development project.

## Next iteration: GitHub provisioning and delegated operations

Epic [#102](https://github.com/lucianhanga/ai-council-github-template/issues/102) tracks the next major iteration: provision repositories and GitHub Projects, onboard a host-only GitHub App, manage approved issues/Projects/branches/commits/PRs, and add separately approved delegated merge controls.

- Full proposed design: [GitHub provisioning design](superpowers/specs/2026-12-12-github-provisioning-design.md).
- Execution roadmap and reboot handoff: [GitHub provisioning roadmap](superpowers/plans/2026-12-12-github-provisioning-roadmap.md).
- [#103](https://github.com/lucianhanga/ai-council-github-template/issues/103) M0 security/permission design and independent planning review are complete in `add-github-provisioning`.
- [#104](https://github.com/lucianhanga/ai-council-github-template/issues/104) M1 implements the host `provision` workflow, protected repository/Project setup, recoverable journals, confined Git transport, and setup PR. Independent review, the 468-test full gate, and authorized public disposable-live acceptance are complete. The disposable setup PR merged and provisioning status is `complete`.
- [#105](https://github.com/lucianhanga/ai-council-github-template/issues/105) M2 implements host-only App onboarding, protected keys, per-operation tokens, existing host-operation adapters, and activation through a human-reviewed migration PR. Authorized live adoption, selected-installation verification, repository-only PR operations, cross-repository denial, confinement, revocation, reinstall, and replacement-key rotation are complete. GitHub's user installation omitted the Projects grant, so user-owned Project delivery/publication and activation failed closed and remain unsupported for that credential combination. The change is in final review and archive integration; #106 follows separately without delegated-merge authority.
- [#106](https://github.com/lucianhanga/ai-council-github-template/issues/106) M3 planning merged in PR #119. The authorized interactive App user-token spike was unsupported; task 1.1 records that evidence, task 1.2 implements the lifecycle foundation, and task 2.1 implements subsequent issue operations. Task 2.2 implements the explicitly approved option-2 model: separate classic PATs with exact `read:project`/`project` scope for delivery, publisher insertion, lifecycle Project operations, and activation prechecks. Tasks 3.1 and 3.2 add exact implementer baselines, commit/tree evidence, review-gated task-branch pushes, deterministic PR reconciliation, and human-only merge. Repository operations retain App credentials and Project-only reads do not broaden to private-repository content.
- Continue through #104 → #105 → #106 → #107. M1–M3 keep supervised human merges; M4 requires an explicit policy change. M1-generated `pending-app` clones do not gain ongoing publication/PR authority, and ruleset-aware host-job check discovery belongs to M2/M3.

## Recommended order

### Roadmap and deferred implementation topics are complete

M1–M5 and CR1–CR4 are integrated and archived, epics #14/#32 are closed, and all previously deferred implementation topics through PR #98 are complete. Current active work is the GitHub provisioning epic above; the completed M1 and dashboard polling changes are included in the current archive integration.

- Live agent observability merged in PR #89 and archived in PR #90.
- Native structured reviewer JSON recovery for #85 merged in PR #92 and archived in PR #93.
- The completed bootstrap, review-inspection, and UI-lifecycle changes archived in PR #94; #70 is closed.
- Updater coverage #2/#3 merged in PR #95; architecture ownership #23/#44 merged in PR #96.
- Lifecycle aggregate bounds #87 merged in PR #97; Activity presentation #88 merged in PR #98.

New work should start with a focused linked issue under technical-debt epic #5 or a new approved capability proposal. External authenticated-provider availability, human architecture/plan approval, and live GitHub publication remain separate gates; no unavailable external success is implied.

## Later increments

- CR3 delivery history merged in PR #60 with private observations, charts/tables, retention, and explicit purge; its accepted capability spec is archived in PR #61.
- CR2 defines the run record used by M5 and is integrated.
- CR4 exact-run statistics merged in PR #62 with health, censoring, observed parallelism, and accessible presentation; its accepted capability spec is archived.
- M4 document upload/list/download merged in PR #66 with host, real-Chrome, non-root Docker, restart, and newly spawned disposable-repository acceptance. Its document-library capability is archived and #18 is complete.
- Resumable one-command product bootstrap merged in [PR #71](https://github.com/lucianhanga/ai-council-github-template/pull/71) with automated provider inception/review/synthesis, exact evidence, human approval, and local planning. The real Post-it Wall recovery added explicit stale-session reconciliation and late-output adoption after rejected stored Kimi credentials and vanished-session metadata. One authenticated replacement completed synthesis without rerunning completed reviews or sending a second prompt; all 22 findings are referenced exactly once and the run awaits human architecture approval. Its capability archive completes #70; live GitHub publication remains separately authorized.
- M1–M5 and CR1–CR4 are integrated and archived. Issue #37 merged in [PR #73](https://github.com/lucianhanga/ai-council-github-template/pull/73) with disposable cross-view E2E and explicit non-root Docker acceptance, including Chrome before/after updater/restart. Authenticated Post-it Wall synthesis and capability archive completed in #70; live GitHub publication remains separately authorized, so no unverified external success is claimed.
- Dashboard polling corrections for #25 and #43 merged in [PR #75](https://github.com/lucianhanga/ai-council-github-template/pull/75) with real-Chrome cache/focus and live-region mutation evidence.
- Workflow CLI change binding and deliberate optional-field clearing for #20/#24 merged in [PR #77](https://github.com/lucianhanga/ai-council-github-template/pull/77) with real-CLI preservation/clearing regressions.
- Secondary rate-limit and malformed-configuration classification for #41/#42 merged in [PR #79](https://github.com/lucianhanga/ai-council-github-template/pull/79) with collector/API side-effect regressions.
- Direct dashboard entry-point compatibility for #21 merged in [PR #81](https://github.com/lucianhanga/ai-council-github-template/pull/81) with real subprocess import/credential-guard coverage.

For current implemented behavior rather than planned work, read [Current implementation](CURRENT_IMPLEMENTATION.md). For operator actions, see [Usage](USAGE.md).
