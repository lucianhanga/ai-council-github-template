# Proposal

## Why

M1 creates an architecture blueprint, but the dashboard cannot show independent review of that exact revision. A single agent response is not an architecture council, and a missing or failed reviewer must never be mistaken for approval. M2 adds a bounded, reviewable Claude/Codex → Kimi synthesis → human-resolution workflow for small-product architecture decisions.

## What Changes

- Add versioned architecture-review records bound to a blueprint path and exact content hash, with independent Claude Code and Codex reviewer identities and separate worktrees/run links.
- Add structured findings with severity, evidence, affected artifact locations, provider status, and explicit incomplete/failed states.
- Add a separate Kimi synthesis that reconciles agreement/disagreement without inventing consensus or turning incomplete reviews into approval.
- Enforce at most two review rounds per blueprint revision and require explicit human resolution for material disagreement or escalation.
- Add a confined review-read endpoint and accessible Review navigation with per-reviewer status, findings, synthesis, round, and human-resolution state.
- Add focused schema, runtime, provider, browser, updater, and disposable-council evidence.
- Do not auto-approve, publish GitHub changes, merge PRs, implement the target product, create a database/frontend framework, or infer findings from terminal status alone.

## Capabilities

### New Capabilities

- `architecture-review`: exact-revision independent provider review, structured findings, bounded synthesis, and human-owned architecture decisions.

### Modified Capabilities

None. Existing inception, workflow, delivery, and agent-workspace contracts remain intact.

## Impact

- Adds a Python-standard-library review utility and project-owned runtime review records.
- Extends the existing dashboard with confined review reads and an accessible Review view.
- Reuses exact CAO identity and CR2 run links for reviewer/synthesis provenance.
- Adds no external dependency; uses focused tests, real browser evidence, and disposable provider runs.
- Defines the reviewed architecture input required by M3 planning without adding M3 publication authority.
