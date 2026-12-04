# AI Development Council — Isolated GitHub Repository Template

**One repository = one independent AI Council instance.** This project is a reusable skeleton for both **new GitHub repositories** (GitHub template repository) and **existing repositories** (non-destructive overlay).

It includes three official coding CLIs (Claude Code, Codex, Kimi Code), AWS Labs' CLI Agent Orchestrator (CAO), OpenSpec, portable skills, native review agents, isolated Docker Compose resources, a Dev Container, PR CI, and a safe copier/updater.

![Two repositories with independent AI Council containers, coding agents, persistent volumes, and a shared pull-request quality workflow](docs/images/ai-council-architecture.svg)

> This is an initial development scaffold, not a deployed service or a guaranteed security sandbox. Separate repositories cannot see one another through the standard container mounts. The three agents **within the same repo container share its login volume** and must still be treated as trusted. Worktrees provide Git isolation, not credential or process isolation.

## Architecture: copy the entire environment with each project

```text
GitHub: YOUR_ORG/ai-council-template  (marked "Template repository")
  │
  ├── Use this template -> YOUR_ORG/app-one
  │     ├── isolated Compose project + network + home/login volume
  │     ├── CAO + Claude + Codex + Kimi
  │     ├── repo-specific agent instructions / skills / workflows
  │     ├── task worktrees + code reviews
  │     └── its own PRs, tests and GitHub ruleset
  │
  ├── Use this template -> YOUR_ORG/app-two (independent)
  │
  └── tools/adopt.py -> EXISTING repo (preserves original code)
        └── the same isolated local deployment
```

**No common controller, no mounted directory of all projects, and no shared Docker home volume.** The root `./ai-council` launcher names each Compose project using a stable digest of its absolute checkout path. This also allows multiple repositories with the same folder name to coexist. Each project gets a random `127.0.0.1` cockpit port; use `./ai-council url` to display it.

## Step 1: Publish this skeleton to GitHub

From the cloned skeleton folder, use GitHub CLI (requires `gh auth login` on host):

```bash
# If you downloaded the ZIP, `git init` and make the first commit first.
git init -b main
git add .
git commit -m 'Initial isolated AI Council template'
gh repo create YOUR_ORG/ai-council-template --private --source=. --remote=origin --push
```

On GitHub, open the skeleton repo **Settings → General → Template repository** and enable the template checkbox. This setup action happens once. GitHub templates are initial copies, NOT normal forks; new projects have independent Git history and can evolve independently.

## Step 2A: New repository

```bash
gh repo create YOUR_ORG/my-new-app --private --template YOUR_ORG/ai-council-template --clone
cd my-new-app
./ai-council up
./ai-council login         # interactive sign-in using your three subscriptions
./ai-council ui-background
./ai-council url           # open the returned localhost URL
```

**Important:** The example does not configure a test stack. Set your app's actual checks in `.ai/council/project.json` before running a PR. Customize `infra/ai-council/Dockerfile` and `.ai/council/ci-setup.sh` for your language/toolchain.

## Step 2B: Existing repository

```bash
# From this skeleton's checkout (or point at its script from any location):
python3 tools/adopt.py ~/projects/my-existing-repo             # dry run
python3 tools/adopt.py ~/projects/my-existing-repo --apply     # copy safe paths

cd ~/projects/my-existing-repo
# Review and commit changes to a feature branch. Resolve CONFLICTS manually.
./ai-council up
./ai-council login
./ai-council ui-background
./ai-council url
```

The existing project's source, Git history, branch configuration, `AGENTS.md`, `CLAUDE.md`, `.gitignore`, `.dockerignore`, and existing Dev Container remain intact. The installer appends a clearly marked policy pointer to instruction files and `.gitignore`. It will NOT overwrite a preexisting `.devcontainer/devcontainer.json`; a project with its own Dev Container can still use `./ai-council` independently.

## Updating the skeleton and adopted projects

1. Work on the central `ai-council-template` repo and tag a release (e.g. `v0.1.1`).
2. Check out the new release in the template directory.
3. From the project being updated, run the first update with an explicit source:

   ```bash
   ./ai-council update /path/to/ai-council-template          # preview only
   ./ai-council update /path/to/ai-council-template --apply  # apply + remember source
   ```

   Later updates can use `./ai-council update` and `./ai-council update --apply`. The ignored manifest records the absolute source path and SHA-256 hashes of installed files.
4. An untouched managed file can update, but a customized file triggers `CONFLICT` and is never overwritten. Review and resolve conflicts manually.
5. Review and commit each update as an ordinary PR. No hidden pushes/merges. Run `./ai-council up` separately to rebuild the container; this preserves the persistent provider logins.

Projects created using **Use this template** do not automatically receive new skeleton updates. You can use the same overlay updater from a newer template checkout; it preserves collisions and local customizations. Without an existing manifest, the first overlay may require manual conflict resolution. Direct `python3 /path/to/template/tools/adopt.py /path/to/project --apply` usage remains available.

## Configure tests and GitHub policies

In `.ai/council/project.json`:

```json
{
  "schema": 1,
  "profile": "node",
  "test_command": "npm ci && npm test && npm run build --if-present"
}
```

For Python use your project's own environment and tests, e.g. `python -m pytest -q`; for Go `go test ./...`. Newly adopted projects start with an empty command that deliberately **fails closed**, including on GitHub Actions. This template configures its own Python and static checks. Update `.ai/council/ci-setup.sh` if CI needs extra runtimes or dependencies.

GitHub Settings → Rules → Rulesets: require a PR to `main`, required `quality-gate` CI status, resolved conversations, and disallow force pushes and branch deletion. For solo development, GitHub does not count approving your own PR as a required review; manually inspect and merge passing PRs. With another human reviewer, require that person's approval. Protect changes to CI, Compose permissions, quality checks and `.ai/council/project.json`.

## Agent orchestration

CAO supplies provider-specific execution, parallel tmux terminals, isolated worktrees, live output, and follow-up messages. The thin dashboard visualizes these terminals without becoming another source of truth. CAO is multi-provider, not infinitely extensible through Agent Plugins: new provider drivers require an upstream contribution or a maintained fork. CAO memory, fleet management, learning, and scheduled flows are intentionally disabled.

## OpenSpec with focused CAO execution

The layers have deliberately small roles: GitHub tracks work and approvals, OpenSpec stores requirements and decisions, CAO executes and shows live agent activity, and Docker isolates each repository. The container includes pinned `@fission-ai/openspec` 2.3.0. CAO memory is disabled and the default OpenSpec `core` profile is intentional.

Initialize OpenSpec once in each project after starting the updated container:

```bash
./ai-council shell
cd /workspace
openspec init --tools kimi,codex,claude --scope project
openspec validate --all --strict
```

This generates project-owned skills in `.agents/skills/` and `.claude/skills/` for the three agents. In Kimi, invoke them with `/skill:openspec-*` (for example `/skill:openspec-propose`). Codex uses `$openspec-*`; the OpenSpec 2.3.0 initializer prints `/openspec-*` for Claude. Keep one focused change per branch and review the proposal, specifications, design, and tasks before authorizing implementation.

For a small Post-it wall, a first proposal could be:

```text
/skill:openspec-propose add-postit-wall
Build a small Post-it wall MVP using plain HTML, CSS and JavaScript.
Use localStorage, with no backend or login. Include create, edit, delete,
color selection, mobile layout and focused tests.
```

After approving the planning artifacts, create two independent CAO terminals:

- **Storage:** implement only the approved note-storage tasks and tests; do not edit rendering files.
- **UI:** implement only the approved wall rendering and responsive styling; do not edit storage files.

In the cockpit you should see separate task rows and worktrees, live event streams, and diffs for each task. Open a running task to ask a follow-up question, for example:

```text
Why did you choose localStorage? Stop further UI changes while we decide.
Compare localStorage with IndexedDB for this MVP and explain the trade-off.
```

Make the decision yourself, record it in the change's `design.md`, then continue with an updated instruction. Do not leave significant decisions only in chat history. Validate OpenSpec and project tests again before review and human PR approval.

### Complete workflow visualization

M1 adds a versioned workflow read model at `.ai/council/workflow.json`, validated by `.ai/council/workflow.schema.json` and `tools/council_workflow.py`. It references canonical OpenSpec artifacts, CAO sessions, GitHub issues, exact artifact revisions, handoffs, gate decisions, and quality-check evidence without duplicating their content.

Use the utility from the project root:

```bash
python3 tools/council_workflow.py init --change <focused-change>
python3 tools/council_workflow.py set-stage D1 --status in-progress --owner kimi
python3 tools/council_workflow.py record-gate G1 --artifact docs/product/vision.md --decision approved --approver <human>
python3 tools/council_workflow.py handoff D1 D2 --artifact docs/product/vision.md --reason 'Approved product intent'
python3 tools/council_workflow.py record-check quality-gate --status passed --command 'bash .ai/scripts/quality-gate.sh' --evidence '<result>'
python3 tools/council_workflow.py validate
```

The dashboard renders every manifest stage, handoff, gate, and quality check alongside live CAO terminals. Workflow rendering also works when CAO is unavailable. Validation errors include actionable details; after a successful render, the dashboard labels old nodes as `last valid` rather than presenting them as current.

Gate approval is bound to the current artifact SHA-256; later edits make it stale. Handoffs require an existing artifact and a matching approved content hash. Re-approving an edited artifact also rebinds its existing handoffs to the newly approved hash. Stage transitions are explicit: D1/D2 completion requires G1/G2 approval, and D2 also requires the D1 → D2 handoff. Later stages use G3–G5 as recorded in the utility.

The schema and manifest paths are confined to the project, IDs and dependency graphs are validated, and manifests and approved artifacts are each limited to 1 MiB. The dashboard does not infer approval or serve arbitrary repository files.

Shared templates and role guidance live under `.ai/council/`; generated product, architecture, OpenSpec, and workflow state documents are project-owned and survive template updates.

## Create a local test or project repository

Use the spawner from this template checkout:

```bash
./tools/spawn.sh smoke                         # unique disposable sibling repository
./tools/spawn.sh smoke /path/to/parent         # disposable repository elsewhere
./tools/spawn.sh new /path/to/new-project      # named repository from current files
./tools/spawn.sh adopt /path/to/existing-repo  # preview an existing-repo overlay
./tools/spawn.sh adopt /path/to/existing-repo --apply
```

`smoke` and `new` copy current working files, including uncommitted template changes, but exclude Git history, environment files, credentials, dependencies, caches, and ignored runtime state. They initialize `main` with one local commit and no remotes. `adopt` delegates to the non-destructive overlay installer, preserves existing customizations, and never commits.

No spawner command pushes to GitHub or starts Docker. Each new repository path gets independent Docker resources and an empty credential volume, so run `./ai-council login` inside that environment before using provider workflows.

## Docker / Dev Container operations

```bash
./ai-council up             # build + run this repo's isolated council container
./ai-council login          # interactive login in container
./ai-council shell          # shell in same container
./ai-council ui             # start UI in foreground
./ai-council ui-background  # start UI in background
./ai-council url            # find the random loopback cockpit port
./ai-council logs           # show cockpit log
./ai-council doctor         # compose config and running services
./ai-council down           # stop/remove containers, PRESERVE auth volume
./ai-council destroy        # ask for confirmation before deleting this repo's auth/state volume
```

VS Code users can choose **Dev Containers → Reopen in Container**; on an existing repo with a custom Dev Container, keep its original configuration and use the standalone launcher instead. A Dev Container extension may create a different Compose namespace from the launcher; avoid running both until you intentionally align the configuration.

## Security and usage caveats

- **Cross-repository isolation:** individual project containers, volumes, networks, and limited bind mounts. If one process can access the Docker daemon or host checkout directories outside this config, Docker alone does not remove that host-level access.
- **Not per-model isolation:** Claude/Codex/Kimi in one project can potentially read each other's tokens if given shell access. The next hardening step is per-provider worker containers and an API-key/broker architecture for unattended tasks.
- **Subscription limits and terms:** official CLIs are installed unmodified; sign in directly with each provider's supported flow. Do not copy OAuth tokens into the repository or proxy subscription credentials through your own service. Current plan quotas/policies still apply.
- **Trust boundaries:** the cockpit is accessible only through an ephemeral localhost port. Never expose to the public Internet without proper authentication; don't mount `/var/run/docker.sock` or your personal `$HOME`.
- **Runtime filesystem:** the container root is read-only, with a bounded `nosuid,nodev` tmpfs at `/tmp`. The repository bind mount and per-repository home volume remain writable.
- **Dependency pinning:** the Docker base image is pinned by digest, and AI CLI dependencies are locked with integrity hashes. Review dependency changes and update pins deliberately; npm lifecycle scripts still execute code during image builds.
- **CI isolation:** GitHub Actions never receives your three provider credentials. Keep PR workflows read-only; PR checks alone are not a substitute for a protected branch.

## Validate scaffold

```bash
python3 -m unittest discover -s tests -v
python3 -m json.tool .devcontainer/devcontainer.json >/dev/null
bash -n ai-council .ai/scripts/quality-gate.sh
```

See [docs/BOOTSTRAP.md](docs/BOOTSTRAP.md). Docker builds, locked CLI installation and startup, container user/home checks, build-context exclusion, and cockpit startup pass in this environment; the providers' sign-in systems and an actual GitHub project have not been tested here.

## Official references

- CAO: https://github.com/awslabs/cli-agent-orchestrator
- GitHub template repositories: https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-template-repository
- Codex CLI: https://learn.chatgpt.com/docs/codex/cli
- Claude Code: https://code.claude.com/docs/en/overview
- Kimi Code CLI: https://www.kimi.com/code/docs/en/kimi-code-cli/guides/getting-started
