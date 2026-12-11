# project-inception Specification

## Purpose

Lets an operator turn a high-level product brief into scoped, reviewable product and architecture artifacts before implementation begins.

## Requirements

### Requirement: Reusable inception guidance

The template SHALL provide role guidance for discovery, architecture, independent review, and planning, plus lightweight product and architecture document templates. The guidance SHALL NOT mandate a language, framework, cloud, or distributed architecture.

#### Scenario: Reuse in a new project

- **WHEN** an operator initializes a disposable project from the template
- **THEN** the role guidance and document templates are available without changing project-owned content

### Requirement: Product and architecture artifacts

The workflow SHALL produce a product vision, story map, architecture blueprint, measurable quality-attribute proposals, risks, and relevant decisions. Each artifact SHALL identify assumptions, unresolved questions, and material constraints without inventing missing facts.

#### Scenario: Complete M1 discovery

- **WHEN** an operator supplies a small personal document-manager brief
- **THEN** the generated artifacts define an upload/retrieve MVP, defer AI search, and identify unresolved decisions without implementing application code

### Requirement: Exact-revision approval

The workflow SHALL record each gate decision with the referenced artifact, exact commit or content hash, decision, approver, and timestamp. A material artifact change SHALL invalidate its previous approval for dependent work.

#### Scenario: Approval becomes stale

- **WHEN** an approved artifact is modified after its gate decision
- **THEN** workflow validation marks that approval stale and blocks dependent transitions

### Requirement: No unauthorized side effects

The M1 workflow SHALL NOT publish GitHub changes, modify protected `main`, merge a pull request, expose credentials, or implement the target product.

#### Scenario: Manual inception run

- **WHEN** the operator runs the M1 workflow in a disposable repository
- **THEN** all resulting artifacts are version-controlled and no remote issue, PR, or production deployment is created

### Requirement: Exact late-artifact recovery

When a failed or uncertain provider stage has no recorded artifact hash but its expected artifact appears later, the workflow SHALL adopt that artifact only after proving the exact provider, session, incarnation, working directory, terminal status, and bounded current content. Adoption SHALL NOT send another provider prompt.

#### Scenario: Late artifact is adopted without another provider call

- **WHEN** a failed artifact stage has a recorded session and the exact completed or idle provider has subsequently written a regular, confined, bounded artifact
- **THEN** the workflow records its current content hash and continues without launching, resuming, or messaging a provider

#### Scenario: Late artifact cannot be verified

- **WHEN** the artifact is missing, changed, oversized, symlinked, or its provider/session/incarnation/working-directory evidence is unavailable or mismatched
- **THEN** adoption fails closed without recording a hash or issuing another provider request

#### Scenario: Existing artifact identity remains immutable

- **WHEN** an artifact already has a recorded hash
- **THEN** late recovery SHALL NOT replace it with different content or bypass the existing stale-artifact validation
