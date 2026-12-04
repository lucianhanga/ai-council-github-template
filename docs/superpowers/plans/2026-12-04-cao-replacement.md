# CAO Replacement and Thin Workflow Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Cezar with CAO after proving Kimi 3.1 Pro compatibility, and provide a secure thin website with collapsible live-execution nodes.

**Architecture:** CAO owns sessions, providers, worktrees, and output. A Python-standard-library dashboard serves static vanilla HTML/CSS/JS and proxies only allowlisted CAO routes with authentication and mutation protection. Cezar is removed only after the complete real-provider compatibility gate passes.

**Tech Stack:** CAO 2.5.5, Kimi Code 2.9.0 (`k3.1-pro`), tmux, uv/Python 3.11, Docker Compose, Python stdlib, vanilla HTML/CSS/JS, Python unittest.

**Spec:** `docs/superpowers/specs/2026-12-04-cao-replacement-design.md`

## Global Constraints

- Do not remove Cezar until the full compatibility gate passes.
- Do not modify `.github/workflows/`, `.ai/scripts/`, or `.ai/council/project.json`.
- Keep CAO API on container loopback; publish only the custom dashboard on host loopback.
- Set `CAO_MEMORY_ENABLED=false`; no CAO memory/fleet/learning/scheduled flows.
- Never expose dashboard tokens or provider credentials, and never implicitly delete worktrees.
- Do not modify `.github/workflows/`, `.ai/scripts/`, or `.ai/council/project.json`.

## Review Focus

- Docker publishing must not expose CAO itself; only the dashboard is public to host loopback.
- Worktree deletion must preserve dirty and committed work; no launcher/test cleanup may use CAO terminal deletion.
- Agent output is untrusted text and must never become HTML or an unbounded proxy response.
- CAO Agent Plugins must not be described as provider drivers; new providers require upstream/forked drivers.
- Kimi compatibility requires a successful thinking-enabled turn with `k3.1-pro`, not merely a launch record.

---

### Task 1: Prove the CAO compatibility gate

**Files:**
- Modify: `infra/ai-council/Dockerfile`
- Create: `infra/ai-council/cao-requirements.txt`
- Do not modify or remove Cezar files in this task.

**Interfaces:**
- Consumes: existing Node/Python container and provider home volume.
- Produces: CAO 2.5.5, `cao-server`, `cao`, tmux, uv, and a locked Python dependency graph.

- [ ] **Step 1: Install and lock CAO prerequisites**

Add `tmux` to the existing apt install. In an isolated `/opt/cao` virtual environment, install a resolved current `uv` pin and `cli-agent-orchestrator==2.5.5`, then write `uv pip freeze` to `cao-requirements.txt`. Rebuild from that file rather than an unlocked package install. Add `/opt/cao/bin` to PATH.

- [ ] **Step 2: Build and inspect CAO**

Build the smoke image and assert `cao-server --help`, `cao --help`, `tmux -V`, and `uv --version` work. Start CAO on `127.0.0.1:9889` with `CAO_MEMORY_ENABLED=false` and a generated owner-only local token. Inspect `/health` and `/agents/providers` with the token.

- [ ] **Step 3: Run the mock-provider check**

Use the upstream `test/providers/fixtures/bin` directory at tag `v2.5.5` for a no-token mock session. Verify the mock terminal output through the API; do not treat the fixture as available in the installed wheel.

- [ ] **Step 4: Run the real Kimi vertical slice**

Launch two independent worktree terminals with Kimi Code 2.9.0 and `--model k3.1-pro`, with thinking enabled. Confirm both outputs and worktrees, observe a successful thinking-enabled turn with the model visibly active, and send a follow-up that receives an observed response. Verify output recovery and that dirty/committed worktrees remain intact. Stop if any part fails and leave Cezar available.

### Task 2: Add the thin secure dashboard

**Files:**
- Create: `tools/council_dashboard.py`
- Create: `tools/dashboard/index.html`
- Create: `tools/dashboard/style.css`
- Create: `tools/dashboard/app.js`
- Create: `tests/test_dashboard.py`

**Interfaces:**
- Consumes: authenticated CAO `/health`, `/sessions`, `/sessions/{name}/terminals`, `/terminals/{id}`, `/terminals/{id}/output`, and `/terminals/{id}/inbox/messages` routes.
- Produces: dashboard static site and allowlisted `/api/*` proxy plus collapsible execution nodes.

- [ ] **Step 1: Write failing dashboard tests**

Test terminal normalization for missing/partial API data, HTML-safe rendering, exact proxy allowlists, Host/Origin/mutation-token checks, bounded request handling, and no terminal/session deletion route. Test that OpenSpec approval remains informational rather than inferred.

- [ ] **Step 2: Implement the Python dashboard server**

Use `http.server.ThreadingHTTPServer` and stdlib HTTP clients. Serve only `tools/dashboard` assets, return a per-dashboard action token from `/api/dashboard/config`, require it for follow-up POSTs, add CAO bearer authentication upstream, enforce Host/Origin checks, and bound upstream time and response sizes. Never serve the repository or print tokens.

- [ ] **Step 3: Implement the accessible web UI**

Before writing HTML/CSS/JS, run the required modern-web-guidance searches and retrieve the applicable accessible-disclosure and safe text/polling guidance. Build a responsive dark dashboard with informational OpenSpec/human-approval nodes and one native `<details>` element per CAO terminal. Show provider, status, worktree, last activity, truncated-output state, and text-only output. Poll with cleanup and expose stale/error states.

- [ ] **Step 4: Run dashboard and existing tests**

Run the new tests and full quality gate. Verify the page manually against real CAO API responses and follow-up delivery.

### Task 3: Remove Cezar and integrate launcher/propagation

**Files:**
- Modify: `ai-council`
- Modify: `infra/ai-council/compose.yaml`
- Modify: `infra/ai-council/cli-packages/package.json` and lockfile
- Modify: `tools/adopt.py`
- Remove: `.ai/cezar/config.json` and `.ai/cezar/workflows/*.yaml`
- Modify: `tests/test_adopt.py`, `tests/test_ai_council.py`
- Modify: architecture SVG and project documentation.

**Interfaces:**
- Consumes: verified CAO server and dashboard from Tasks 1–2.
- Produces: `ui`, `ui-background`, `url`, and `logs` backed by CAO, plus managed dashboard files and hash-verified removal of obsolete Cezar files.

- [ ] **Step 1: Add failing launcher/updater tests**

Pin CAO-backed launcher commands and `docker compose` port 4322. Add an adoption test proving an obsolete managed Cezar workflow is deleted only when its current hash matches the previous manifest, while a customized legacy file is preserved.

- [ ] **Step 2: Replace launcher/container behavior**

Start CAO and the dashboard from `ui`/`ui-background`; retain familiar URL/log commands. Bind the dashboard to the container interface and keep CAO on container loopback. Remove Cezar environment variables and set `CAO_MEMORY_ENABLED=false`. Do not delete terminals during shutdown.

- [ ] **Step 3: Remove Cezar from dependencies and adoption**

Remove `@open-mercato/cezar` and regenerate the npm lockfile. Remove Cezar workflow files from the template and adoption list, adding the dashboard and CAO requirement paths. Implement narrowly hash-verified obsolete-file removal without touching `.ai/cezar` runtime data.

- [ ] **Step 4: Update documentation and diagrams**

Replace Cezar roles in README/BOOTSTRAP/architecture SVG with GitHub + OpenSpec + CAO. Document provider extension limits, the compatibility result, dashboard usage, and legacy Cezar cleanup.

### Task 4: Verify and open the replacement PR

**Files:**
- Smoke-local copies of the intentional changes only; no generated runtime files.

- [ ] **Step 1: Run full verification**

Run all unit tests, npm lockfile dry-run, Compose config validation, and dashboard tests. Rebuild smoke and verify OpenSpec remains valid.

- [ ] **Step 2: Verify the user scenario**

Open the thin dashboard, confirm two worktree terminals and follow-up output, check `k3.1-pro`, and verify launcher URL/log commands. Confirm no Cezar process or package is required and the old home volume remains mounted.

- [ ] **Step 3: Open the PR**

Push the branch, add the compatibility evidence and dashboard security/preservation checks to the PR, add it to project 21 and the technical-debt epic, and leave it open for human review. Provide the post-merge smoke refresh commands.
