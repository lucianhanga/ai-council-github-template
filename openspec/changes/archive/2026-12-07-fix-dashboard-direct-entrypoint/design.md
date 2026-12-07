# Design

## Context

See proposal.md. Direct execution places `tools/` on `sys.path` rather than the repository root, so `from tools...` imports fail. Eight sibling CLI modules already insert `Path(__file__).resolve().parents[1]` when `__package__` is empty/None; the dashboard is the outlier.

## Goals / Non-Goals

**Goals:** reuse the established import bootstrap and verify both public entry points without side effects.

**Non-Goals:** no packaging refactor, server lifecycle change, installation command, or altered import behavior in module mode.

## Decisions

Import `sys` and add the sibling `__package__` guard before `tools` imports. Keep all server construction inside `main`; with required tokens absent, both entry points exit at the existing credential check before token-dependent setup, sockets, repository reads, or CAO access. Add one real subprocess test running both forms without credentials and checking the identical explicit credential error with no traceback/import failure.

## Risks / Trade-offs

- **Path insertion could shadow installed packages** → this is the established repository-local CLI pattern and applies only to direct execution.
- **Missing credentials could still start services** → subprocess assertions remove both token variables and require the existing credential error with no traceback or import failure.

## Migration Plan

1. Add the failing direct/module CLI test.
2. Apply the established import guard.
3. Run focused/full tests, strict OpenSpec, and independent review.
4. Merge through PR, close #21, sync, and archive.

## Open Questions

None.
