# AI Council Update Command Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `./ai-council update [TEMPLATE_PATH] [--apply]`, remembering the template source after the first applied update while preserving non-destructive preview and conflict behavior.

**Architecture:** The Bash launcher parses and validates the update request, reads a remembered source from the existing ignored manifest, and `exec`s the source checkout's real `tools/adopt.py`. The Python updater saves its resolved source root only when applying changes; no Docker command runs during an update.

**Tech Stack:** Bash, Python 3 standard library, Python `unittest`, existing `tools/adopt.py` manifest.

**Spec:** `docs/superpowers/specs/2026-12-03-ai-council-update-design.md`

## Global Constraints

- Use the existing Bash launcher and Python updater; add no dependencies.
- Preserve dry-run-by-default behavior and require `--apply` to write project files.
- Keep manifest schema `1` and the existing `files` mapping compatible with older manifests.
- Do not download code, commit, push, rebuild Docker, restart containers, or touch credentials/volumes.
- Preserve direct `python3 tools/adopt.py REPO [--apply]` usage.

## Review Focus

- Missing remembered source must produce actionable usage rather than a Python or shell traceback; Task 1 tests this.
- Preview with a new source must neither save that source nor write managed files; Task 1 tests this.
- Applying must safely overwrite the currently running launcher; Task 1 exercises a real self-update through `exec`.
- Saved paths containing spaces must survive both launcher and updater argument handling; Task 1 uses such a temporary project path.
- Invalid options, duplicate `--apply`, and multiple source paths must fail before invoking the updater; Task 1 tests this boundary.

---

### Task 1: Add failing update-command and manifest-source tests

**Files:**
- Create: `tests/test_update.py`
- Modify: `tests/test_adopt.py:27-37,67-79`

**Interfaces:**
- Consumes: `ai-council update [TEMPLATE_PATH] [--apply]` and `.ai/council/template-manifest.json` with optional string `source`.
- Produces: reusable temporary-project helpers that copy the real launcher and invoke it without Docker.

- [ ] **Step 1: Add launcher tests**

In `tests/test_update.py`, create each temporary project under a directory containing spaces, initialize it with Git, and copy the real `ai-council` launcher. Add tests asserting:

- Bare `update` without a saved source exits `2` and prints usage showing `update [TEMPLATE_PATH] [--apply]`.
- `update TEMPLATE` prints `PREVIEW`, does not create a manifest, and does not add `.ai/council/POLICY.md`.
- `update TEMPLATE --apply` succeeds, writes manifest `source` equal to the resolved template root, and exits without a self-overwrite syntax error.
- A subsequent bare `update` uses the saved source and prints `PREVIEW` with the expected project path.
- Unknown options, repeated `--apply`, and two source paths exit `2` with usage and do not create a manifest.

Use the real template and updater for these tests; update mode must not require the Compose file or Docker daemon.

- [ ] **Step 2: Extend updater manifest tests**

In `test_manifest_tracks_managed_files_and_project_config_stays_private`, assert that applied manifests contain `source == str(TEMPLATE.resolve())` alongside the existing `files` assertions. In `test_dry_run_makes_no_changes`, assert that no manifest is created.

- [ ] **Step 3: Run tests and confirm the new behavior fails**

Run:

```bash
python3 -m unittest discover -s tests -p 'test_update.py' -v
python3 -m unittest discover -s tests -p 'test_adopt.py' -v
```

Expected: launcher tests fail because `update` is unrecognized or source handling is absent; the new manifest-source assertion fails. Existing tests otherwise retain their prior behavior.

### Task 2: Implement saved-source updates

**Files:**
- Modify: `tools/adopt.py:102-110,181-186`
- Modify: `ai-council:13-14,48-60`
- Test: `tests/test_update.py`, `tests/test_adopt.py`

**Interfaces:**
- Consumes: the command and manifest contract pinned by Task 1.
- Produces: manifest shape `{"schema": 1, "source": "/absolute/template", "files": {...}}`; older manifests may omit `source`.

- [ ] **Step 1: Save the source only on apply**

In `tools/adopt.py`, write `"source": str(SRC)` beside `schema` and `files` when creating the applied manifest. Do not alter dry-run behavior or the existing hash/conflict algorithm. After a completed apply, print a final reminder to review the changes and run `./ai-council up` when ready.

- [ ] **Step 2: Add the launcher command**

Add an `update)` case that accepts one optional source path and one optional `--apply` in either order. Reject unknown options, duplicate flags, and extra paths with exit `2` plus usage.

When no path is supplied, read `source` from `$ROOT/.ai/council/template-manifest.json` using Python's standard `json`/`pathlib` libraries. Treat an absent file or absent string `source` as “source required”; report malformed JSON or a non-string source cleanly. Require the selected path to contain `tools/adopt.py`, resolve it to an absolute physical directory, and quote all path expansions.

Build an argument array containing the project root and optional `--apply`, then use `exec python3 RESOLVED_TEMPLATE/tools/adopt.py ...` for both preview and apply so the running shell is replaced before self-overwrite. Add `update` and its argument form to the launcher's usage text.

- [ ] **Step 3: Run focused tests and confirm they pass**

Run:

```bash
python3 -m unittest discover -s tests -p 'test_update.py' -v
python3 -m unittest discover -s tests -p 'test_adopt.py' -v
bash -n ai-council
```

Expected: all tests pass and Bash syntax validation exits 0.

### Task 3: Document and verify the complete workflow

**Files:**
- Modify: `README.md:73-81`
- Modify: `ai-council` usage text if Task 2 left any update syntax undocumented.
- Test: all existing Python tests and documented static checks.

**Interfaces:**
- Consumes: the completed update command.
- Produces: user-facing first-use, later-use, conflict, and rebuild instructions.

- [ ] **Step 1: Update user documentation**

Show first use as `./ai-council update /path/to/ai-council-template --apply` and later use as `./ai-council update --apply`. Explain that omitting `--apply` previews, the source is stored in the ignored manifest, conflicts still require manual review, and `./ai-council up` separately rebuilds without removing login state.

- [ ] **Step 2: Run the full validation suite**

Run:

```bash
python3 -m unittest discover -s tests -v
python3 -m json.tool .devcontainer/devcontainer.json >/dev/null
bash -n ai-council .ai/scripts/quality-gate.sh
```

Expected: all commands exit 0 and every test passes.

- [ ] **Step 3: Exercise the delivered command end to end**

In a disposable temporary Git project, run the real launcher through explicit-path preview, explicit-path apply, and remembered-source preview. Confirm the second run needs no template argument, the launcher remains executable after being overwritten, and no Docker process or provider login is accessed.

- [ ] **Step 4: Inspect generated files**

Check the workspace for temporary repositories, manifests, caches, or logs created by verification. Remove only artifacts created by this task; retain the intentional design, plan, source, test, and README changes.
