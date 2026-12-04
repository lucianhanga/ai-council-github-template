# Project guidance for AI coding agents

Read `.ai/council/POLICY.md` before using tools or changing code.

- Follow existing application architecture, tests, linting, and dependency management.
- Do not invent a language/framework: inspect the codebase first.
- Add tests for behavioral changes.
- Prefer minimal, reviewable commits and a PR to the protected base branch.
- Do not disable safety checks or read credentials.
- Configure the actual project's test command in `.ai/council/project.json`.
- For dashboard UI/UX, use `docs/images/ai-council-ui-theme.svg` as the approved visual reference: dark navy surfaces, mint primary accents, amber attention states, compact developer-focused cards/chips, readable metadata, responsive layouts, visible keyboard focus, and status text that never relies on color alone.
- Track intentionally deferred work in [Epic: Improvements and technical debt](https://github.com/lucianhanga/ai-council-github-template/issues/5). Create a linked issue for each item and add it to the AI Council Development project; do not rely on conversation history.
