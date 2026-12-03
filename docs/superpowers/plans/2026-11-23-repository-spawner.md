# Repository Spawner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add one safe command for disposable smoke copies, named new repositories, and non-destructive adoption into existing repositories.

**Architecture:** `tools/spawn.sh` handles copy-and-initialize modes with `rsync` and Git, and delegates existing-repository overlays to the tested `tools/adopt.py`. Standard-library `unittest` tests exercise the command through real subprocesses in temporary directories.

**Tech Stack:** Bash, macOS OpenRsync, Git, Python 3 `unittest`.

**Spec:** `docs/superpowers/specs/2026-11-23-repository-spawner-design.md`

## Global Constraints

- Never modify the source repository during `smoke` or `new`.
- Never copy `.git`, `.env*`, virtual environments, dependencies, caches, ignored runtime state, or credentials.
- Never configure a remote, push, start Docker, or commit in an existing repository.
- `adopt` remains preview-only unless `--apply` is supplied.
- The template directory has no `.git` metadata, so plan execution does not commit its own changes.

## Review Focus

- Nested Cezar ignore rules: verify `launch-key` and runtime files are absent from copies.
- Existing or nested targets: verify non-empty targets and targets inside the source are rejected before copying.
- Uncommitted source files: verify they reach smoke/new copies while source contents remain unchanged.
- Existing repositories: verify preview writes nothing and apply preserves local instructions without committing.
- Git identity/remotes: verify a local initial commit exists, branch is `main`, no remotes exist, and global Git configuration is unnecessary.

---

### Task 1: Smoke and new-repository creation

**Files:**
- Create: `tools/spawn.sh`
- Create: `tests/test_spawn.py`
- Modify: `README.md`

**Interfaces:**
- Produces: `tools/spawn.sh smoke [PARENT_DIR]` and `tools/spawn.sh new TARGET_DIR`.
- Output contract: successful commands print `REPOSITORY=<absolute-path>`.

- [ ] **Step 1: Write failing subprocess tests**

Create a temporary source fixture containing `tools/spawn.sh` copied from the template, representative `.gitignore` files, normal files, an uncommitted file, `.env` files, a fake `.git` directory, `.ai/cezar/launch-key`, and Cezar runtime files. Assert smoke/new copies include normal and uncommitted files, exclude sensitive/runtime files, contain one commit on `main`, have no remotes, print the repository path, and leave the source untouched. Add tests rejecting non-empty targets and targets inside the source.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -p 'test_spawn.py' -v`
Expected: FAIL because `tools/spawn.sh` does not exist.

- [ ] **Step 3: Implement copy-and-initialize modes**

Implement strict Bash argument parsing and these exact commands: `smoke [PARENT_DIR]`, `new TARGET_DIR`. Use `mktemp -d` for smoke, require new targets to be new/empty and outside the source, copy with `rsync -a --safe-links`, explicit safety excludes, and per-directory `.gitignore` filters. Initialize `main`, stage files, and commit with `git -c user.name="Council Smoke Test" -c user.email="smoke-test@localhost"`; verify no remotes and print `REPOSITORY=<path>` plus next-step guidance.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -p 'test_spawn.py' -v`
Expected: all smoke/new tests PASS.

### Task 2: Existing-repository adoption and documentation

**Files:**
- Modify: `tools/spawn.sh`
- Modify: `tests/test_spawn.py`
- Modify: `README.md`

**Interfaces:**
- Consumes: existing `tools/adopt.py REPO [--apply]` interface and exit statuses.
- Produces: `tools/spawn.sh adopt REPO [--apply]`.

- [ ] **Step 1: Write failing adoption tests**

Against a temporary existing Git repository, assert `adopt REPO` previews without creating `ai-council`, while `adopt REPO --apply` installs it, preserves existing `AGENTS.md` content, and creates no commit. Assert unsupported arguments fail with usage text.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -p 'test_spawn.py' -v`
Expected: FAIL because the `adopt` mode is unsupported.

- [ ] **Step 3: Implement delegation and usage documentation**

Delegate `adopt` directly to `python3 "$SOURCE/tools/adopt.py"`, preserving its output and exit status. Document all three modes, fresh provider-login requirements for new Docker volumes, and the fact that no mode pushes to GitHub.

- [ ] **Step 4: Run focused and complete verification**

Run: `python3 -m unittest discover -s tests -p 'test_spawn.py' -v`
Expected: all spawner tests PASS.

Run: `python3 -m unittest discover -s tests -v`
Expected: all project tests PASS.

Run: `bash -n tools/spawn.sh ai-council .ai/scripts/quality-gate.sh`
Expected: exit 0.

Run the spawner suite inside the existing council container and remove generated `__pycache__` files afterward. Do not rebuild Docker, invoke providers, or create a real repository outside test-controlled temporary directories.
