# OpenSpec with Focused Cezar Execution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add OpenSpec 2.3.0 and a reduced-role Cezar configuration, then prove initialization, validation, parallel visibility, and cockpit health in the smoke checkout.

**Architecture:** GitHub remains the work tracker, OpenSpec owns durable specifications, Cezar supplies only execution visibility and interaction, and Docker supplies isolation. Generated OpenSpec integrations stay project-owned instead of becoming template-managed files.

**Tech Stack:** Node 22.23.5, npm lockfiles, Docker Compose, OpenSpec 2.3.0, Cezar 0.20.0, Python unittest.

**Spec:** `docs/superpowers/specs/2026-12-03-openspec-cezar-pilot-design.md`

## Global Constraints

- Do not modify `.github/workflows/`, `.ai/scripts/`, or `.ai/council/project.json`.
- Do not run package lifecycle scripts on the host or commit generated credentials/runtime state.
- Keep OpenSpec on the `core` profile and do not add wrapper commands or custom Cezar graphs.
- Do not merge the PR automatically; the human decides after review.
- Preserve provider logins and the existing smoke home volume.

## Review Focus

- The unscoped `openspec` npm package must not be used; only `@fission-ai/openspec` 2.3.0 is valid.
- OpenSpec initialization must not replace existing project-owned skills or instruction files.
- Single-project mode must be visible in Cezar health, with managers and automations disabled.
- Existing provider authentication must survive the rebuild.
- The smoke update must propagate through the existing manifest mechanism without saving a feature-worktree source.

---

### Task 1: Add and track the pilot dependency change

**Files:**
- Modify: `infra/ai-council/cli-packages/package.json`
- Modify: `infra/ai-council/cli-packages/package-lock.json`
- Modify: `infra/ai-council/compose.yaml`
- Create: GitHub issue for the pilot and link it to the technical-debt epic and development project.

**Interfaces:**
- Consumes: the existing locked CLI package and Compose environment.
- Produces: pinned OpenSpec 2.3.0 and `CEZ_SINGLE_PROJECT=1`, `CEZ_AUTOMATIONS=0`, `CEZ_MANAGERS=0`.

- [ ] **Step 1: Create a feature worktree and issue**

Create branch `feat/openspec-pilot` from `main`. Record the pilot goals and acceptance checks in one issue, add it to project 21, and reference it from epic #5.

- [ ] **Step 2: Update the dependency and Cezar settings**

Run `npm install --package-lock-only --ignore-scripts --save-exact @fission-ai/openspec@2.3.0` in `infra/ai-council/cli-packages`; leave all other dependency versions unchanged. Add the three environment values without changing mounts, ports, capabilities, or other security settings.

- [ ] **Step 3: Validate the static changes**

Run `npm ci --dry-run --ignore-scripts --omit=dev`, `docker compose config --quiet` through the existing launcher configuration, and `bash .ai/scripts/quality-gate.sh`. Expected: all exit 0 and all 24 tests pass.

### Task 2: Document the reduced-role workflow

**Files:**
- Modify: `README.md`
- Modify: `docs/BOOTSTRAP.md` if setup guidance would otherwise be incomplete.

**Interfaces:**
- Consumes: OpenSpec 2.3.0 and the narrowed Cezar environment from Task 1.
- Produces: exact initialization, validation, parallel task, and live-question instructions.

- [ ] **Step 1: Add concise usage documentation**

Document `openspec init --tools kimi,codex,claude --scope project`, `openspec validate --all --strict`, the three layer responsibilities, two independent parallel tasks, and a live question followed by recording significant decisions in OpenSpec. Include Kimi `/skill:openspec-*` syntax and state that the core profile is intentional.

- [ ] **Step 2: Review and commit the branch**

Run `git diff --check`, inspect the dependency/config/docs diff, and commit `feat: add focused OpenSpec pilot` without generated OpenSpec skills or runtime artifacts.

### Task 3: Verify the real smoke environment and open the PR

**Files:**
- Modify only the corresponding dependency and Compose files in `/Users/lucian.hanga/private/lgit/ai-council-smoke.ITEHl4` for local verification; do not overwrite its project-owned configuration or README.

**Interfaces:**
- Consumes: the committed Task 2 branch.
- Produces: a healthy OpenSpec/Cezar smoke environment and a reviewable PR.

- [ ] **Step 1: Apply and rebuild the smoke checkout**

Copy only the changed dependency and Compose files, then run `./ai-council up`. Do not point the remembered template source at the feature worktree and do not remove the existing home volume.

- [ ] **Step 2: Initialize and validate OpenSpec**

Inside the smoke container, run `openspec --version`, `openspec init --tools kimi,codex,claude --scope project`, and `openspec validate --all --strict`. Verify the expected shared-agent/Codex and Claude skill files exist and no provider credential files were created in the checkout.

- [ ] **Step 3: Verify Cezar and parallel visibility**

Start the cockpit and assert HTTP success. Verify health reports `singleProject: true`, `automations: false`, and `managers: false`. Run two small independent dry-run tasks if supported and confirm both appear through Cezar's run listing without consuming provider tokens; otherwise document the limitation and perform the health/config verification only.

- [ ] **Step 4: Open and verify the PR**

Push the feature branch, create a PR with validation evidence, add it to project 21, and confirm `quality-gate` passes. Leave it open for human review. Provide smoke refresh commands for after merge and a short parallel/live-question usage example.
