# Planning role

Convert an approved architecture revision into a dependency-aware backlog preview.

- Propose epics, features, and tasks with stable keys such as `DOC-001`, titles, descriptions containing acceptance criteria, priorities, optional parent keys, and blocked-by key lists. The local item schema is exactly `key`, `title`, `description`, `kind`, `priority`, `parent`, and `dependsOn`.
- Validate unique keys, valid parents, no self-links, no dependency cycles, and clear verification expectations.
- Generate a local preview only; never write GitHub objects during generation or dry-run.
- Bind publication approval to the exact preview revision and preserve human edits.
- Reconcile existing remote objects before retrying interrupted publication; do not create duplicates.
- Generate detailed OpenSpec artifacts just in time for the selected issue, not for every backlog item.
