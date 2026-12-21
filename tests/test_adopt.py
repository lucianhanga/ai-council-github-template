"""Offline tests for non-destructive overlays; run `python3 -m unittest discover -s tests -v`."""
import hashlib
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tools import adopt as adopt_module

TEMPLATE = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = TEMPLATE / 'tools/adopt.py'


class AdoptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dest = pathlib.Path(self.tmp.name) / 'legacy'
        self.dest.mkdir()
        subprocess.run(['git', '-C', str(self.dest), 'init', '-q'], check=True)
        (self.dest / 'AGENTS.md').write_text('# Existing important rules\n')
        (self.dest / 'CLAUDE.md').write_text('# Existing Claude notes\n')
        (self.dest / '.gitignore').write_text('dist/\n')
        (self.dest / '.devcontainer').mkdir()
        (self.dest / '.devcontainer/devcontainer.json').write_text('{"name":"Legacy"}\n')
        self.legacy_hashes = {}

    def run_adopt(self, apply=False, legacy_hashes=None):
        cmd = [sys.executable, str(SCRIPT), str(self.dest)]
        if apply:
            cmd.append('--apply')
        if legacy_hashes is not None:
            stdout = io.StringIO()
            argv = [str(SCRIPT), str(self.dest)] + (['--apply'] if apply else [])
            with mock.patch.object(adopt_module, 'LEGACY_MANAGED_HASHES', legacy_hashes), \
                    mock.patch.object(sys, 'argv', argv), redirect_stdout(stdout):
                returncode = adopt_module.main()
            return subprocess.CompletedProcess(cmd, returncode, stdout.getvalue(), '')
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_dry_run_makes_no_changes(self):
        r = self.run_adopt()
        self.assertEqual(r.returncode, 1)  # collision: existing devcontainer
        self.assertFalse((self.dest / 'ai-council').exists())
        self.assertFalse((self.dest / '.ai/council/template-manifest.json').exists())
        self.assertEqual((self.dest / 'AGENTS.md').read_text(), '# Existing important rules\n')

    def test_adopt_preserves_existing_and_idempotent(self):
        r = self.run_adopt(True)
        self.assertEqual(r.returncode, 1)
        self.assertIn('CONFLICT', r.stdout)
        self.assertEqual((self.dest / '.devcontainer/devcontainer.json').read_text(), '{"name":"Legacy"}\n')
        self.assertTrue((self.dest / 'ai-council').exists())
        self.assertTrue((self.dest / '.dockerignore').exists())
        self.assertTrue((self.dest / 'infra/ai-council/cli-packages/package.json').exists())
        self.assertTrue((self.dest / 'infra/ai-council/cli-packages/package-lock.json').exists())
        self.assertIn('# Existing important rules', (self.dest / 'AGENTS.md').read_text())
        self.assertEqual((self.dest / 'AGENTS.md').read_text().count('<!-- AI-COUNCIL-START -->'), 1)
        r2 = self.run_adopt(True)
        self.assertIn('KEEP (existing managed block)', r2.stdout)
        self.assertEqual((self.dest / 'AGENTS.md').read_text().count('<!-- AI-COUNCIL-START -->'), 1)
        self.assertEqual((self.dest / '.gitignore').read_text().count('# AI-COUNCIL-START'), 1)

    def test_customized_file_is_not_overwritten(self):
        # Ensure successful first installation on a clean repo.
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        r = self.run_adopt(True)
        self.assertEqual(r.returncode, 0, r.stdout)
        p = self.dest / '.ai/council/POLICY.md'
        p.write_text('my custom policy\n')
        r = self.run_adopt(True)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(p.read_text(), 'my custom policy\n')
        self.assertIn('CONFLICT', r.stdout)

    def test_inception_guidance_is_propagated(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        result = self.run_adopt(True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for relative in (
            '.ai/council/workflow.schema.json',
            '.ai/council/roles/discovery.md',
            '.ai/council/workflows/inception.md',
            '.ai/council/templates/product/vision.md',
            '.ai/council/templates/architecture/blueprint.md',
            'tools/council_workflow.py',
            'tools/cao_private_server.py',
        ):
            self.assertTrue((self.dest / relative).is_file(), relative)

    def test_project_owned_inception_files_are_preserved(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        owned = {
            'docs/product/vision.md': 'customized product vision\n',
            'docs/architecture/blueprint.md': 'customized architecture\n',
            '.ai/council/workflow.json': '{"project":"custom"}\n',
        }
        for relative, content in owned.items():
            path = self.dest / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        result = self.run_adopt(True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for relative, content in owned.items():
            self.assertEqual((self.dest / relative).read_text(), content)

    def test_delivery_files_are_propagated(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        result = self.run_adopt(True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        manifest = json.loads((self.dest / '.ai/council/template-manifest.json').read_text())
        for relative in (
            'tools/council_github.py',
            'tools/council_delivery.py',
            'tools/dashboard/delivery.js',
            'tools/dashboard/orientation.js',
            'tests/test_dashboard.py',
            'tests/test_adopt.py',
            'tests/test_delivery.py',
            'tests/test_github.py',
            'tests/test_runs.py',
            'tests/test_github_app.py',
            'tests/test_browser_regressions.py',
            'tests/browser_regressions.mjs',
            'tests/browser_cdp.mjs',
            'tests/browser_polling_regression.mjs',
            'tests/browser_orientation.mjs',
            'tests/browser_initial_bootstrap_failure.mjs',
            'tools/council_runs.py',
            'tools/council_review.py',
            'tools/council_planning.py',
            'tools/council_publish.py',
            'tools/council_history.py',
            'tools/council_statistics.py',
            'tools/council_automation.py',
            'tools/council_bootstrap.py',
            'tools/council_provision.py',
            'tests/test_provision.py',
            'tests/test_automation.py',
            'tests/test_bootstrap.py',
            'tests/test_statistics.py',
            'tools/dashboard/statistics.js',
            'tools/dashboard/lifecycle.js',
            'tools/dashboard/activity.js',
            'tools/council_lifecycle.py',
            'tools/council_jobs.py',
            'tools/council_host_jobs.py',
            'tools/council_project_credentials.py',
            'tests/test_publish.py',
            'tests/test_history.py',
            'tools/dashboard/history.js',
            'tools/dashboard/agents.js',
            'tools/dashboard/planning.js',
            'tests/test_planning.py',
            'tools/dashboard/review.js',
            'tests/test_council_review.py',
            'tests/fixtures/github/valid.json',
            'tests/fixtures/github/no-iteration.json',
            'tests/fixtures/github/mixed-repository.json',
            'tests/fixtures/github/ineligible-items.json',
            'tests/fixtures/github/page-1.json',
            'tests/fixtures/github/page-2.json',
            'tests/fixtures/github/partial-error.json',
        ):
            self.assertTrue((self.dest / relative).is_file(), relative)
            self.assertIn(relative, manifest['files'])

    def test_adopted_dashboard_python_module_graph_imports(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        result = self.run_adopt(True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        imported = subprocess.run(
            [sys.executable, '-c', 'import tools.council_dashboard'],
            cwd=self.dest, capture_output=True, text=True,
        )
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)

    def write_legacy_dashboard_module(self, relative):
        content = f'// recognized legacy fixture: {relative}\n'.encode()
        self.legacy_hashes[relative] = hashlib.sha256(content).hexdigest()
        path = self.dest / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def test_legacy_dashboard_modules_without_manifest_hashes_are_updated(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        for relative in ('tools/dashboard/lifecycle.js', 'tools/dashboard/activity.js'):
            self.write_legacy_dashboard_module(relative)
        manifest = self.dest / '.ai/council/template-manifest.json'
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({'schema': 1, 'source': str(TEMPLATE), 'files': {}}))
        result = self.run_adopt(True, legacy_hashes=self.legacy_hashes)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('recognized legacy template version', result.stdout)
        for relative in ('tools/dashboard/lifecycle.js', 'tools/dashboard/activity.js'):
            self.assertEqual((self.dest / relative).read_bytes(), (TEMPLATE / relative).read_bytes())

    def test_customized_legacy_dashboard_module_is_preserved(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        self.write_legacy_dashboard_module('tools/dashboard/lifecycle.js')
        customized = self.dest / 'tools/dashboard/activity.js'
        customized.parent.mkdir(parents=True, exist_ok=True)
        customized.write_text('// project-customized activity\n')
        result = self.run_adopt(True, legacy_hashes=self.legacy_hashes)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual((self.dest / 'tools/dashboard/lifecycle.js').read_bytes(), (TEMPLATE / 'tools/dashboard/lifecycle.js').read_bytes())
        self.assertEqual(customized.read_text(), '// project-customized activity\n')
        self.assertIn('CONFLICT (existing customization preserved)', result.stdout)

    def test_delivery_project_state_and_dirty_worktrees_are_preserved(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        (self.dest / 'seed.txt').write_text('seed\n')
        subprocess.run(['git', '-C', str(self.dest), 'add', 'seed.txt'], check=True)
        subprocess.run([
            'git', '-C', str(self.dest), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
            'commit', '-qm', 'seed',
        ], check=True)
        worktree = pathlib.Path(self.tmp.name) / 'dirty-worktree'
        subprocess.run(['git', '-C', str(self.dest), 'worktree', 'add', '-q', '-b', 'dirty-task', str(worktree)], check=True)
        dirty = worktree / 'dirty.txt'
        dirty.write_text('uncommitted work\n')
        owned = {
            '.ai/council/project.json': '{"delivery":{"repository":"custom/project"}}\n',
            '.ai/council/workflow.json': '{"project":"custom"}\n',
            '.ai/council/runtime/github/snapshot.json': '{"complete":true}\n',
            '.ai/council/runtime/github/last-attempt.json': '{"state":"stale"}\n',
            '.ai/council/runtime/history/2026-12-05.json': '{"observations":[]}\n',
            '.ai/council/runtime/runs/run-1.json': '{"id":"run-1"}\n',
            '.ai/council/runtime/reviews/review-1.json': '{"id":"review-1"}\n',
            '.ai/council/runtime/review-input/claude.json': '{"status":"unavailable"}\n',
            '.ai/council/runtime/planning.json': '{"items":[],"approval":{"revision":"original"}}\n',
            '.ai/council/runtime/publication.json': '{"revision":"original","status":"uncertain"}\n',
            '.ai/council/runtime/bootstrap.json': '{"stage":"awaiting-approval","status":"waiting-approval"}\n',
            '.ai/council/runtime/run-observations/run-1.json': '{"runs":[]}\n',
            'docs/product/vision.md': 'customized product vision\n',
            'docs/architecture/blueprint.md': 'customized architecture\n',
        }
        for relative, content in owned.items():
            path = self.dest / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        result = self.run_adopt(True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for relative, content in owned.items():
            self.assertEqual((self.dest / relative).read_text(), content)
        self.assertEqual(dirty.read_text(), 'uncommitted work\n')

    def test_obsolete_managed_file_is_removed_only_when_unmodified(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        self.assertEqual(self.run_adopt(True).returncode, 0)
        relative = '.ai/cezar/workflows/kimi-fast.yaml'
        legacy = self.dest / relative
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text('legacy workflow\n')
        manifest = self.dest / '.ai/council/template-manifest.json'
        manifest.write_text(json.dumps({'schema': 1, 'files': {relative: hashlib.sha256(legacy.read_bytes()).hexdigest()}}))
        customized = self.dest / '.ai/cezar/workflows/build-cross-review.yaml'
        customized.parent.mkdir(parents=True, exist_ok=True)
        customized.write_text('custom workflow\n')
        result = self.run_adopt(True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(legacy.exists())
        self.assertEqual(customized.read_text(), 'custom workflow\n')

    def test_manifest_tracks_managed_files_and_project_config_stays_private(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        self.assertEqual(self.run_adopt(True).returncode, 0)
        cfg = self.dest / '.ai/council/project.json'
        cfg.write_text(json.dumps({'schema': 1, 'profile': 'node', 'test_command': 'npm test'}))
        self.assertEqual(self.run_adopt(True).returncode, 0)
        self.assertEqual(json.loads(cfg.read_text())['test_command'], 'npm test')
        m = json.loads((self.dest / '.ai/council/template-manifest.json').read_text())
        self.assertEqual(m.get('source'), str(TEMPLATE.resolve()))
        self.assertIn('tools/council_dashboard.py', m['files'])
        for workflow in ('app.js', 'index.html'):
            relative = f'tools/dashboard/{workflow}'
            self.assertIn(relative, m['files'])
            self.assertTrue((self.dest / relative).is_file())


class OpenSpecTests(unittest.TestCase):
    def test_openspec_is_pinned(self):
        package = json.loads((TEMPLATE / 'infra/ai-council/cli-packages/package.json').read_text())
        self.assertEqual(package['dependencies']['@fission-ai/openspec'], '2.3.0')


if __name__ == '__main__':
    unittest.main()
