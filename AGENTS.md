# Project guidance for AI coding agents

Read `.ai/council/POLICY.md` before using tools or changing code.

- Follow existing application architecture, tests, linting, and dependency management.
- Do not invent a language/framework: inspect the codebase first.
- Add tests for behavioral changes.
- Prefer minimal, reviewable commits and a PR to the protected base branch.
- Do not disable safety checks or read credentials.
- Configure the actual project's test command in `.ai/council/project.json`.
