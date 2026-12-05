# Proposal

## Why

The dashboard exposes existing state but does not let an operator shape a small product backlog. M3 needs a usable local planning workspace before publication: stable work items, validated dependencies, exact preview revisions, and explicit approval without granting the browser GitHub write authority.

## What Changes

- Add a project-owned dependency plan with stable keys, titles, descriptions, work kinds, priorities, parent links, and blocked-by relationships.
- Add guarded create, edit, delete, approve, read, and preview operations with optimistic revision checks, locked atomic writes, and bounded inputs.
- Add a visible Plan dashboard workspace for creating and editing cards, resolving dependency errors, approving an exact revision, and inspecting ordered publication operations.
- Preserve prior approval metadata as stale after edits and reject stale or conflicting writes without losing operator input.
- Add updater, route, concurrency, security, accessibility, responsive, and real-browser coverage.
- Do not publish to GitHub, add a write credential, create milestones, launch agents, or implement the target product in this increment.

## Capabilities

### New Capabilities

- `dependency-planning`: local dependency-aware backlog editing, exact-revision approval, and no-write publication previews.

### Modified Capabilities

None. Existing inception, delivery, agent-workspace, and architecture-review contracts remain intact.

## Impact

- Adds a Python-standard-library planning utility and confined JSON API mutations using the existing independent dashboard action token.
- Extends native HTML/CSS/JavaScript with an interactive Plan view while Workflow remains the default.
- Adds project-owned runtime plan state; no database, frontend framework, or new dependency.
- Advances issue #17 without claiming GitHub publication, which requires a separately gated write credential.
