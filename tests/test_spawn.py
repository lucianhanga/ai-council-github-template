import pathlib
import shutil
import subprocess
import tempfile
import unittest


TEMPLATE = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = TEMPLATE / 'tools/spawn.sh'


class SpawnCopyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.source = root / 'template'
        self.output = root / 'output'
        self.output.mkdir()
        self.script = self.source / 'tools/spawn.sh'
        (self.source / 'tools').mkdir(parents=True)
        (self.source / '.ai/cezar').mkdir(parents=True)
        if SCRIPT.exists():
            shutil.copy2(SCRIPT, self.source / 'tools/spawn.sh')
        (self.source / '.gitignore').write_text(
            '.ai/council/reviews/\n'
            '.ai/cezar/runs.json\n'
            'node_modules/\n'
            '__pycache__/\n'
        )
        (self.source / '.ai/cezar/.gitignore').write_text(
            'launch-key\nruns.json\nworktrees/\n'
        )
        (self.source / '.ai/cezar/config.json').write_text('{"defaultRunner":"kimi"}\n')
        (self.source / 'ai-council').write_text('#!/usr/bin/env bash\n')
        (self.source / 'README.md').write_text('# Fixture template\n')
        (self.source / 'uncommitted.txt').write_text('current working files\n')
        (self.source / '.git').mkdir()
        (self.source / '.git/config').write_text('[remote "origin"]\nurl = forbidden\n')
        for name in ('.env', '.env.local', '.env.example'):
            (self.source / name).write_text('DO_NOT_COPY=true\n')
        (self.source / '.ai/cezar/launch-key').write_text('do-not-copy\n')
        (self.source / '.ai/cezar/runs.json').write_text('{}\n')
        (self.source / '.ai/cezar/worktrees').mkdir()
        (self.source / '.ai/cezar/worktrees/state').write_text('do-not-copy\n')
        (self.source / '.cao/worktrees').mkdir(parents=True)
        (self.source / '.cao/worktrees/state').write_text('do-not-copy\n')
        (self.source / '.ai/council/reviews').mkdir(parents=True)
        (self.source / '.ai/council/reviews/codex.md').write_text('do-not-copy\n')
        (self.source / 'node_modules').mkdir()
        (self.source / 'node_modules/dependency.js').write_text('do-not-copy\n')
        (self.source / '.venv').mkdir()
        (self.source / '.venv/pyvenv.cfg').write_text('do-not-copy\n')
        (self.source / '__pycache__').mkdir()
        (self.source / '__pycache__/cache.pyc').write_text('do-not-copy\n')
        self.source_files = self.snapshot(self.source)

    @staticmethod
    def snapshot(root):
        return {
            str(path.relative_to(root)): path.read_bytes()
            for path in root.rglob('*')
            if path.is_file()
        }

    def run_spawn(self, *args):
        if not self.script.exists():
            self.fail('tools/spawn.sh is missing')
        return subprocess.run(
            ['bash', str(self.script), *map(str, args)],
            capture_output=True,
            text=True,
        )

    def assert_clean_repository(self, repo):
        self.assertEqual((repo / 'uncommitted.txt').read_text(), 'current working files\n')
        for relative in (
            '.env',
            '.env.local',
            '.env.example',
            '.ai/cezar/launch-key',
            '.ai/cezar/runs.json',
            '.ai/cezar/worktrees/state',
            '.cao/worktrees/state',
            '.ai/council/reviews/codex.md',
            'node_modules/dependency.js',
            '.venv/pyvenv.cfg',
            '__pycache__/cache.pyc',
        ):
            self.assertFalse((repo / relative).exists(), relative)
        branch = subprocess.run(
            ['git', '-C', str(repo), 'branch', '--show-current'],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(branch.stdout.strip(), 'main')
        count = subprocess.run(
            ['git', '-C', str(repo), 'rev-list', '--count', 'HEAD'],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(count.stdout.strip(), '1')
        remotes = subprocess.run(
            ['git', '-C', str(repo), 'remote'],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(remotes.stdout, '')

    def repository_from(self, result):
        for line in result.stdout.splitlines():
            if line.startswith('REPOSITORY='):
                return pathlib.Path(line.removeprefix('REPOSITORY='))
        self.fail(f'Missing repository path in output: {result.stdout!r}')

    @unittest.skipUnless(shutil.which('rsync'), 'rsync is required on the host')
    def test_smoke_creates_isolated_copy_without_changing_source(self):
        result = self.run_spawn('smoke', self.output)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        repo = self.repository_from(result)
        self.assertEqual(repo.parent, self.output.resolve())
        self.assertTrue(repo.name.startswith('ai-council-smoke.'))
        self.assert_clean_repository(repo)
        self.assertEqual(self.snapshot(self.source), self.source_files)

    @unittest.skipUnless(shutil.which('rsync'), 'rsync is required on the host')
    def test_new_creates_named_repository(self):
        target = self.output / 'team-project'
        result = self.run_spawn('new', target)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.repository_from(result), target.resolve())
        self.assert_clean_repository(target)
        self.assertEqual(self.snapshot(self.source), self.source_files)

    def test_new_refuses_non_empty_target(self):
        target = self.output / 'team-project'
        target.mkdir()
        (target / 'keep.txt').write_text('existing work\n')
        result = self.run_spawn('new', target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not empty', result.stderr)
        self.assertEqual((target / 'keep.txt').read_text(), 'existing work\n')
        self.assertFalse((target / '.git').exists())

    def test_new_refuses_target_inside_source(self):
        target = self.source / 'nested-project'
        result = self.run_spawn('new', target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the source', result.stderr)
        self.assertFalse(target.exists())
        self.assertEqual(self.snapshot(self.source), self.source_files)

    def test_smoke_refuses_parent_inside_source(self):
        result = self.run_spawn('smoke', self.source)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the source', result.stderr)
        self.assertEqual(self.snapshot(self.source), self.source_files)

    def test_new_refuses_symlink_to_directory_inside_source(self):
        internal = self.source / 'inside-empty'
        internal.mkdir()
        target = self.output / 'linked-target'
        target.symlink_to(internal, target_is_directory=True)
        result = self.run_spawn('new', target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the source', result.stderr)
        self.assertEqual(list(internal.iterdir()), [])
        self.assertEqual(self.snapshot(self.source), self.source_files)

    @unittest.skipUnless(shutil.which('rsync'), 'rsync is required on the host')
    def test_linked_worktree_git_file_is_not_copied(self):
        shutil.rmtree(self.source / '.git')
        subprocess.run(['git', '-C', str(self.source), 'init', '-q', '-b', 'main'], check=True)
        subprocess.run(
            [
                'git', '-C', str(self.source), 'add',
                '.gitignore', '.ai/cezar/.gitignore', '.ai/cezar/config.json',
                'ai-council', 'README.md', 'tools/spawn.sh', 'uncommitted.txt',
            ],
            check=True,
        )
        subprocess.run(
            [
                'git', '-C', str(self.source),
                '-c', 'user.name=Council Test',
                '-c', 'user.email=council-test@localhost',
                'commit', '-q', '-m', 'Fixture base',
            ],
            check=True,
        )
        linked = self.source.parent / 'linked-worktree'
        subprocess.run(
            ['git', '-C', str(self.source), 'worktree', 'add', '-q', '-b', 'smoke-source', str(linked)],
            check=True,
        )
        (linked / 'local-only.txt').write_text('leave uncommitted\n')
        before_head = subprocess.check_output(
            ['git', '-C', str(linked), 'rev-parse', 'HEAD'], text=True
        )
        before_status = subprocess.check_output(
            ['git', '-C', str(linked), 'status', '--porcelain'], text=True
        )
        target = self.output / 'from-worktree'
        result = subprocess.run(
            ['bash', str(linked / 'tools/spawn.sh'), 'new', str(target)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((target / '.git').is_dir())
        self.assertEqual(
            subprocess.check_output(['git', '-C', str(linked), 'rev-parse', 'HEAD'], text=True),
            before_head,
        )
        self.assertEqual(
            subprocess.check_output(['git', '-C', str(linked), 'status', '--porcelain'], text=True),
            before_status,
        )
        self.assertEqual((linked / 'local-only.txt').read_text(), 'leave uncommitted\n')


class SpawnAdoptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = pathlib.Path(self.tmp.name) / 'existing'
        self.repo.mkdir()
        subprocess.run(['git', '-C', str(self.repo), 'init', '-q', '-b', 'main'], check=True)
        (self.repo / 'AGENTS.md').write_text('# Existing project rules\n')

    def run_spawn(self, *args):
        return subprocess.run(
            ['bash', str(SCRIPT), *map(str, args)],
            capture_output=True,
            text=True,
        )

    def test_adopt_previews_without_writing(self):
        result = self.run_spawn('adopt', self.repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PREVIEW', result.stdout)
        self.assertFalse((self.repo / 'ai-council').exists())
        self.assertEqual((self.repo / 'AGENTS.md').read_text(), '# Existing project rules\n')

    def test_adopt_applies_overlay_without_committing(self):
        result = self.run_spawn('adopt', self.repo, '--apply')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.repo / 'ai-council').is_file())
        self.assertIn('# Existing project rules', (self.repo / 'AGENTS.md').read_text())
        head = subprocess.run(
            ['git', '-C', str(self.repo), 'rev-parse', '--verify', 'HEAD'],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(head.returncode, 0)

    def test_adopt_rejects_unknown_options(self):
        result = self.run_spawn('adopt', self.repo, '--unexpected')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Usage:', result.stderr)
        self.assertFalse((self.repo / 'ai-council').exists())


if __name__ == '__main__':
    unittest.main()
