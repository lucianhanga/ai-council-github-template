# GitHub Provisioning and Delegated Council Operations Roadmap

> **For agentic workers:** This is the cross-milestone roadmap, not authorization for a single large implementation. Start with #103 and create a focused OpenSpec implementation plan for each milestone before product code. Steps use checkbox syntax for milestone tracking.

**Goal:** Provision isolated AI Council repositories/Projects and manage their approved GitHub lifecycle through host-only, least-privilege credentials.

**Architecture:** A host-run provisioning wizard creates the repository, protected branch/CI, and Project. A repository-scoped GitHub App supplies short-lived tokens to fixed host-side operations; existing publication journals, exact-run records, isolated worktrees, and PR evidence remain authoritative.

**Tech Stack:** Existing Python host utilities, GitHub REST/GraphQL, GitHub CLI for one-time bootstrap, Git worktrees, Docker Compose, and the current native dashboard. M0 must approve any JWT/signing dependency or adapter.

**Spec:** `docs/superpowers/specs/2026-12-12-github-provisioning-design.md`

## Global Constraints

- Read `AGENTS.md` and `.ai/council/POLICY.md` before implementation.
- Use one focused OpenSpec change and task worktree per milestone; do not edit protected `main` directly.
- No production secret in Git, prompts, browser content, artifacts, CI logs, runtime journals, or provider environments.
- Agent prompts are not access controls; enforce fixed host routes, repository identity, permissions, and credential confinement in code.
- No automatic direct push/merge to protected `main`; M4 delegated merge requires separate explicit human policy approval.
- Do not change workflows, security configuration, rulesets, or project policy without the required explicit human approval.
- Preserve dirty worktrees and existing remote human edits; uncertain outcomes reconcile before retry.
- No automatic repository/Project deletion or broad ongoing Administration, Workflows, Secrets, or Variables permission.

## Review Focus

- **Cross-repository credential scope:** #105 must prove a token minted for one repository cannot read/write another.
- **Partial or duplicate provisioning:** #104 must cover interrupted repository/Project creation and repeated apply without duplicates or automatic deletion.
- **Untrusted issue/project text:** #106 must prove text cannot alter repository, route, permission, credential, or merge policy.
- **Stale delegated merge evidence:** #107 must reject changed head/base, missing reviews, failed checks, protected files, and policy mismatch immediately before mutation.
- **User versus organization Projects/auth differences:** #103–#105 must document and exercise supported combinations and honest PAT/App fallback limits.

## Executive Summary

The operator should run one setup wizard: confirm repository/Project details, authorize GitHub once, create protected repository/Project resources, install a repository-scoped App, and start the local council. Do not paste a long-lived token into the repository. Use a host-only GitHub App that mints short-lived installation tokens; retain an expiring repository-scoped fine-grained PAT only as a fallback.

M1–M3 deliver the useful MVP with supervised merges. M4 separately adds delegated merge policy and operational visibility after security acceptance.

## Milestones and Tickets

### M0 — Security design and permission contract

Ticket: [#103](https://github.com/lucianhanga/ai-council-github-template/issues/103)

- [x] Produce the approved OpenSpec proposal/design covering account types, App ownership, permission matrix, credential storage, PAT fallback, threat model, merge policy, and disposable-live resources.
- [x] Strictly validate planning artifacts and complete independent security/architecture review.
- [x] Produce independently reviewable M1 tasks before writing product code.

### M1 — Repository and Project provisioning

Ticket: [#104](https://github.com/lucianhanga/ai-council-github-template/issues/104)

Depends on #103.

- [x] Add host-only preview/apply/status/reconcile provisioning with exact repository, template, branch/CI, Project, and local-path evidence.
- [x] Add bounded idempotent journals and conflict/uncertain recovery without auto-deletion.
- [x] Pass fake-transport, real-Git, strict OpenSpec, full quality-gate, independent review, and authorized disposable-live acceptance.

### M2 — GitHub App onboarding and credential broker

Ticket: [#105](https://github.com/lucianhanga/ai-council-github-template/issues/105)

Depends on #104.

- [x] Register/adopt and install the least-privilege App; verify exact installation/repository.
- [x] Keep App keys in approved host storage and mint repository/permission-narrowed short-lived tokens for fixed operations.
- [x] Integrate existing read/publish/PR host jobs, add doctor/rotation/revocation/reinstall and PAT fallback, and prove no secret exposure.

Live acceptance verified repository-only PR operations, revocation, reinstall, and rotation. GitHub omitted `organization_projects` from the authorized user installation and its tokens, so user-owned Project delivery/publication and activation failed closed and remain unsupported for that credential combination; no live activation success is claimed.

### M3 — Managed development lifecycle

Ticket: [#106](https://github.com/lucianhanga/ai-council-github-template/issues/106)

Depends on #105.

- [ ] Manage approved issues, Projects, task branches, exact-worktree commits, pushes, and PRs through existing journal/run contracts.
- [ ] Preserve plan item → issue → run → commit → PR correlation and human merge approval.
- [ ] Prove the disposable brief → Project/issues → implementation → tested PR → human merge flow without duplicates.

### M4 — Delegated merge policy and operational visibility

Ticket: [#107](https://github.com/lucianhanga/ai-council-github-template/issues/107)

Depends on #106 and explicit human approval to change current merge policy.

- [ ] Add opt-in delegated merge with exact head/base, green required checks, required reviews, and separate protected-file/security/workflow/credential gates.
- [ ] Add sanitized installation/permission/expiry/sync/audit status and retry/reconciliation controls.
- [ ] Pass negative security tests, full quality gate, independent review, and authorized disposable-live acceptance.

## Proposed Component Map

- Create `tools/council_provision.py`: host-only repository/Project provisioning and journals.
- Create `tools/council_github_app.py`: App installation identity and short-lived credential broker.
- Modify `tools/council_host_jobs.py`: use the broker rather than ambient `gh` authentication and retain exact PR evidence.
- Extend `tools/council_publish.py`, `tools/council_github.py`, and `tools/council_automation.py` only through focused milestone specs.
- Add focused `tests/test_provision.py`, GitHub App broker tests, and lifecycle tests when their owning milestones define exact interfaces.

Names are M0 design inputs, not a requirement to implement every component in one PR.

## Acceptance Evidence Required for the Epic

- Strict OpenSpec validation and the complete project quality gate for every behavioral milestone.
- Independent architecture/security review appropriate to credential and merge authority.
- Authorized disposable-live creation and lifecycle evidence; no live success inferred from fake transports.
- Revocation, expiry, permission narrowing, identity recreation, rate-limit, concurrency, and secret-exfiltration negative tests.
- Documentation for operator setup, recovery, rotation, policy authority, and known user/organization limitations.

## Reboot Resume Instructions

Current saved state: M0 and M1 are complete and archived; the disposable setup PR merged and its provisioning journal is `complete`. M2 has the strict `add-github-app-broker` plan and local implementation is in progress. App registration/adoption, selective installation, activation PR merge, and live credential acceptance remain explicit gates. M1 is user-owner only; M3/M4 are not implemented.

1. Return to the repository root and update `main` with `git pull --ff-only origin main`.
2. Read `AGENTS.md`, `.ai/council/POLICY.md`, this roadmap, and `docs/superpowers/specs/2026-12-12-github-provisioning-design.md`.
3. Open epic [#102](https://github.com/lucianhanga/ai-council-github-template/issues/102) and confirm the milestone checklist.
4. Apply `add-github-app-broker` for #105 and verify its task checkboxes; do not register/adopt/install an App or accept credentials without explicit operator confirmation.
5. After M2 acceptance and archive, use a focused OpenSpec proposal for #106, then continue to #107 only after its separate policy approval.
6. Do not enable delegated merges while implementing M1–M3.

Suggested resume prompt:

> Resume `add-github-app-broker`. Read the saved design, roadmap, and OpenSpec apply state, then finish #105 local review before requesting live App authorization. Preserve host-only key custody, pending-app migration through a human PR, and supervised merges through M3.
