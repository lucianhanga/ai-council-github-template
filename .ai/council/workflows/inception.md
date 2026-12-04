# Manual project inception workflow

Use this workflow for M1. It creates product and architecture artifacts without target-product code or GitHub writes.

## D0 — Intake

Read the human brief and repository context. Record material constraints, existing behavior, and the intended MVP.

## D1 — Discovery

Use `roles/discovery.md` and the product templates. Produce the vision and story map, label assumptions and open questions, and obtain G1 approval for the exact artifact revision.

Record the handoff to architecture with the artifact and revision. Do not treat artifact creation as approval.

## D2 — Architecture

Use `roles/architect.md` and the architecture templates. Produce the blueprint, quality-attribute proposals, risks, diagrams, and decisions. Use `workflows/architecture-review.md` for independent review. Obtain G2 approval for the exact reviewed revision.

Any material change after approval requires a new revision and renewed approval.

## Stop condition

Stop after G2. Planning, publication, implementation, and PR integration belong to later milestones and require separate authorization.

## Utility commands

From the project root:

```bash
python3 tools/council_workflow.py init --change <focused-change>
python3 tools/council_workflow.py set-stage D1 --status in-progress --owner kimi
python3 tools/council_workflow.py record-gate G1 --artifact docs/product/vision.md --decision approved --approver <human>
python3 tools/council_workflow.py handoff D1 D2 --artifact docs/product/vision.md --reason 'Approved product intent'
python3 tools/council_workflow.py validate
```

Do not use utility commands to create missing evidence or bypass missing human approval.
