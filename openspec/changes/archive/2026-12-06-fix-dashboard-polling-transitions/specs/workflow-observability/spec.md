# workflow-observability Delta

## MODIFIED Requirements

### Requirement: Complete workflow visualization

The dashboard SHALL display all manifest stages and their owners, artifacts, revisions, CAO session references, handoffs, decision gates, and quality checks. It SHALL also display current CAO terminal provider, model, status, worktree, and latest available output. Polling SHALL prune browser node state for manifest entries that were removed, preserve surviving native disclosure/focus state, and create fresh state if an entry is later re-added.

#### Scenario: Inspect an implementation agent

- **WHEN** an operator expands a CAO terminal node
- **THEN** the node shows its current status, worktree, latest text output, and protected follow-up form

#### Scenario: Manifest entry removed and re-added

- **WHEN** polling removes a manifest entry and a later response re-adds it
- **THEN** the removed browser node is pruned, unrelated surviving expansion/focus remains stable, and the re-added node does not resurrect stale expansion state
