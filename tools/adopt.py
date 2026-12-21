#!/usr/bin/env python3
"""Non-destructive installer/updater for EXISTING Git repos.

Usage: python3 tools/adopt.py /path/to/repo [--apply]
Dry-run is default. Existing application code and custom configs are never overwritten.
Only paths in MANAGED below are copied from the template. Obsolete files in
REMOVED_MANAGED are deleted only when their hashes match the previous manifest.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

SRC = Path(__file__).resolve().parents[1]
MANAGED = (
    'ai-council',
    '.dockerignore',
    'infra/ai-council/Dockerfile',
    'infra/ai-council/cli-packages/package.json',
    'infra/ai-council/cli-packages/package-lock.json',
    'infra/ai-council/compose.yaml',
    'infra/ai-council/cao-requirements.txt',
    '.devcontainer/devcontainer.json',
    '.ai/council/POLICY.md',
    '.ai/council/workflow.schema.json',
    '.ai/council/roles/discovery.md',
    '.ai/council/roles/architect.md',
    '.ai/council/roles/reviewer.md',
    '.ai/council/roles/planner.md',
    '.ai/council/workflows/inception.md',
    '.ai/council/workflows/architecture-review.md',
    '.ai/council/templates/product/vision.md',
    '.ai/council/templates/product/story-map.md',
    '.ai/council/templates/architecture/blueprint.md',
    '.ai/council/templates/architecture/quality-attributes.md',
    '.ai/council/templates/architecture/risks.md',
    '.ai/council/templates/architecture/decision.md',
    '.ai/council/ci-setup.sh',
    '.ai/scripts/quality-gate.sh',
    '.github/workflows/ai-council-quality.yml',
    '.claude/agents/council-reviewer.md',
    '.codex/agents/council-reviewer.toml',
    '.kimi-code/agents/council-reviewer.md',
    'tools/sync_skills.py',
    'tools/adopt.py',
    'tools/__init__.py',
    'tools/council_dashboard.py',
    'tools/council_workflow.py',
    'tools/council_github.py',
    'tools/council_delivery.py',
    'tools/council_runs.py',
    'tools/council_review.py',
    'tools/council_planning.py',
    'tools/council_publish.py',
    'tools/council_history.py',
    'tools/council_statistics.py',
    'tools/council_lifecycle.py',
    'tools/council_jobs.py',
    'tools/council_host_jobs.py',
    'tools/council_project_credentials.py',
    'tools/council_automation.py',
    'tools/council_bootstrap.py',
    'tools/council_provision.py',
    'tools/council_github_app.py',
    'tools/cao_private_server.py',
    'tools/start_council.sh',
    'tools/dashboard/index.html',
    'tools/dashboard/style.css',
    'tools/dashboard/app.js',
    'tools/dashboard/delivery.js',
    'tools/dashboard/orientation.js',
    'tools/dashboard/agents.js',
    'tools/dashboard/review.js',
    'tools/dashboard/planning.js',
    'tools/dashboard/history.js',
    'tools/dashboard/statistics.js',
    'tools/dashboard/lifecycle.js',
    'tools/dashboard/activity.js',
    'docs/BOOTSTRAP.md',
    'tests/test_dashboard.py',
    'tests/test_adopt.py',
    'tests/test_delivery.py',
    'tests/test_github.py',
    'tests/test_runs.py',
    'tests/test_council_review.py',
    'tests/test_planning.py',
    'tests/test_publish.py',
    'tests/test_history.py',
    'tests/test_statistics.py',
    'tests/test_automation.py',
    'tests/test_bootstrap.py',
    'tests/test_provision.py',
    'tests/test_github_app.py',
    'tests/test_browser_regressions.py',
    'tests/browser_regressions.mjs',
    'tests/browser_cdp.mjs',
    'tests/browser_polling_regression.mjs',
    'tests/browser_orientation.mjs',
    'tests/browser_initial_bootstrap_failure.mjs',
    'tests/fixtures/github/valid.json',
    'tests/fixtures/github/no-iteration.json',
    'tests/fixtures/github/mixed-repository.json',
    'tests/fixtures/github/ineligible-items.json',
    'tests/fixtures/github/page-1.json',
    'tests/fixtures/github/page-2.json',
    'tests/fixtures/github/partial-error.json',
    '.agents/skills/implementation/SKILL.md',
    '.agents/skills/architecture-review/SKILL.md',
    '.agents/skills/adversarial-review/SKILL.md',
    '.claude/skills/implementation/SKILL.md',
    '.claude/skills/architecture-review/SKILL.md',
    '.claude/skills/adversarial-review/SKILL.md',
    '.ai/skills/implementation/SKILL.md',
    '.ai/skills/architecture-review/SKILL.md',
    '.ai/skills/adversarial-review/SKILL.md',
)
REMOVED_MANAGED = (
    '.ai/cezar/config.json',
    '.ai/cezar/workflows/build-cross-review.yaml',
    '.ai/cezar/workflows/architecture-council.yaml',
    '.ai/cezar/workflows/kimi-fast.yaml',
    '.ai/cezar/workflows/three-model-council.yaml',
)
LEGACY_MANAGED_HASHES = {
    'tools/dashboard/lifecycle.js': {'5548ab8bcaf05be39b842a1b90e17e4bac68341d8799dbb9b8358fa4108aeea9'},
    'tools/dashboard/activity.js': {'14c89915d92bb01c68dd5b8974dc7150ef77253be1082c52c583eac6f1c7191f'},
}
MANIFEST = '.ai/council/template-manifest.json'
MARKERS = {
    'AGENTS.md': ('<!-- AI-COUNCIL-START -->', '<!-- AI-COUNCIL-END -->',
                  'This repository uses the AI Development Council. Read `.ai/council/POLICY.md` before making changes.\n'
                  'Configure tests in `.ai/council/project.json`; do not weaken CI or change protected branches.'),
    'CLAUDE.md': ('<!-- AI-COUNCIL-START -->', '<!-- AI-COUNCIL-END -->',
                  'Follow `AGENTS.md` and `.ai/council/POLICY.md` for cross-agent reviews.'),
    '.gitignore': ('# AI-COUNCIL-START', '# AI-COUNCIL-END',
                   '.ai/council/reviews/\n.ai/council/template-manifest.json\n'
                   '.ai/cezar/runs.json\n.ai/cezar/events/\n.ai/cezar/worktrees/\n'
                   '.env\n.env.*\n!.env.example'),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_git_root(dst: Path):
    if not (dst / '.git').exists():
        # Worktrees may use a .git file.
        raise ValueError('Target must be a checked-out Git repository with a .git path')
    result = subprocess.run(['git', '-C', str(dst), 'rev-parse', '--show-toplevel'],
                            capture_output=True, text=True, check=True)
    if Path(result.stdout.strip()).resolve() != dst:
        raise ValueError('Target must be the Git repository root, not a subfolder')
    if dst == SRC:
        raise ValueError('Cannot install a template into itself')


def safe_dest(root: Path, rel: str) -> Path:
    p = root
    for bit in Path(rel).parts:
        p = p / bit
        if p.is_symlink():
            raise ValueError(f'Refusing symlink path: {p}')
    return p


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('repo', type=Path)
    ap.add_argument('--apply', action='store_true', help='Perform changes (default: dry-run)')
    args = ap.parse_args()
    dest = args.repo.expanduser().resolve()
    try:
        check_git_root(dest)
    except (OSError, subprocess.CalledProcessError, ValueError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 2

    manifest_path = safe_dest(dest, MANIFEST)
    try:
        previous = json.loads(manifest_path.read_text()).get('files', {}) if manifest_path.exists() else {}
        if not isinstance(previous, dict):
            raise ValueError('invalid managed file hashes')
    except (ValueError, OSError) as e:
        print(f'ERROR: invalid {MANIFEST}: {e}', file=sys.stderr)
        return 2
    updated = dict(previous)
    conflict_count = 0
    changes = 0
    print(f'{"APPLY" if args.apply else "PREVIEW"}: {dest}')

    for rel in REMOVED_MANAGED:
        dp = safe_dest(dest, rel)
        if not dp.is_file() or previous.get(rel) != sha(dp.read_bytes()):
            continue
        print(f'  REMOVE (obsolete, unmodified)                       {rel}')
        if args.apply:
            dp.unlink()
        updated.pop(rel, None)
        changes += 1

    for rel in MANAGED:
        sp = SRC / rel
        if not sp.is_file() or sp.is_symlink():
            raise RuntimeError(f'Missing template file: {rel}')
        dp = safe_dest(dest, rel)
        source_bytes = sp.read_bytes()
        source_hash = sha(source_bytes)
        current_hash = sha(dp.read_bytes()) if dp.exists() and dp.is_file() else None
        if dp.exists() and not dp.is_file():
            state = 'CONFLICT (target not a file)'
        elif current_hash == source_hash:
            state = 'UNCHANGED'
            updated[rel] = source_hash
        elif current_hash is None:
            state = 'ADD'
            if args.apply:
                dp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sp, dp)
                updated[rel] = source_hash
            changes += 1
        elif rel not in previous and current_hash in LEGACY_MANAGED_HASHES.get(rel, set()):
            state = 'UPDATE (recognized legacy template version, unmodified locally)'
            if args.apply:
                shutil.copy2(sp, dp)
                updated[rel] = source_hash
            changes += 1
        elif previous.get(rel) == current_hash:
            state = 'UPDATE (previous template version, unmodified locally)'
            if args.apply:
                shutil.copy2(sp, dp)
                updated[rel] = source_hash
            changes += 1
        else:
            state = 'CONFLICT (existing customization preserved)'
        if state.startswith('CONFLICT'):
            conflict_count += 1
        print(f'  {state:<55} {rel}')

    # Supplemental project state intentionally does not participate in syncing.
    profile_path = safe_dest(dest, '.ai/council/project.json')
    if not profile_path.exists():
        cfg = json.dumps({'schema': 1, 'profile': 'unconfigured', 'test_command': ''}, indent=2) + '\n'
        print('  ADD (project-owned; never updated from template)    .ai/council/project.json')
        if args.apply:
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(cfg)
        changes += 1
    else:
        print('  KEEP (project-owned)                                .ai/council/project.json')

    # Append minimal instruction pointers; preserve the rest of the content verbatim.
    for rel, (start, end, content) in MARKERS.items():
        p = safe_dest(dest, rel)
        old = p.read_text() if p.exists() and p.is_file() else ''
        if p.exists() and not p.is_file():
            print(f'  CONFLICT (not a regular file) {rel}')
            conflict_count += 1
            continue
        if start in old or end in old:
            if old.count(start) != 1 or old.count(end) != 1 or old.index(start) > old.index(end):
                print(f'  CONFLICT (malformed marker) {rel}')
                conflict_count += 1
            else:
                print(f'  KEEP (existing managed block) {rel}')
            continue
        print(f'  APPEND (managed pointer) {rel}')
        if args.apply:
            p.parent.mkdir(parents=True, exist_ok=True)
            block = f'{start}\n{content}\n{end}\n'
            p.write_text(old.rstrip('\n') + ('\n\n' if old.strip() else '') + block)
        changes += 1

    if args.apply:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(
            {'schema': 1, 'source': str(SRC), 'files': updated}, indent=2, sort_keys=True
        ) + '\n')
    print(f'Finished: {changes} proposed changes; {conflict_count} conflicts. '
          + ('Files written.' if args.apply else 'No files changed (dry run).'))
    if args.apply:
        print("Review the changes, then run './ai-council up' when ready to rebuild.")
    return 1 if conflict_count else 0


if __name__ == '__main__':
    sys.exit(main())
