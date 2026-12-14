# Bootstrap one isolated project

## New repository
1. Push this skeleton as `YOUR_USER/ai-council-template`, then in GitHub enable **Settings → Template repository**.
2. From the template checkout, run `./ai-council provision --owner YOUR_USER --name new-app --template YOUR_USER/ai-council-template --path /absolute/path/new-app --private` to preview without writes.
3. Repeat the identical request with `--apply`. Host `gh` authentication needs repository and `project` scopes; M1 supports user owners only, and private rulesets require a supported plan.
4. Review the generated setup branch and human-merge its PR. Repeat the original request with `--status` to verify the merge, or `--reconcile` after an interrupted operation. Only `--apply` resumes mutations.
5. `cd /absolute/path/new-app && ./ai-council up && ./ai-council login`, then authenticate with each official CLI.
6. Set the app's own toolchain in Dockerfile and CI setup script. Preserve the generated Project mapping and set the actual project `test_command` through a reviewed change.

Provisioning stores only sanitized identities in `$HOME/.config/ai-council/provisioning/` and never copies host credentials into the clone. Its `pending-app` configuration disables ambient host publication/PR operations until the separate M2 App broker or a distinct approved ongoing credential exists. M3 lifecycle automation, M4 delegated merges, organization support, automatic remote deletion, and ruleset-aware host-job check discovery are not part of M1. See [Usage](USAGE.md#create-or-adopt-a-project) for the complete contract.

After the M1 setup PR merges, use `./ai-council github-app preview --repository OWNER/NAME` and follow [Usage](USAGE.md#github-app-credential-broker) for explicit App registration/adoption and selective installation. Activation creates a separate migration PR and remains `pending-app` on main until human merge; no key or installation token is handed to the clone or provider container.

## Existing repository
1. Clone the existing repo and create a new branch; do not replace its existing files.
2. `python3 /path/to/ai-council-template/tools/adopt.py /path/to/existing-repo` (preview).
3. `python3 /path/to/ai-council-template/tools/adopt.py /path/to/existing-repo --apply`.
4. Resolve `CONFLICT` output manually; existing configs are never silently overwritten.
5. Configure project test command, commit changes on a branch, open a PR.
6. `cd /path/to/existing-repo && ./ai-council up && ./ai-council login`.

## Updating an existing repo
Run the same `adopt.py` command using the NEWER version of your skeleton. Only files recorded as unchanged since installation are automatically updated. The installer never copies `.git`, app source, or credential data.

## Isolation
- Each repo path has a unique Docker Compose project name (SHA-256-based), container, network, and named HOME volume.
- A random loopback-only host port is used for each cockpit. `./ai-council url` prints it.
- `docker compose down` keeps data; `./ai-council destroy` deletes auth/state volume with confirmation.
- CAO manages separate task worktrees inside the repo-specific runtime; launcher shutdown never deletes them implicitly.
- All three CLI logins live in the same container for that repository. It is **cross-repo** isolation, not per-provider credential isolation. Hardening requires separate workers per provider.
- No Docker socket, other project bind mount or host HOME is made available in the container.
- The root filesystem is read-only; `/tmp` is a bounded `nosuid,nodev` tmpfs, while the repository and per-repository home volume remain writable.

## Optional read-only delivery mirror

CR1 keeps the GitHub read credential on the host, outside the agent container. Use a separately provisioned classic token with `read:project` and the minimum repository-read access required for the configured repository. Project-write scope is refused by default. Never put the token in `.ai/council/project.json`, browser content, Git, or logs.

Store the token in a regular, non-symlink file owned by the current user with mode `0600`. The default path is `$HOME/.config/ai-council/github-read-token`; `AI_COUNCIL_GITHUB_TOKEN_FILE` can select another approved path. Do not print the token or reuse the `gh` login implicitly.

Add a human-reviewed `delivery` object to `.ai/council/project.json`. Use the real project and field/option IDs; the following shape is illustrative, not a shared default:

```json
{
  "version": 1,
  "repository": "owner/name",
  "project": {"ownerType": "user", "owner": "login", "number": 21, "id": "PVT_test"},
  "fields": {
    "status": {"id": "PVTSSF_test", "categories": {"todo": ["opt-t"], "inProgress": ["opt-i"], "review": [], "blocked": [], "done": ["opt-d"]}},
    "iteration": null,
    "priority": null,
    "estimate": null
  },
  "selectedIterationId": null,
  "eligibility": {"includePullRequests": false, "includeDrafts": false, "excludeParents": true, "excludeLabels": []},
  "calendar": {"timezone": "UTC", "workdays": [1, 2, 3, 4, 5], "holidays": []},
  "refresh": {"staleAfterSeconds": 900, "maxItems": 2000}
}
```

Run each command on the host from the repository root:

```bash
python3 tools/council_github.py discover  # inspect the configured project/field IDs
python3 tools/council_github.py check     # validate current live mappings
python3 tools/council_github.py sync      # explicitly collect one complete snapshot
```

The dashboard's **Progress** and **Backlog** views read only `.ai/council/runtime/github/`; their GET requests never contact GitHub. Runtime directories use mode `0700`, files use `0600`, and only complete collections replace the last snapshot. Failed or partial syncs preserve prior data with explicit stale/error details. No Iteration/Priority/Estimate mapping is required: issue counts still work, and items without an iteration are **Unscheduled**. The updater preserves project configuration, workflow state, runtime observations, and dirty worktrees.

CR1 has no automatic refresh, GitHub writes, cross-repository aggregation, charts, history, points sums, or PR/OpenSpec correlation. Live acceptance requires separately authorized disposable GitHub resources and a manual count/exclusion tally.

## Dev Containers
For a fresh project, use "Dev Containers: Reopen in Container". If your existing project already has a `.devcontainer/` configuration, do not overwrite it; use `./ai-council` beside your existing container, or deliberately merge its settings.

## Validation evidence
This scaffold's Python tests validate installer logic, workflow validation, dashboard routes, and configuration syntax. Docker, provider login, CAO execution, browser rendering, updates, and merged PR checks have been exercised in the smoke environment. Read [CURRENT_IMPLEMENTATION.md](CURRENT_IMPLEMENTATION.md) for the observed evidence and remaining limitations rather than assuming every provider or workflow capability is identical.
