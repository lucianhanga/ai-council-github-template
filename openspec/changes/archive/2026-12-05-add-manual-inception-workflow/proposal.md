# Proposal

## Why

The current system can execute and visualize CAO terminals, but it cannot turn a high-level product idea into reviewed product and architecture artifacts. The dashboard also lacks a complete model of stages, handoffs, decision gates, and quality checks. M1 closes both gaps without adding another orchestration platform.

## What Changes

- Add reusable role and workflow guidance for intake, discovery, architecture, independent review, and dependency-aware planning.
- Add lightweight product and architecture templates using arc42/C4/ADR practices without mandating a technology stack.
- Introduce a versioned workflow manifest and validation utility for exact artifact revisions, gate decisions, handoffs, and quality-check evidence.
- Extend the existing thin dashboard to visualize all workflow stages and CAO terminal activity through accessible collapsible nodes.
- Add focused schema, workflow, proxy, and rendering tests.
- Do not add GitHub publication, autonomous launcher commands, a launch form, a database, a frontend framework, or Cezar compatibility.

## Capabilities

### New Capabilities

- `project-inception`: reusable discovery and architecture workflow that converts a product brief into scoped, reviewable product and architecture artifacts.
- `workflow-observability`: a validated workflow read model and dashboard visualization for stages, agent activity, handoffs, decision gates, and quality checks.

### Modified Capabilities

None.

## Impact

- Adds template-managed roles, workflow guidance, and documentation templates.
- Adds a Python-standard-library workflow utility and manifest schema.
- Extends the existing CAO dashboard and tests without changing its execution ownership.
- Uses the existing OpenSpec, CAO, Docker, GitHub, and updater contracts.
- Preserves project-owned artifacts, provider logins, runtime state, and dirty worktrees.
