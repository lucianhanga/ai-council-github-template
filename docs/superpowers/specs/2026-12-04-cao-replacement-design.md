# Replace Cezar with CAO and a Thin Workflow Dashboard

## Intent

Replace Cezar only after proving that AWS Labs' actively developed `cli-agent-orchestrator` (CAO) can execute the required real workflows. Preserve repository isolation, OpenSpec artifacts, parallel work, live follow-up messages, and human approval without building another orchestrator.

## Goals

- Verify CAO 2.5.5 with Kimi Code 2.9.0 and `k3.1-pro` before removing Cezar.
- Preserve Kimi, Claude, and Codex execution. CAO is multi-provider; future provider drivers require upstream contribution or a maintained fork, not merely an Agent Plugin.
- Run CAO and the dashboard inside the existing per-repository container with host-loopback-only access.
- Keep GitHub for work tracking and approvals and OpenSpec for durable requirements and decisions.
- Provide a small website with collapsible workflow nodes and live agent activity.
- Preserve provider logins, smoke history, and every uncommitted worktree.

## Non-goals

- No new workflow engine, database, custom agent protocol, or production SaaS.
- No CAO memory, fleet, learning, scheduled flows, or multi-project control plane in the pilot.
- No automatic merges, terminal-triggered worktree deletion, or public dashboard exposure.
- No Cezar compatibility layer or migration of Cezar runtime records into CAO.
- No claim that CAO supports every agent or that Agent Plugins add provider drivers.

## Constraints

- Do not remove Cezar until the full compatibility gate passes.
- Do not modify `.github/workflows/`, `.ai/scripts/`, or `.ai/council/project.json`.
- Do not expose host Docker sockets, credentials, or non-loopback ports.
- Do not change Docker capabilities or the read-only root filesystem.
- Keep the OpenSpec core profile and one focused change per branch.
- Never delete a CAO terminal/session when doing so can discard uncommitted or untracked work. Preserve work by branch, PR, or patch first.
- Do not print provider credentials or dashboard tokens.

## Approaches

1. **CAO plus a thin custom dashboard (selected).** Active and growing, supports the required providers and worktrees, and exposes the required APIs. This avoids a new orchestrator.
2. **OpenSpec Desktop.** Rejected for now: early beta and no current Kimi support.
3. **Custom orchestrator from scratch.** Fallback only if CAO fails the compatibility gate. It offers control but creates a maintenance burden.
4. **Other orchestrator platforms.** Rejected because they lack the required provider compatibility or repeat Cezar's platform-scale complexity.

## Design

### Stage 1: Full compatibility gate

Add only CAO prerequisites in a feature branch: `tmux`, `uv`, an isolated Python environment, and `cli-agent-orchestrator==2.5.5`. Lock the resolved Python dependency graph. Set `CAO_MEMORY_ENABLED=false` from the first launch. Keep Cezar available in a separate old-image rollback path.

Build the smoke image and verify all of the following with the real Kimi Code 2.9.0 CLI:

- `k3.1-pro` is visibly active during a successful thinking-enabled turn.
- Two independent worktrees execute and expose live output.
- A follow-up receives an observed response.
- Provider/terminal output can be recovered through the API.
- Dirty worktrees and committed worktrees are both preserved by the launcher and any test cleanup.

Use the upstream `test/providers/fixtures/bin` directory at tag `v2.5.5` for a no-token mock-provider check; it is not included in a normal CAO installation. If the real provider fails, stop and report rather than removing Cezar.

### Stage 2: Cezar removal and launcher integration

Only after the gate passes, remove the Cezar package, configuration, workflows, forwarding, and UI-specific launcher implementation. Keep legacy `.ai/cezar` paths ignored and never delete the user's history.

Retain the familiar `./ai-council ui`, `ui-background`, `url`, and `logs` commands for CAO. Run CAO itself on container `127.0.0.1:9889`. Bind only the custom dashboard to the container interface and publish it exclusively on host `127.0.0.1` with a random port. A dashboard bound only to container loopback would not work with Docker publishing.

Launcher shutdown must not implicitly delete CAO terminals or sessions. `tools/adopt.py` must stop distributing Cezar workflows and start distributing dashboard files; obsolete managed files are documented for manual cleanup or handled only by a narrowly scoped, hash-verified migration.

### Stage 3: Thin dashboard

Serve static HTML/CSS/vanilla JavaScript from a Python-standard-library server. CAO remains the owner of sessions, terminals, worktrees, and logs. No frontend framework, package manager, database, or custom agent runtime is introduced.

The initial view contains:

- **OpenSpec:** an informational link to the selected change/artifact path, not an inferred status.
- **Human approval:** an explicitly informational checkpoint owned by GitHub/the user; the dashboard does not pretend to enforce it.
- **Implementation:** one collapsible node per CAO terminal, with provider, status, branch/worktree, and live text output.
- **Review:** completed output and change status.

V1 does not infer associations between OpenSpec changes and CAO sessions. It is a terminal/workflow viewer, not a second source of truth. Poll session/terminal endpoints at a bounded interval; refresh individual terminals for current status. Treat `mode=full` as a truncated tail and expose truncation/staleness rather than implying complete history.

### Stage 4: Dashboard and proxy security

Use `CAO_AUTH_LOCAL_TOKEN`, generated per repository and stored only in the existing owner-only home volume. The proxy supplies it to CAO without exposing it in logs. Apply exact method/route allowlists, Host and Origin checks, a per-dashboard action token for mutations, and bounded upstream requests/response sizes. Render all agent output as text, never HTML.

Do not serve the repository as static content. OpenSpec artifact access, if later added, must use a confined, symlink-safe endpoint. Keep CAO's bundled UI only as a diagnostics escape hatch, not as a second management surface.

### Stage 5: Verification and rollout

Run unit tests for dashboard normalization, route restrictions, output escaping, and preservation behavior, plus the existing quality gate. Verify the real website, two independent terminals, and a follow-up response. Confirm `k3.1-pro` is honored and `CAO_MEMORY_ENABLED=false` is effective. Open a PR for human review and keep the old image available for rollback.

## Acceptance

- CAO launches with the pinned version and loopback-only API.
- Kimi Code 2.9.0 completes a thinking-enabled turn with `k3.1-pro` visibly active.
- Claude and Codex provider discovery works without exposing credentials.
- Two terminals appear independently with worktrees and live output.
- A follow-up receives an observed response.
- No dirty or committed worktree is deleted by launcher/test cleanup.
- Collapsible dashboard nodes display current agent activity without Cezar.
- The existing quality gate and new dashboard tests pass.
- `tools/adopt.py` propagates the replacement and no longer distributes Cezar workflows.
