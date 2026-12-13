# Product development

## Method

AI Council uses a GitHub-centered, specification-driven workflow with small usable increments:

1. Track the outcome and acceptance criteria in a GitHub issue/epic.
2. Explore the existing project before choosing dependencies or architecture.
3. Create one focused OpenSpec change containing proposal, design, requirement deltas, and tasks.
4. Run strict OpenSpec validation and obtain human approval of the exact planning revision.
5. Implement in a task-specific Git worktree and feature branch, never directly on protected `main`.
6. Use test-driven development for behavior changes and preserve existing safety checks.
7. Run the complete quality gate and request independent review appropriate to the risk.
8. Open a pull request and let a human decide integration. No automatic merge.
9. Reconcile tasks and archive the OpenSpec change after acceptance.

Significant decisions belong in OpenSpec design or ADRs, not only in agent chat. Agent completion, HTTP success, and artifact presence are not human approval.

## Roles and tools

- **Kimi:** default planning, implementation, fixes, and tests.
- **Claude:** architecture and high-risk escalation.
- **Codex:** independent engineering challenge and review rotation.
- **CAO:** provider-specific terminal execution and isolated worktrees.
- **GitHub:** issues, native dependencies, project status, PRs, and CI.
- **OpenSpec:** durable requirements and implementation evidence.

Role is separate from provider/model. Provider availability or a successful process does not replace independent review.

## Inception roadmap

Epic [#14](https://github.com/lucianhanga/ai-council-github-template/issues/14) owns the original product-delivery sequence:

| Milestone | Outcome | Current state |
|---|---|---|
| M1 | Manual inception and complete workflow visualization | Merged in PR #26; issue #15 Done |
| M2 | Independent architecture council and review visualization | Merged in PR #55; issue #16 complete |
| M3 | Dependency-aware GitHub planning and approved publication | Merged through PR #64; issue #17 complete |
| M4 | Real document upload/retrieve walking skeleton | Merged in PR #66; issue #18 complete |
| M5 | Thin launcher automation and recovery | Merged in PR #68; issue #19 complete |

The detailed sequence and acceptance criteria are in the [project-inception roadmap](superpowers/plans/2026-12-04-project-inception-roadmap.md).

## Delivery control room roadmap

Epic [#32](https://github.com/lucianhanga/ai-council-github-template/issues/32) is a sibling track, not a replacement for M1–M5:

- [#33 CR1](https://github.com/lucianhanga/ai-council-github-template/issues/33): read-only delivery backlog mirror with host-run sync.
- [#34 CR2](https://github.com/lucianhanga/ai-council-github-template/issues/34): safe agent workspaces after #27–#29.
- [#35 CR3](https://github.com/lucianhanga/ai-council-github-template/issues/35): sprint history after CR1.
- [#36 CR4](https://github.com/lucianhanga/ai-council-github-template/issues/36): statistics after CR2 and CR3.
- [#37 E2E](https://github.com/lucianhanga/ai-council-github-template/issues/37): final acceptance after M5 and CR4.

Use the [control-room design](superpowers/specs/2026-12-04-delivery-control-room-design.md) and [CR1 implementation plan](superpowers/plans/2026-12-04-delivery-control-room-cr1.md). UI work follows the [approved visual reference](images/ai-council-ui-theme.svg) and the UI rule in `AGENTS.md`.

## Quality and review

Run the template's configured checks before completion:

```bash
bash .ai/scripts/quality-gate.sh
openspec validate --all --strict
docker compose --project-name <project> --file infra/ai-council/compose.yaml config --quiet
```

When package metadata changes, also run the lockfile check from `infra/ai-council/cli-packages`:

```bash
npm ci --ignore-scripts --dry-run --no-audit --no-fund
```

Browser changes require real browser evidence for responsive behavior, keyboard/focus, text-only untrusted content, error/stale states, and existing follow-up behavior. Manual checks must record commands and observed results; do not describe them as automated browser tests.

The Chrome/CDP fixtures use request counts, rendered state, and route-only in-flight diagnostics rather than readiness sleeps. Visible-dashboard scenarios explicitly foreground their Chrome target and set the document visibility fixture to `visible`; hidden startup and recovery transitions must be simulated explicitly. Deliberate negative checks must document their bounded observation window. Restore global fetch mocks in `finally` blocks and never log authorization headers or response bodies. Workflow polling remains independent of stalled CAO reads; JSON requests have a composed 10-second deadline and visibility recovery must not duplicate schedules.

Run the focused polling regression and the extended suite when changing that behavior:

```bash
python3 -m unittest tests.test_browser_regressions.BrowserRegressionTests.test_workflow_polling_survives_pending_cao_request -v
python3 -m unittest tests.test_browser_regressions.BrowserRegressionTests.test_dialogue_and_agents_regressions_in_real_chrome -v
```

For integrated issue #37 acceptance, run:

```bash
python3 -m unittest tests.test_e2e_acceptance -v
```

This spawns a disposable repository, seeds local evidence, exercises real dashboard APIs and Chrome before and after updater/restart, checks explicit retention and native publication preview, and verifies dirty/project-owned/runtime preservation. It uses fake CAO/GitHub boundaries: no provider login, credential, GitHub write, publication, or automatic approval is involved. Install/use rsync, Node.js, and Chrome so the scenario does not skip. The existing non-root document-manager Docker check remains separately opt-in with `RUN_DOCUMENT_MANAGER_DOCKER=1`.

## Updates and technical debt

Template changes reach adopted projects through explicit preview/apply updates. Managed files update only when unmodified; conflicts preserve local customizations. Project configuration, generated product/architecture artifacts, workflow state, runtime observations, and credentials are project-owned.

Deferred work is never kept only in conversation. Create a linked issue under epic [#5](https://github.com/lucianhanga/ai-council-github-template/issues/5) and add it to the AI Council Development project. Obsolete requirements are closed as not planned when open and removed from the active board without deleting history.

See [Next steps](NEXT_STEPS.md) for the current prioritized work and [Usage](USAGE.md) for operator commands.
