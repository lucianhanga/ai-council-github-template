import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest


TEMPLATE = pathlib.Path(__file__).resolve().parents[1]


class UpdateCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='council update ')
        self.addCleanup(self.tmp.cleanup)
        self.project = pathlib.Path(self.tmp.name) / 'project with spaces'
        self.project.mkdir()
        subprocess.run(['git', '-C', str(self.project), 'init', '-q'], check=True)
        shutil.copy2(TEMPLATE / 'ai-council', self.project / 'ai-council')
        self.manifest = self.project / '.ai/council/template-manifest.json'

    def run_update(self, *args):
        return subprocess.run(
            [str(self.project / 'ai-council'), 'update', *map(str, args)],
            cwd=self.project,
            capture_output=True,
            text=True,
        )

    def prepare_launcher_update(self):
        launcher = self.project / 'ai-council'
        launcher.write_text(launcher.read_text() + '\n# outdated local copy\n')
        self.manifest.parent.mkdir(parents=True)
        digest = hashlib.sha256(launcher.read_bytes()).hexdigest()
        self.manifest.write_text(json.dumps({'schema': 1, 'files': {'ai-council': digest}}))

    def test_update_requires_source_before_first_use(self):
        result = self.run_update()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn('update [TEMPLATE_PATH] [--apply]', result.stdout + result.stderr)

    def test_explicit_preview_does_not_write_or_save_source(self):
        result = self.run_update(TEMPLATE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PREVIEW', result.stdout)
        self.assertFalse(self.manifest.exists())
        self.assertFalse((self.project / '.ai/council/POLICY.md').exists())

    def test_apply_saves_source_and_replaces_running_launcher(self):
        self.prepare_launcher_update()
        result = self.run_update(TEMPLATE, '--apply')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        saved = json.loads(self.manifest.read_text())
        self.assertEqual(saved.get('source'), str(TEMPLATE.resolve()))
        self.assertEqual(
            (self.project / 'ai-council').read_bytes(),
            (TEMPLATE / 'ai-council').read_bytes(),
        )

    def test_bare_update_reuses_saved_source(self):
        self.prepare_launcher_update()
        applied = self.run_update('--apply', TEMPLATE)
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PREVIEW', result.stdout)
        self.assertIn(str(self.project.resolve()), result.stdout)

    def test_update_rejects_invalid_arguments(self):
        cases = (
            ('--unknown',),
            ('--apply', '--apply'),
            (str(TEMPLATE), str(TEMPLATE)),
        )
        for args in cases:
            with self.subTest(args=args):
                result = self.run_update(*args)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn('update [TEMPLATE_PATH] [--apply]', result.stdout + result.stderr)
                self.assertFalse(self.manifest.exists())


if __name__ == '__main__':
    unittest.main()
