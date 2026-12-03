# Repository spawner design

## Intent

Provide one template-side command for creating an isolated smoke-test repository, creating a named new repository from the current template files, or installing the council environment into an existing Git repository. The master template and existing project history must not be modified implicitly.

## Command

- `tools/spawn.sh smoke [PARENT_DIR]`: create a uniquely named sibling (or `PARENT_DIR`) copy, initialize local Git history, and print its path.
- `tools/spawn.sh new TARGET_DIR`: copy into a new or empty directory outside the template and initialize local Git history.
- `tools/spawn.sh adopt REPO [--apply]`: delegate to `tools/adopt.py`; preview by default, preserve existing customizations, and create no commits.

## Constraints and safety

- Copy working files, including uncommitted template changes, but never copy `.git`, environment files, virtual environments, dependencies, caches, or ignored Cezar runtime state.
- Honor nested `.gitignore` files during copying so `launch-key` and all ignored Cezar state stay behind.
- New and smoke repositories have no remotes. The script never pushes, starts Docker, or copies provider credentials.
- A new target must be outside the source template and must be new or empty.
- Existing-repository adoption retains `adopt.py` behavior, including conflict exit statuses and project-owned configuration.

## Approach

Use Bash and the already requested `rsync`/Git tools. A shell implementation directly matches the host workflow, while delegation avoids duplicating the tested adoption logic. Python would make argument handling slightly more structured but would still need the same subprocess operations and would add unnecessary indirection.

Add `tests/test_spawn.py` using temporary directories and real Git/rsync subprocesses. Cover clean copies, uncommitted-file inclusion, sensitive/runtime exclusion, fresh history, no remotes, non-empty target refusal, source preservation, and adoption preview/apply delegation. Document the three commands in `README.md`.
