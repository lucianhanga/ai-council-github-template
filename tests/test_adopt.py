"""Offline tests for non-destructive overlays; run `python3 -m unittest discover -s tests -v`."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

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

    def run_adopt(self, apply=False):
        cmd = [sys.executable, str(SCRIPT), str(self.dest)]
        if apply:
            cmd.append('--apply')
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

    def test_manifest_tracks_managed_files_and_project_config_stays_private(self):
        (self.dest / '.devcontainer/devcontainer.json').unlink()
        self.assertEqual(self.run_adopt(True).returncode, 0)
        cfg = self.dest / '.ai/council/project.json'
        cfg.write_text(json.dumps({'schema': 1, 'profile': 'node', 'test_command': 'npm test'}))
        self.assertEqual(self.run_adopt(True).returncode, 0)
        self.assertEqual(json.loads(cfg.read_text())['test_command'], 'npm test')
        m = json.loads((self.dest / '.ai/council/template-manifest.json').read_text())
        self.assertEqual(m.get('source'), str(TEMPLATE.resolve()))
        self.assertIn('.ai/cezar/workflows/build-cross-review.yaml', m['files'])
        for workflow in ('kimi-fast.yaml', 'three-model-council.yaml'):
            relative = f'.ai/cezar/workflows/{workflow}'
            self.assertIn(relative, m['files'])
            self.assertTrue((self.dest / relative).is_file())


def workflow_runners(path):
    runners = []
    step_id = None
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if stripped.startswith('- id: '):
            step_id = stripped.removeprefix('- id: ')
        elif stripped.startswith('runner: ') and step_id is not None:
            runners.append((step_id, stripped.removeprefix('runner: ')))
            step_id = None
    return runners


class KimiFirstWorkflowTests(unittest.TestCase):
    def test_default_runner_is_kimi(self):
        config = json.loads((TEMPLATE / '.ai/cezar/config.json').read_text())
        self.assertEqual(config['defaultRunner'], 'kimi')

    def test_workflows_assign_implementation_and_repairs_to_kimi(self):
        expected = {
            'build-cross-review.yaml': [
                ('implement', 'kimi'),
                ('codex-review', 'codex'),
                ('address', 'kimi'),
            ],
            'kimi-fast.yaml': [('implement', 'kimi')],
            'three-model-council.yaml': [
                ('implement', 'kimi'),
                ('codex-review', 'codex'),
                ('claude-review', 'claude'),
                ('address', 'kimi'),
            ],
            'architecture-council.yaml': [
                ('kimi-proposal', 'kimi'),
                ('codex-challenge', 'codex'),
                ('claude-challenge', 'claude'),
                ('kimi-synthesis', 'kimi'),
            ],
        }
        for filename, expected_runners in expected.items():
            with self.subTest(workflow=filename):
                path = TEMPLATE / '.ai/cezar/workflows' / filename
                if not path.is_file():
                    self.fail(f'Missing workflow: {filename}')
                self.assertEqual(workflow_runners(path), expected_runners)


if __name__ == '__main__':
    unittest.main()
