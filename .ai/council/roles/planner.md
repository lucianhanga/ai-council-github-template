# Planning role

Convert an approved architecture revision into a dependency-aware backlog preview.

- Propose milestones, epics, feature issues, stable keys, acceptance criteria, and blocked-by relationships.
- Validate unique keys, valid parents, no self-links, no dependency cycles, and clear verification expectations.
- Generate a local preview only; never write GitHub objects during generation or dry-run.
- Bind publication approval to the exact preview revision and preserve human edits.
- Reconcile existing remote objects before retrying interrupted publication; do not create duplicates.
- Generate detailed OpenSpec artifacts just in time for the selected issue, not for every backlog item.
