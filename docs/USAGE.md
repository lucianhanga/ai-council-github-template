# Using AI Council

## Prerequisites

Use macOS, Linux, or a supported WSL environment with Docker Compose and GitHub CLI. Provider subscriptions are authenticated through their official CLIs inside the repository's own container. Do not copy credentials into the repository or agent prompts.

## Create or adopt a project

### New repository

Publish this repository as a GitHub template and enable **Settings → General → Template repository**. From this template checkout, preview the complete request locally, then explicitly apply it:

```bash
./ai-council provision \
  --owner YOUR_USER --name my-new-app \
  --template YOUR_USER/ai-council-template \
  --path /absolute/path/my-new-app \
  --project-title "My New App Development" --private

./ai-council provision \
  --owner YOUR_USER --name my-new-app \
  --template YOUR_USER/ai-council-template \
  --path /absolute/path/my-new-app \
  --project-title "My New App Development" --private --apply
```

Preview performs no GitHub, clone, or provider mutation. Apply uses the host's authenticated `gh` session without reading or copying its token; the account needs the required repository and `project` scopes. M1 supports user-account owners only and rejects organizations. Private-repository rulesets require a supported plan; preflight fails before creation when the account tier cannot enforce them. Use `--public` instead of `--private` when appropriate.

Apply creates the template-derived repository, protected `main` with required `quality-gate`, linked Projects v2 fields, and isolated clone. It writes delivery configuration on a deterministic setup branch and opens a human-reviewed setup PR. Repeat the same request with `--status` for remote read-only status or `--reconcile` to adopt exact partial results; both may write the sanitized local journal, and only `--apply` resumes remote/Git mutations. The secret-free locked journal is `$HOME/.config/ai-council/provisioning/<request-key>.json`. Conflicting resources, ambiguous markers, dirty clones, and saturated journals fail closed, and provisioning never deletes remote resources automatically.

Review and merge the exact setup PR, then run `--status` to record its verified merge commit before starting the new checkout:

```bash
cd /absolute/path/my-new-app
./ai-council up
./ai-council login
```

Generated configuration contains `delivery.authStatus: pending-app` and no credential. Until M2 provides the reviewed GitHub App broker, or a distinct ongoing credential is explicitly approved, host publication and PR operations for that clone are refused. The legacy required-check read in the host job broker is not ruleset-aware; that integration is deferred to M2/M3 and is not evidence that lifecycle automation is enabled. M3 lifecycle automation and M4 delegated merges remain separate changes. Disposable-live provisioning acceptance is not implied by deterministic tests.

### GitHub App credential broker

Preview private App onboarding without contacting GitHub or changing configuration:

```bash
./ai-council github-app preview --repository YOUR_USER/YOUR_REPOSITORY
```

The fixed `github-app` command family covers registration, adoption, installation verification, doctor, activation, rotation, revocation, reinstall, and PAT fallback. Mutating operations require explicit `--apply`; invalid arguments fail before GitHub, provider, key, or configuration access. App activation uses a separate human-reviewed migration PR, and no credential is accepted through the dashboard or provider containers.

After preview, either register the manifest with its returned `--state` and `--apply` (the conversion code is read through a hidden host prompt), or adopt an exact App with `--app-id`, `--app-slug`, and a current-user-owned 0600 `--key-file`. Select only the intended repository in GitHub's installation UI, then run `install --app-id ID --installation-id ID --repository OWNER/NAME --apply`. Use `doctor --repository OWNER/NAME` for sanitized identity, permission, installation, and key-custody verification.

Activate a verified installation through an exact migration branch and human-reviewed PR:

```bash
./ai-council github-app activate --repository YOUR_USER/YOUR_REPOSITORY --path /absolute/path/to/clone --apply
./ai-council github-app activate --repository YOUR_USER/YOUR_REPOSITORY --path /absolute/path/to/clone --status
```

Activation checks the clean clone, exact remote main head, installation, and operation credentials before committing only non-secret `app-ready`/App metadata. It never pushes to protected `main` directly. Repeat `--apply` to reconcile an interrupted migration, and use `--status` after human merge to verify the exact merge commit.

After protected activation, existing delivery `discover`, `check`, and `sync` commands obtain a current repository-scoped `delivery-read` credential from the host broker. PAT scope checks remain unchanged for configurations that have not migrated, and broker failures preserve the last complete snapshot.

Rotation verifies a replacement key before activating it; revoking the old App key remains an explicit operator action where GitHub does not provide a supported API. `revoke` and `reinstall` reconcile the exact installation and never silently adopt a replacement. PAT preview uses a 30-day default and 90-day maximum expiration with manual single-repository selection. PAT acceptance requires positive repository, permission, fine-grained type, and expiry evidence; if the host cannot verify that complete scope, it rejects the credential rather than using a successful request as proof. PAT removal reports when remote revocation still requires an explicit GitHub action.

For a user-account installation, GitHub can omit `organization_projects` from both the installation and installation-token responses even when the App registration requests it. The broker verifies the exact repository-permission ceiling for that account type, but delivery, publication, and activation still fail closed when their required Projects grant is absent. A user-owned Project is therefore not activated through an installation token unless GitHub returns the required grant; choose a separately verified account/Project authentication combination rather than treating the App settings checkbox as sufficient evidence.

### M3 lifecycle foundation

`tools/council_github_lifecycle.py` provides fixed operation validation, publication-journal handoff, repository/item locks, and bounded secret-free lifecycle journals. Its ordered states are `planned` → `publication-verified` → `project-verified` → `run-linked` → `implementation-committed` → `review-approved` → `pushed` → `pr-created` → `awaiting-human-merge` → `complete`. Uncertain, failed, and conflict states require explicit reconciliation; no merge operation is exposed.

`execute_issue_operation` supports subsequent issue close/reopen, comments, labels, and milestone changes after exact publication verification. It uses separate repository-only `issue-read` and `issue-write` credentials, checks exact issue identity and human edits before mutation, and reconciles lost responses without duplicating issues or comments.

The authorized GitHub App user-token spike verified the expected user and eight-hour expiry but returned `FORBIDDEN` for the disposable user-owned Project, so that interactive App path is unsupported. The operator explicitly selected option 2: separate classic PATs for user-owned Project operations with exactly `read:project` or `project` scope and no `repo` scope. These credentials never authorize repository operations and are not exact-Project narrowing.

Use `./ai-council github-app project-pat-preview --repository OWNER/NAME --path /absolute/clone --role project-read|project-write` to preview creation. `project-pat-accept` takes the same options plus `--expires-at` and `--apply`, reads the classic PAT through a hidden prompt, verifies exact OAuth scope and Project identity, and stores separate 0600 read/write files. `project-pat-revoke` removes only local files; remote revocation remains an explicit GitHub action. Expiration defaults to 30 days and is capped at 90 days; GitHub does not expose that expiration through its API, so it is operator-recorded rather than API-verified.

`execute_project_operation` supports idempotent Project membership, status/iteration/priority/estimate fields, and native dependencies with exact item and option identity. Activation uses these Project-PAT prechecks when present while PR operations continue through the App. Project-only collection cannot read private-repository content; do not broaden the PAT with `repo` scope to work around that boundary.

`link_implementation_run` records a clean implementer baseline and exact branch. `commit_implementation` records changed paths and commit/tree hashes and rejects unrelated pre-existing or symlinked content. `push_implementation` requires exact independent review and pushes only the derived task branch with command-scoped credentials, no persistent helper, and no protected-main or force-push. Review fixes replace the accepted implementation and require fresh approval. `create_or_reconcile_pr` recovers a single exact PR without duplicates, `pr_status` verifies the exact merge commit, and `merge_implementation` always refuses delegated merge.

The login command opens a container shell. Authenticate with the tools you use:

```text
claude        # then /login inside Claude Code
codex login
kimi          # then /login inside Kimi Code
gh auth login # optional; avoid unnecessary write scopes
```

Exit each tool after authentication and retain the container shell. Provider credentials persist in this repository's home volume. The dashboard generates an independent random action token at startup; it never exposes CAO's bearer token to the browser. Neither token should be printed or logged.

### Existing repository

Preview first, then apply:

```bash
python3 /path/to/template/tools/adopt.py /path/to/project
python3 /path/to/template/tools/adopt.py /path/to/project --apply
cd /path/to/project
```

Review `CONFLICT` output and commit the overlay on a feature branch. Existing application code, project configuration, instruction files, and custom Dev Containers are preserved. Configure the project's actual test command in `.ai/council/project.json` before relying on CI; a new adoption deliberately fails closed until configured.

## Start and open the dashboard

```bash
./ai-council up
./ai-council ui-background
./ai-council url
```

Open the returned `http://127.0.0.1:<port>` URL. `ui` runs in the foreground; `ui-background` returns to the terminal. Cold CAO startup can take time. If a URL stops working, retrieve a fresh URL before debugging. Advanced operators may start the dashboard through either `python3 -m tools.council_dashboard` or `python3 tools/council_dashboard.py` with the same environment contract; both forms resolve imports identically and refuse missing credentials before opening a server.

GitHub project, issue, parent, dependency, and attention links open in a new tab with `noopener noreferrer`; the dashboard's own Workflow/Plan/Progress/History/Backlog/Agents/Review/Statistics navigation stays in the current tab.

Useful operations:

```bash
./ai-council shell          # container shell
./ai-council logs           # recent CAO/dashboard logs
./ai-council doctor         # Compose validation and service state
./ai-council down           # stop/remove containers; preserve auth volume
./ai-council destroy        # explicit confirmed deletion of auth/state volume
```

The dashboard currently visualizes workflow stages, handoffs, gates, quality checks, and CAO terminals. Removed workflow entries are pruned without disturbing surviving expanded/focused nodes. Progress and Backlog polling updates polite status text only when it actually changes, avoiding repeated unchanged screen-reader announcements while preserving fresh errors/recovery. There is no dashboard agent-launch form.

Before a follow-up, choose **Ask**, **Guide**, or **Answer a verified provider prompt**. The dashboard re-checks the exact terminal session incarnation and current status generation before sending. Processing, stale, unknown, and unsupported states are not forwarded. Answer requires native `waiting_user_answer` evidence on Claude Code or Codex; Kimi currently has no verified native answer state.

An accepted CAO response means **accepted, not yet observed**, not that the agent read or complied. CAO's nonnegative integer dispatch boundary `0` is valid. Failed prechecks/refusals preserve the draft. If a terminal ID is reused for a replacement run, an old draft is refused rather than rebound; copy it and reload before deliberately working with the new run. Network, unknown upstream, and 5xx outcomes are uncertain: reconcile the run before explicitly retrying. The dashboard never auto-retries a follow-up. The CAO privacy wrapper redacts follow-up message text and credential query values from request logs, and controlled runtime logs are restricted to 0600. Avoid putting secrets in prompts regardless of redaction.

The form distinguishes these states:

- **Draft not sent:** text is local and unsubmitted.
- **Submitting after exact-run checks:** current identity and delivery are in progress.
- **Refused:** provider/state/identity validation rejected the action; nothing was sent and the draft remains.
- **Accepted by CAO; response not yet observed:** a valid dispatch boundary exists, but no response generation has advanced.
- **Response observed:** the exact run's output generation advanced beyond that boundary; this is not a claim of semantic compliance.
- **Delivery uncertain:** the upstream result is unknown; reconcile before any deliberate retry.

These states are transient browser state, not durable run history. Run records and controlled logs never store the follow-up text.

## Link an exact agent run

From the running project's container, inspect the current terminal identity before linking it:

```bash
./ai-council shell
cd /workspace
python3 tools/council_runs.py show --terminal <terminal-id>
```

The `show` output contains only terminal ID, session name, incarnation, provider/model, and worktree—no token, follow-up text, or output. Use the displayed incarnation in the exact link:

```bash
python3 tools/council_runs.py link \
  --terminal <terminal-id> \
  --incarnation <current-incarnation> \
  --issue owner/name#42 \
  --change add-safe-agent-workspaces \
  --role implementer
```

Roles are `discovery`, `architect`, `planner`, `reviewer`, or `implementer`; never infer them from the provider. The utility reads the current CAO terminal through loopback and refuses stale incarnations, cross-repository worktrees, invalid references, and symlinked runtime paths. Repeating the same link preserves `firstSeenAt` and updates `lastSeenAt`.

Each exact run is stored as `.ai/council/runtime/runs/<sha256-session-incarnation>.json` with schema `1`, repository, issue/change, terminal/session/incarnation, role, provider/model, worktree, and first/last-seen timestamps. Records contain no prompt, follow-up, output, credentials, or approval state. They are project-owned runtime observations, not proof of completion. Later M5 automation may write this same record after its own validation gates.

## Build and approve a local dependency plan

Open **Plan** in the dashboard. This is a persistent local preview, not a GitHub mirror or publication control.

1. In **Milestones**, enter a stable key such as `RELEASE-001`, title, optional calendar due date, and description. Select **Create milestone**. Edit or confirm-delete its card; an assigned milestone cannot be deleted.
2. In **Create work item**, enter a stable key such as `DOC-001`, a title, kind (`epic`, `feature`, or `task`), priority, optional parent, comma-separated blocking keys, optional milestone, and description/acceptance criteria. Select **Create item**.
3. Edit any card and save it. Parent, dependency, and milestone references must exist; self-links, duplicates, missing keys, invalid dates, and cycles are refused without changing the stored plan.
4. If another tab changes the plan, your dirty item or milestone card retains its draft and reports the conflict. Select **Reset draft** only when you deliberately want the latest server values. Failed saves never clear your input. Newer edits made while a save/create response is pending are also preserved. If a record is deleted elsewhere, its dirty card remains visible until you explicitly reset it.
5. Enter a human name and select **Approve current revision**. Approval binds the exact item-and-milestone content revision. Any later create/edit/delete leaves the old approval visible as stale. Pre-milestone plans load without release assignments and require reapproval of their normalized revision before publication.
6. Select **Preview publication** to see milestone operations, dependency-ordered issue creation with assignments, then parent and blocked-by operations. Preview works without approval and always reports `Publication: not-attempted`.

Plans persist as `.ai/council/runtime/planning.json` with locked atomic writes and 0700/0600 permissions. Workflow remains the default view, and plan polling preserves dirty forms and other views during failures. Planning and preview use no GitHub credential; approved host publication is described below.

## Run the M4 document walking skeleton

The reusable example in `examples/document_manager/` is a local-only personal document product with upload, metadata listing, exact download, and restart persistence. From the repository root:

```bash
python3 examples/document_manager/app.py --data-dir /tmp/my-documents --port 8000
```

Open `http://127.0.0.1:8000`, choose a nonempty file up to 5 MiB, and select **Upload**. Use the item's **Download** link to retrieve the exact bytes. Restart with the same data directory to retain the library. The native UI supports keyboard and mobile use; failed uploads leave existing documents available.

For the non-root Docker version with a persistent named volume:

```bash
docker build -t council-document-manager examples/document_manager
docker volume create council-document-data
docker run -d --name council-documents -p 127.0.0.1:8000:8000 \
  -v council-document-data:/data council-document-manager
```

Open the same URL and use `docker restart council-documents` to verify persistence. See `examples/document_manager/README.md` for cleanup. This example has no accounts or remote sharing; do not expose it to a network without a separate security design.

## Review delivery history

Every successful host `sync` also captures an idempotent local observation. Capture an existing complete snapshot explicitly with:

```bash
python3 tools/council_history.py capture
```

Open **History** to select an iteration and switch between Burndown and Burn-up. The SVG chart has a text description, and the table shows the same total/done/remaining counts. Scope additions/removals, completions, reopenings, iteration changes, and estimate corrections appear below. Throughput counts unique observed completions; velocity is provisional and uses only the frozen history cutoff. Missing baselines and time gaps are labeled, not filled with zero.

History retains no issue titles, links, prompts, transcripts, or credentials. Points remain unavailable unless an estimate field is explicitly configured and every included item has numeric coverage. Capture stops at 500 records rather than deleting automatically. Records older than 90 days are identified as expired, but deletion is always explicit:

```bash
python3 tools/council_history.py purge --before 2026-01-01T00:00:00Z
```

Use a real UTC cutoff you intend; failed sync and dashboard reads never purge. History is observational, not GitHub authority. There is no scheduler or automatic backfill.

## Inspect exact-run statistics

Open **Statistics** for current/past exact-run counts, providers, explicit roles, health, duration coverage, and observed processing parallelism. No role is inferred from a provider, and reused terminal identities remain past when their incarnation differs.

Durations use first/last-seen timestamps. Active runs are right-censored at the displayed cutoff; observed and completed averages are labeled separately. Parallelism uses explicit samples only. To capture the current exact CAO state from inside the repository container:

```bash
./ai-council shell
python3 tools/council_statistics.py capture
exit
```

Samples retain only run IDs, health status, repository, and timestamp. Repeated identical capture is idempotent. There is no scheduler; intervals over 300 seconds are gaps and excluded from the covered denominator. Zero processing is shown only when actually observed. CAO outage, missing history, PR/CI outcomes, and provider usage/cost remain unavailable or unknown without verified evidence.

Statistics reads use CAO loopback and project-owned records without GitHub writes or runtime mutation. All metrics have textual labels, and parallelism SVG has an equivalent table.

## Bootstrap a product automatically

Use one resumable command for discovery, architecture, independent Claude/Codex review, and Kimi synthesis:

```bash
./ai-council bootstrap run \
  --name "Post-it Wall" \
  --description "A small local browser wall for creating, moving, recoloring, and deleting short notes"
./ai-council bootstrap status
```

New runs from `main` use an isolated task branch/worktree. The primary Workflow dashboard follows that active worktree and shows stage, review, session, approval, and bounded diagnostics. Kimi writes bounded artifacts; reviewers return structured findings. Claude and Codex run concurrently, and valid evidence is retained if the other provider fails.

The **Current work** panel is the starting point for recovery. It names the product, current stage, and plain-language state; shows a compact Discovery → Architecture → Independent review → Human approval → Planning summary; and keeps the exact diagnostic in a selectable, wrapped block. Only the actual stage is marked current or needs attention—future stages remain pending. Known failures include a safe explanation and recommended action. Unknown failures retain their diagnostic with generic inspection guidance rather than an invented cause. **Resume bootstrap** checks exact provider evidence without intentionally duplicating a prompt; **Reconcile missing session** remains limited to the guards below. When review is complete, **Open architecture review** and **Approve architecture and generate plan** preserve the human approval gate.

After synthesis, review the findings and approve the exact architecture and, for a new bootstrap, explicitly approve the vision:

```bash
./ai-council bootstrap approve \
  --review <review-id> \
  --approver <your-name> \
  --rationale "Reviewed the synthesis and accept this exact architecture" \
  --approve-vision
```

Approval unlocks one automatic planning pass that strictly validates generated OpenSpec artifacts and creates an editable local backlog. It does **not** approve the plan or publish GitHub objects. Use `./ai-council bootstrap resume` after provider/process failure; exact sessions and completed stages are reused. Provider logins must remain valid, and no bootstrap command auto-approves provider tools beyond CAO's own launch confirmation, commits on protected main, merges, or enables unrestricted access.

If failed or uncertain discovery has a recorded provider session that has disappeared and `docs/product/vision.md` does not exist, use the dashboard **Reconcile missing session** action or `./ai-council bootstrap resume --reconcile` after the previous runner has ended. Discovery reconciliation proves through CAO's structured active-session list that both the recorded session and replacement session are absent, persists one unique replacement before launch, and refuses to launch when a vision artifact already exists or either session is active. An uncertain replacement launch retains that exact session for ordinary resume; output from the vanished session is never adopted.

If a failed or uncertain synthesis's provider session has disappeared, ordinary resume cannot safely recover a stale `processing` record. After the previous command has ended, use `./ai-council bootstrap resume --reconcile`. Reconciliation verifies through CAO's structured active-session list that the recorded session is absent, refuses if it is active or cannot be proven absent, and refuses to attribute existing synthesis output to a new run. It persists one fresh session identity before launch, so ordinary `resume` reconciles that replacement after an uncertain launch. If CAO reports the replacement completed before its file becomes visible, wait for the agent to finish rather than resending. After the resulting no-valid-JSON failure, ordinary `resume` can record the late output only when the exact completed replacement terminal still matches; it does not send another prompt. Completed artifacts, reviews, and historical run records are preserved, and successful recovery still pauses for human architecture approval. The same late-write recovery applies to a vision, architecture, synthesis, or planning artifact that appears after a failed read: bootstrap records the original terminal and incarnation before polling, and resume adopts an unrecorded artifact only after the exact completed/idle provider, original terminal/session/incarnation, confined working directory, and stable regular bounded content match. Planning and synthesis also reuse an already recorded exact artifact hash rather than messaging the provider again. Legacy states without that original identity fail closed. Missing, changed, oversized, symlinked, or unverifiable artifacts fail closed without another provider request; an existing hash is never replaced by late content.

Claude and Codex reviewer findings are accepted only from their original turn's bounded, review-specific JSON artifact. Terminal text, including plausible JSON with ANSI styling, wrapping, mixed output, or truncation, is never a findings fallback. Missing or malformed native evidence leaves that reviewer incomplete and does not retry the review automatically. Historical terminal-only runs that cannot supply exact native evidence fail closed on resume; preserve their records and use the existing explicit new-round/human-resolution workflow rather than resending the old review.

Bootstrap launches both reviewers with explicit read/search, `fs_write`, and CAO MCP grants so they can create that native artifact inside their isolated review worktrees. They receive neither `execute_bash` nor `--yolo`. An older read-only reviewer session cannot gain this grant retroactively; preserve its evidence and use a fresh, correctly configured reviewer rather than converting terminal text into findings.

## Drive the lifecycle from the dashboard

The Workflow **Lifecycle actions** section starts, resumes, reconciles, and approves bootstrap work through background jobs rather than long HTTP requests. Submissions use an idempotency key, so repeated requests do not duplicate a provider run. The newest job is prominent under **Current attempt**; up to four earlier jobs remain under the collapsed **Recent attempts** disclosure so old failures do not compete with current work. Every retained job shows accepted, running, waiting-approval, completed, failed, or uncertain state without prompts, credentials, or raw transcripts. Its native **Event history** disclosure contains bounded chronological submission, transition, restart, recovery, and terminal-state timestamps plus allowlisted public evidence references when available; older jobs show a normalized observed event without being rewritten during reads. Polling preserves open disclosures and keyboard focus. A malformed job record is reported separately without hiding valid jobs, while lifecycle mutations remain refused until the store is reconciled. If combined histories approach the aggregate store limit, the next write deterministically prunes oldest events across jobs while preserving every job's latest event and the ability to record recovery and terminal transitions.

The Plan view supports eligible implementation, independent review, approved plan publication, PR creation, and PR merge. Review stays disabled until the server finds an exact implementer run for the selected issue and change. Publication requires the exact approved plan revision and executes in the active bootstrap worktree while job progress remains visible in the primary dashboard. PR actions require the exact implementation run ID; the server derives and validates its branch, base, and head SHA. Host operations return accepted job identities immediately; completed PR creation populates the exact number/head SHA only when the operator has not made a newer edit. Merge additionally requires an open intended PR, freshly polled green required checks, and explicit human confirmation. Ineligible, duplicate, stale, or uncertain actions are refused without clearing drafts. Recovery reuses the original job identity and idempotency key, never a changed payload. Provider availability remains an external gate for real implementation and review launches.

`./ai-council ui` and `./ai-council ui-background` start separate CAO and dashboard services plus a host-only job broker. The dashboard has its own home volume and no provider processes or provider login volume. The broker listens only on host loopback with a per-repository owner-only token and host-only discovery metadata; its capability is forwarded only to the dashboard service. GitHub read/write credentials stay on the host and are never returned to browser code or mounted into either container. The broker stops on `down`/`destroy`; runtime state and provider login volumes are otherwise preserved. Provider login, template update, terminal/session deletion, and repository destruction still require CLI operations.

### Observe live agent activity

Open **Activity** from the navigation or an agent's **Open live activity** link. Each native agent disclosure shows exact terminal/session/incarnation, worktree, current provider status, and incremental text chunks from CAO's append-only log. ANSI/VT control sequences are cleaned for plain-text readability, including carriage returns and backspaces; this is not a complete terminal emulator. **Pause live output** stops reads while preserving cached chunks; **Resume live output** catches up from the saved byte offset. **Follow latest output** scrolls only while enabled and yields when you scroll away. Hidden or unexpanded terminals are not polled. Output is revalidated against the exact current identity after every range response before it is decoded. Missing, deleted, or truncated logs preserve cached chunks with an explicit historical/incomplete error. At most 20 recently used identities and one million total characters are retained; the oldest activity is evicted at those global limits.

Lifecycle jobs in **Workflow** expose bounded **Event history** for submission, transitions, restart/recovery, failure, and completion. Workflow follow-up communication distinguishes accepted, observed, uncertain, and refused states without storing message bodies. Activity links to Workflow for this evidence instead of duplicating or claiming to host it. Output chunks are provider text, **not token counts or a guaranteed complete transcript**. Replaced or unavailable terminals never append bytes into another incarnation; cached text is labeled historical/incomplete, and the dashboard does not invent token usage or cost metrics. Provider login and saved folder-trust prompts remain human security decisions; Activity exposes their waiting state without approving them.

## Select and launch approved work

After a complete fresh host `sync`, an exact human-approved plan, and successful publication, use:

```bash
./ai-council next
./ai-council implement owner/repository#42
./ai-council review owner/repository#42
```

`next` is read-only: it selects the lowest-numbered open, unblocked, unscheduled leaf mapped by the complete current publication journal. Implementation creates a task-specific branch/worktree and launches Kimi through the existing CAO container. Review requires the exact implementation run and creates a distinct Codex worktree at the implementation revision. If multiple active OpenSpec changes exist, pass `--change <name>` explicitly.

The launcher writes the existing CR2 record only after matching the terminal, session, incarnation, provider, role, and worktree. Repeating a command with that exact record returns `already-launched` without another terminal. Dirty worktrees are preserved and refuse new launch. A provider/process failure never reports success; if terminal creation may have occurred, reconcile the known session without another provider call:

```bash
./ai-council implement owner/repository#42 --session council-m5-42-implementer-<id> --reconcile
```

No command auto-approves provider tools, commits, creates a PR, merges, or writes GitHub. Provider availability is required for a real launch; a prepared worktree remains available after failure.

## Publish an approved plan from the host

The Plan preview remains read-only. After entering a human approver and approving the current revision, copy the shown command or run:

```bash
python3 tools/council_publish.py                         # preview only; no credentials/network
python3 tools/council_publish.py --apply --revision <approved-revision>
```

Apply requires the repository configured in `.ai/council/project.json` (or an explicit `--repository owner/name`), the existing read token, and a **separate write token**. Provision a fine-grained token restricted to the target repository with Issues read/write and any optional Project write permission required by your configuration. Store it outside the repository as an owner-only 0600 file:

```text
~/.config/ai-council/github-write-token
```

Or set `AI_COUNCIL_GITHUB_WRITE_TOKEN_FILE` to its path. Never use the existing read-token file as the write credential, put either token in the browser, or paste tokens into the plan. The publisher checks that paths and values are distinct. Do not create a token with broader organization or repository access than the intended target.

Publication reconciles all existing repository milestones and issues using hidden stable-key markers. Exact open matches support retries; edited, closed, ambiguous, or unreadable matches stop as conflicts rather than being overwritten. A later approved revision archives the previous journal and can update a record only while its remote content and assignment still match the previously accepted identity. Milestones are created or safely updated first, including optional due dates. Issues receive the reconciled integer milestone number and are created in dependency order, followed by native parent/sub-issue and blocked-by relationships and optional configured project insertion. Removing a local milestone never deletes or closes the remote milestone.

`.ai/council/runtime/publication.json` uses schema 2 to record only repository, revision, milestone/issue identities and assignments, completed operations, and status. Schema-1 history is accepted with empty milestone data. An uncertain response requires rereading/reconciliation before retrying. No automatic retry or remote rollback occurs. Remote content is checked immediately before an approved update, but GitHub issue/milestone PATCH has no documented atomic compare-and-swap; a concurrent human edit can still race the write and must be reviewed after publication. Live publication still requires the separately provisioned write credential; fake-transport tests are not live-write evidence.

## Start an independent architecture review

Create or update the project-owned blueprint, then bind a review to its exact content hash:

```bash
python3 tools/council_review.py start --artifact docs/architecture/blueprint.md
```

The command prints a review ID. Repeating `start` for unchanged content returns that review without modifying it. Changed content receives a new review ID and preserves the earlier evidence. Use `--retry` only after both reviewers reach `complete`, `failed`, or `unavailable`; an exact revision has at most two rounds.

Link each provider's exact CAO run with `--role reviewer` as described above. Reviewers must use separate repository-confined worktrees. Assign those runs explicitly:

```bash
python3 tools/council_review.py assign --review <review-id> --provider claude_code --run <claude-run-id>
python3 tools/council_review.py assign --review <review-id> --provider codex --run <codex-run-id>
```

Each reviewer returns a project-confined JSON file containing only a status and structured findings:

```json
{
  "status": "complete",
  "findings": [
    {
      "id": "storage-boundary",
      "severity": "high",
      "evidence": "The blueprint does not define ownership of persisted state.",
      "location": "docs/architecture/blueprint.md:12"
    }
  ]
}
```

Record the result without launching an agent or contacting GitHub:

```bash
python3 tools/council_review.py record --review <review-id> --provider claude_code --findings .ai/council/runtime/review-input/claude.json
python3 tools/council_review.py record --review <review-id> --provider codex --findings .ai/council/runtime/review-input/codex.json
```

Statuses are `complete`, `failed`, and `unavailable`; the latter two require an empty findings list. Finding IDs are unique per reviewer, severities are `critical`, `high`, `medium`, `low`, or `info`, and locations must identify the exact reviewed artifact. Raw prompts, transcripts, output, and unknown JSON fields are rejected. Invalid, stale, or partial input leaves the previous review bytes untouched.

Reviews are project-owned files under `.ai/council/runtime/reviews/` with 0700 directories and 0600 files. Exact run links provide provenance, not approval. Provider failure sets an incomplete synthesis and requires human escalation; no CLI command publishes or merges work.

After both reviewers complete, link the distinct Kimi run with `--role reviewer` and give Kimi both structured findings files. Its project-confined synthesis JSON names every reviewer finding exactly once:

```json
{
  "status": "complete",
  "agreement": [],
  "disagreement": [
    {
      "summary": "Reviewers disagree about storage ownership.",
      "references": [
        {"provider": "claude_code", "findingId": "storage-boundary"},
        {"provider": "codex", "findingId": "state-owner"}
      ]
    }
  ],
  "unresolved": []
}
```

Record synthesis and, when needed, the explicit human decision:

```bash
python3 tools/council_review.py synthesize --review <review-id> --run <kimi-run-id> --findings .ai/council/runtime/review-input/kimi.json
python3 tools/council_review.py resolve --review <review-id> --decision changes-required --approver <human> --rationale '<decision rationale>'
```

Synthesis statuses are `complete`, `failed`, and `unavailable`. A complete synthesis must preserve every finding exactly once across its three groups; each disagreement must reference both reviewers. Missing/stale/failed reviewers block synthesis. Each round accepts one terminal synthesis; use an allowed second round instead of replacing it. Kimi failure or material disagreement requires escalation. Resolution requires the current artifact and records a named human, rationale, decision, and timestamp once without changing reviewer evidence. Provider-name aliases are refused as human approvers; this is a labeling guard, not authenticated identity.

Open **Review** in the dashboard to inspect current and historical/stale revisions, per-provider status, structured findings, synthesis, escalation, and human resolution. Collapsed cards summarize reviewer completion, finding counts, synthesis, and human resolution. Expand a card and then **Read reviewed artifact** to inspect the exact architecture text on demand. `GET /api/reviews` is bounded and read-only and does not embed artifact content. `GET /api/review-artifact?review=<review-id>` accepts exactly one review ID and returns only a confined regular UTF-8 file up to 1 MiB whose current SHA-256 hash matches the reviewed hash. Unknown, stale, non-regular, out-of-project, invalid, or oversize artifacts fail without returning content. Neither route contacts CAO/GitHub or grants approval. Review polling failures leave Workflow, Agents, Progress, and Backlog available. Provider evidence, diagnostics, and artifact contents are rendered as text, never arbitrary HTML or links. When bootstrap is waiting for architecture approval, Workflow shows an **Open architecture review** link. Unchanged review polling preserves disclosure state, keyboard focus, text selection, and loaded artifact content; changed evidence refreshes the affected card.

## Initialize OpenSpec

Run once in each project after starting its container:

```bash
./ai-council shell
cd /workspace
openspec init --tools kimi,codex,claude --scope project
openspec validate --all --strict
```

Keep one focused change per feature branch. Review the proposal, specifications, design, and tasks before authorizing implementation. Kimi uses `/skill:openspec-*`, Codex uses `$openspec-*`, and the installed initializer prints the corresponding Claude commands.

## Run manual inception

Reusable guidance is under `.ai/council/roles/`, `.ai/council/workflows/`, and `.ai/council/templates/`. Generated product and architecture documents belong to the project, not the template.

Initialize and update the workflow read model from the project root:

```bash
python3 tools/council_workflow.py init --change <focused-change>
python3 tools/council_workflow.py set-stage D0 --status in-progress
python3 tools/council_workflow.py set-stage D0 --status done
python3 tools/council_workflow.py set-stage D1 --status in-progress --owner kimi
python3 tools/council_workflow.py record-gate G1 --artifact docs/product/vision.md --decision approved --approver <human>
python3 tools/council_workflow.py handoff D1 D2 --artifact docs/product/vision.md --reason 'Approved product intent'
python3 tools/council_workflow.py set-stage D1 --status done
python3 tools/council_workflow.py record-check quality-gate --status passed --command 'bash .ai/scripts/quality-gate.sh' --evidence '<observed-result>'
python3 tools/council_workflow.py validate
```

Record only real decisions and observed evidence. `init --change` stores the exact OpenSpec change in project metadata. Editing an approved artifact invalidates its approval; dependent transitions fail closed. Re-approval binds the artifact and its existing handoffs to the new exact content hash. The dashboard shows validation details and labels previous nodes as `last valid` after an error.

Optional values remain unchanged when their flags are omitted. Deliberately clear them with explicit empty values, for example `--owner ""`, `--session ""`, `--command ""`, or `--evidence ""`; use `--artifacts` with no values to clear a stage's artifact list. The existing status and whole-manifest validation still applies.

## Create a disposable project

From the template checkout:

```bash
./tools/spawn.sh smoke
./tools/spawn.sh smoke /path/to/parent
./tools/spawn.sh new /path/to/new-project
./tools/spawn.sh adopt /path/to/existing-repo --apply
```

`smoke` and `new` copy current working files without Git history, credentials, dependencies, caches, or ignored runtime state. They create a local commit and no remote. Each new repository has an empty credential volume; log in separately.

## Apply template updates

From the project being updated:

```bash
./ai-council update /path/to/newer-template          # first explicit preview
./ai-council update /path/to/newer-template --apply  # apply and remember source
./ai-council update                                  # later preview
./ai-council update --apply                          # later apply
./ai-council up                                      # rebuild when needed
```

An untouched managed file can update. A customized managed file produces `CONFLICT` and is preserved. Review and commit updates as an ordinary PR. Provider logins normally survive `up`, `down`, and updates; reauthentication is needed after provider expiry/rejection or explicit volume deletion.

## Validate a project

Use the actual project's configured command. For this template:

```bash
bash .ai/scripts/quality-gate.sh
openspec validate --all --strict
python3 -m unittest tests.test_e2e_acceptance -v
```

The focused E2E scenario spawns a disposable repository and tests real APIs/Chrome across updater and restart, retention, native publication preview, accessibility, and human-gate preservation. It requires rsync, Node.js, and Chrome to avoid skips. CAO and GitHub snapshots are local fixtures: this is not live-provider or GitHub-write success and uses no credentials. Run the existing document-manager Docker acceptance separately with `RUN_DOCUMENT_MANAGER_DOCKER=1`.

For a different stack, configure its own test/build command and CI setup. Do not weaken checks to obtain a green result.

## Security and troubleshooting

- Keep the dashboard on loopback; do not expose it publicly without a separately reviewed authentication design.
- Never mount the host home, Docker socket, another repository, or credential store into the agent container.
- Agents within one repository share its provider credentials and must be trusted.
- Preserve dirty worktrees and untracked files. Do not use CAO terminal/session deletion as cleanup.
- Treat issue text, agent output, links, and runtime history as untrusted or observational data.
- Delivery `config-invalid` means the project JSON or `delivery` value is malformed or invalid; fix local configuration before syncing. Runtime snapshot/attempt failures remain generic `error`. GitHub 403 responses with `Retry-After`, primary quota exhaustion, and HTTP 429 are `rate-limited`; retain the retry hint and run a later explicit sync rather than retrying automatically.
- Use `doctor`, recent logs, and the actual terminal error to distinguish provider authentication, concurrency, application tests, and proxy defects. Do not restart or reinstall blindly.

See [Architecture](ARCHITECTURE.md), [Development](DEVELOPMENT.md), [Current implementation](CURRENT_IMPLEMENTATION.md), and [Next steps](NEXT_STEPS.md).
