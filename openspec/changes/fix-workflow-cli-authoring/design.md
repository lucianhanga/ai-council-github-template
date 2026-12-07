# Design

## Context

See proposal.md. `init` creates `default_manifest(root)` without assigning `args.change`. Optional stage/check arguments default to empty strings or an empty list and are guarded by truthiness, so omission and deliberate clearing are conflated. The existing schema already permits the required empty values.

## Goals / Non-Goals

**Goals:** preserve current defaults for omitted options while making explicit clearing work through real CLI calls.

**Non-Goals:** no manifest schema change, new optional fields, interactive commands, or dashboard changes.

## Decisions

Assign `data['project']['change'] = args.change` before initial validation. Use `None` as the argparse default for optional stage/check fields and `is not None` guards. Thus `--owner ''`, `--session ''`, `--artifacts` with no values, `--command ''`, and `--evidence ''` deliberately clear, while omitted options retain prior content. Existing status/transition, artifact-confinement, revision, and manifest validation remains in force.

Add independent real-CLI tests: exact project binding; populated values unchanged when options are omitted; explicit empty values cleared. Run each regression before the corresponding production fix.

## Risks / Trade-offs

- **A None default could clear omitted values** → preservation assertions cover both stage and check commands.
- **Clearing artifacts could bypass path validation** → retain the existing loop for nonempty lists and final whole-manifest validation.

## Migration Plan

1. Add and run the failing init and clearing/preservation regressions.
2. Apply the focused assignment/default/guard changes.
3. Verify focused and full tests, strict OpenSpec, and independent review.
4. Merge through PR, close #20/#24, sync the ADDED requirement, and archive.

## Open Questions

None.
