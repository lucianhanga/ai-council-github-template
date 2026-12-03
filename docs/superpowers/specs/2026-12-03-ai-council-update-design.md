# User-Friendly AI Council Updates

## Intent

Let an adopted project update its AI Council files through its existing `./ai-council` launcher without requiring the user to remember the central template path or invoke `tools/adopt.py` directly.

## Goals

- Support an explicit template path on the first update and remember it for later updates.
- Preserve dry-run-by-default behavior; require `--apply` to write project files.
- Reuse the existing non-destructive updater and its conflict handling.
- Allow the launcher to update itself safely.
- Leave Docker volumes, provider logins, and project-owned configuration untouched.

## Non-goals

- Downloading template code from a Git remote or adding branch/tag selection.
- Automatically committing, pushing, rebuilding, or restarting containers.
- Changing the manifest's existing file-hash behavior or schema version.
- Fixing unrelated update conflicts for template-generated projects without a manifest.

## Constraints

- Use the existing Bash launcher and Python updater; add no dependencies.
- Keep the manifest ignored because the saved template path is local machine state.
- Do not read or modify credentials or Docker volumes.
- Preserve existing direct `tools/adopt.py` usage.

## Approaches

1. **Explicit path once, then remember it (selected).** The user approved this approach. It works offline and avoids fetching unreviewed code.
2. **Require the path every time.** Simpler but does not provide the requested convenient bare `./ai-council update` workflow.
3. **Configure a Git URL and fetch automatically.** Rejected because it adds network, authentication, branch-selection, and supply-chain concerns.

## Design

The launcher gains:

```bash
./ai-council update /path/to/ai-council-template          # preview
./ai-council update /path/to/ai-council-template --apply  # apply and remember
./ai-council update                                     # preview remembered source
./ai-council update --apply                             # apply remembered source
```

Argument order remains flexible for the optional path and `--apply`; unknown or extra arguments fail with usage guidance. If no path is supplied or saved, the command explains how to provide one. A supplied path is validated by the presence of its `tools/adopt.py`; execution remains local and explicit.

`tools/adopt.py` continues to store its existing `files` mapping and additionally stores `"source": <absolute template root>` in `.ai/council/template-manifest.json` whenever it applies an update. The manifest schema remains `1`, and older manifests without `source` remain valid. Direct updater use therefore also establishes the remembered source.

The launcher reads `source` from the manifest with Python's standard JSON library. It invokes the source checkout's `tools/adopt.py` with the project root and the original dry-run/apply choice. For apply mode it uses `exec` so Bash is replaced before the updater can overwrite the running launcher. Preview mode does not write the manifest or remember a newly supplied path.

After an apply, the updater's existing output is preserved. The user separately reviews changes and runs `./ai-council up` when ready; the update command does not restart Docker or touch logins.

## Builder Decisions

Keep implementation in `ai-council` and `tools/adopt.py`. Add focused Python `unittest` coverage using temporary directories and fake executables where needed, then run the existing full validation suite. Update the usage text and README update instructions to show the new workflow.
