import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from tools.council_workflow import default_manifest, validate_manifest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools/council_workflow.py'


class WorkflowValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.manifest = default_manifest(self.root)

    def write_manifest(self):
        path = self.root / '.ai/council/workflow.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.manifest))
        return path

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), '--root', str(self.root), *args],
            capture_output=True,
            text=True,
        )

    def test_default_manifest_is_valid(self):
        self.write_manifest()
        self.assertEqual(validate_manifest(self.root), [])

    def test_rejects_handoff_cycle(self):
        self.manifest['handoffs'] = [
            {'from': 'D1', 'to': 'D2', 'artifact': 'docs/product/vision.md', 'revision': 'abc', 'reason': 'one'},
            {'from': 'D2', 'to': 'D1', 'artifact': 'docs/product/vision.md', 'revision': 'abc', 'reason': 'two'},
        ]
        self.write_manifest()
        self.assertIn('cycle', '\n'.join(validate_manifest(self.root)).lower())

    def test_rejects_self_handoff(self):
        self.manifest['handoffs'] = [
            {'from': 'D1', 'to': 'D1', 'artifact': 'docs/product/vision.md', 'revision': 'abc', 'reason': 'invalid'},
        ]
        self.write_manifest()
        self.assertIn('itself', '\n'.join(validate_manifest(self.root)).lower())

    def test_rejects_stale_gate_approval(self):
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('vision one\n')
        revision = hashlib.sha256(artifact.read_bytes()).hexdigest()
        self.manifest['gates'][0].update({
            'status': 'approved',
            'artifact': 'docs/product/vision.md',
            'revision': revision,
            'decision': 'approved',
            'approver': 'human',
            'decidedAt': '2026-12-04T00:00:00Z',
        })
        artifact.write_text('vision changed\n')
        self.write_manifest()
        self.assertIn('stale', '\n'.join(validate_manifest(self.root)).lower())

    def test_rejects_artifact_path_escape(self):
        self.manifest['stages'][0]['artifacts'] = ['../outside.md']
        self.write_manifest()
        self.assertIn('outside', '\n'.join(validate_manifest(self.root)).lower())

    def test_rejects_non_object_collection_entries(self):
        for collection in ('stages', 'handoffs', 'gates', 'checks'):
            with self.subTest(collection=collection):
                self.manifest = default_manifest(self.root)
                self.manifest[collection] = [None]
                self.write_manifest()
                self.assertIn(
                    f'workflow.{collection}[0]: expected object',
                    validate_manifest(self.root),
                )

    def test_rejects_non_array_stage_references(self):
        self.manifest['stages'][0]['artifacts'] = 'docs/product/vision.md'
        self.manifest['stages'][0]['dependsOn'] = 'D1'
        self.write_manifest()
        self.assertEqual(validate_manifest(self.root), [
            'workflow.stages[0].artifacts: expected array',
            'workflow.stages[0].dependsOn: expected array',
        ])

    def test_cli_initializes_and_records_exact_approval(self):
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('vision one\n')
        commands = [
            ['init', '--change', 'add-demo'],
            ['record-gate', 'G1', '--artifact', 'docs/product/vision.md', '--decision', 'approved', '--approver', 'human'],
            ['validate'],
        ]
        for args in commands:
            result = subprocess.run(
                [sys.executable, str(SCRIPT), '--root', str(self.root), *args],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads((self.root / '.ai/council/workflow.json').read_text())
        gate = data['gates'][0]
        self.assertEqual(data['project']['change'], 'add-demo')
        self.assertEqual(gate['status'], 'approved')
        self.assertEqual(gate['revision'], hashlib.sha256(artifact.read_bytes()).hexdigest())
        self.assertEqual(gate['approver'], 'human')

    def test_cli_records_quality_check(self):
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        subprocess.run([
            'git', '-C', str(self.root), '-c', 'user.name=Test',
            '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-q', '-m', 'Initial',
        ], check=True)
        for args in (
            ['init', '--change', 'add-demo'],
            ['record-check', 'quality-gate', '--status', 'passed', '--command', 'python3 -m unittest', '--evidence', '43 tests'],
        ):
            result = subprocess.run(
                [sys.executable, str(SCRIPT), '--root', str(self.root), *args],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        check = json.loads((self.root / '.ai/council/workflow.json').read_text())['checks'][0]
        self.assertEqual(check['status'], 'passed')
        self.assertEqual(check['command'], 'python3 -m unittest')
        self.assertEqual(check['evidence'], '43 tests')
        self.assertRegex(check['revision'], r'^[0-9a-f]{40}$')

    def test_cli_rejects_passed_check_without_git_revision(self):
        init = subprocess.run(
            [sys.executable, str(SCRIPT), '--root', str(self.root), 'init', '--change', 'add-demo'],
            capture_output=True,
            text=True,
        )
        self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
        result = subprocess.run(
            [
                sys.executable, str(SCRIPT), '--root', str(self.root),
                'record-check', 'quality-gate', '--status', 'passed', '--evidence', 'unversioned',
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('lacks a revision', result.stderr)
        check = json.loads((self.root / '.ai/council/workflow.json').read_text())['checks'][0]
        self.assertEqual(check['status'], 'not-run')
        self.assertEqual(check['revision'], '')

    def test_rejects_nested_malformed_manifests(self):
        cases = (
            ('handoff missing endpoints', {'handoffs': [{}]}),
            ('null artifact', {'stages': [dict(default_manifest(self.root)['stages'][0], artifacts=[None])]}),
            ('array status', {'stages': [dict(default_manifest(self.root)['stages'][0], status=[])]}),
        )
        for name, changes in cases:
            with self.subTest(name=name):
                self.manifest = default_manifest(self.root)
                self.manifest.update(changes)
                self.write_manifest()
                self.assertTrue(validate_manifest(self.root))

    def test_enforces_schema_and_project_shape(self):
        for changes in ({'schema': 999}, {'project': None}, {'undeclared': True}):
            with self.subTest(changes=changes):
                self.manifest = default_manifest(self.root)
                self.manifest.update(changes)
                self.write_manifest()
                self.assertTrue(validate_manifest(self.root))

    def test_rejects_stage_dependency_cycle(self):
        self.manifest['stages'][0]['dependsOn'] = ['D1']
        self.manifest['stages'][1]['dependsOn'] = ['D0']
        self.write_manifest()
        self.assertIn('Stage dependencies contain a cycle', validate_manifest(self.root))

    def test_rejects_unknown_and_duplicate_gate_ids(self):
        for gates in (
            [dict(self.manifest['gates'][0], id='G9')],
            [dict(self.manifest['gates'][0]), dict(self.manifest['gates'][0])],
        ):
            with self.subTest(gates=gates):
                self.manifest['gates'] = gates
                self.write_manifest()
                self.assertTrue(validate_manifest(self.root))

    def test_cli_distinguishes_omitted_and_explicitly_empty_optional_values(self):
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('vision\n')
        commands = [
            ['init', '--change', 'add-demo'],
            ['set-stage', 'D0', '--status', 'in-progress', '--owner', 'kimi', '--session', 'cao-demo', '--artifacts', 'docs/product/vision.md'],
            ['record-check', 'quality-gate', '--status', 'running', '--command', 'python3 -m unittest', '--evidence', '12 checks'],
            ['set-stage', 'D0', '--status', 'in-progress'],
            ['record-check', 'quality-gate', '--status', 'running'],
        ]
        for args in commands:
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads((self.root / '.ai/council/workflow.json').read_text())
        self.assertEqual(data['stages'][0]['owner'], 'kimi')
        self.assertEqual(data['stages'][0]['session'], 'cao-demo')
        self.assertEqual(data['stages'][0]['artifacts'], ['docs/product/vision.md'])
        self.assertEqual(data['checks'][0]['command'], 'python3 -m unittest')
        self.assertEqual(data['checks'][0]['evidence'], '12 checks')
        for args in (
            ['set-stage', 'D0', '--status', 'in-progress', '--owner', '', '--session', '', '--artifacts'],
            ['record-check', 'quality-gate', '--status', 'failed', '--command', '', '--evidence', ''],
        ):
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads((self.root / '.ai/council/workflow.json').read_text())
        self.assertEqual(data['stages'][0]['owner'], '')
        self.assertEqual(data['stages'][0]['session'], '')
        self.assertEqual(data['stages'][0]['artifacts'], [])
        self.assertEqual(data['checks'][0]['command'], '')
        self.assertEqual(data['checks'][0]['evidence'], '')

    def test_cli_rejects_invalid_transition_without_write(self):
        self.assertEqual(self.run_cli('init', '--change', 'add-demo').returncode, 0)
        before = (self.root / '.ai/council/workflow.json').read_bytes()
        result = self.run_cli('set-stage', 'D0', '--status', 'done')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('transition', result.stderr.lower())
        self.assertEqual((self.root / '.ai/council/workflow.json').read_bytes(), before)

    def test_done_stage_requires_approved_gate(self):
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('vision\n')
        self.manifest['stages'][0]['status'] = 'done'
        self.manifest['stages'][1]['status'] = 'in-progress'
        self.write_manifest()
        result = self.run_cli('set-stage', 'D1', '--status', 'done')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('G1', result.stderr)
        approved = self.run_cli(
            'record-gate', 'G1', '--artifact', 'docs/product/vision.md',
            '--decision', 'approved', '--approver', 'human',
        )
        self.assertEqual(approved.returncode, 0, approved.stdout + approved.stderr)
        done = self.run_cli('set-stage', 'D1', '--status', 'done')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_handoff_requires_approved_existing_artifact_and_content_revision(self):
        self.assertEqual(self.run_cli('init', '--change', 'add-demo').returncode, 0)
        missing = self.run_cli(
            'handoff', 'D1', 'D2', '--artifact', 'docs/product/vision.md', '--reason', 'missing',
        )
        self.assertNotEqual(missing.returncode, 0, missing.stdout + missing.stderr)
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('approved vision\n')
        pending = self.run_cli(
            'handoff', 'D1', 'D2', '--artifact', 'docs/product/vision.md', '--reason', 'pending',
        )
        self.assertNotEqual(pending.returncode, 0, pending.stdout + pending.stderr)
        approved = self.run_cli(
            'record-gate', 'G1', '--artifact', 'docs/product/vision.md',
            '--decision', 'approved', '--approver', 'human',
        )
        self.assertEqual(approved.returncode, 0, approved.stdout + approved.stderr)
        handoff = self.run_cli(
            'handoff', 'D1', 'D2', '--artifact', 'docs/product/vision.md', '--reason', 'approved',
        )
        self.assertEqual(handoff.returncode, 0, handoff.stdout + handoff.stderr)
        data = json.loads((self.root / '.ai/council/workflow.json').read_text())
        self.assertEqual(data['handoffs'][0]['revision'], hashlib.sha256(artifact.read_bytes()).hexdigest())

    def test_gate_reapproval_rebinds_existing_handoff(self):
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('version one\n')
        self.assertEqual(self.run_cli('init', '--change', 'add-demo').returncode, 0)
        self.assertEqual(self.run_cli(
            'record-gate', 'G1', '--artifact', 'docs/product/vision.md',
            '--decision', 'approved', '--approver', 'human',
        ).returncode, 0)
        self.assertEqual(self.run_cli(
            'handoff', 'D1', 'D2', '--artifact', 'docs/product/vision.md', '--reason', 'approved',
        ).returncode, 0)
        artifact.write_text('version two\n')
        self.assertTrue(validate_manifest(self.root))
        renewed = self.run_cli(
            'record-gate', 'G1', '--artifact', 'docs/product/vision.md',
            '--decision', 'approved', '--approver', 'human',
        )
        self.assertEqual(renewed.returncode, 0, renewed.stdout + renewed.stderr)
        data = json.loads((self.root / '.ai/council/workflow.json').read_text())
        self.assertEqual(data['handoffs'][0]['revision'], hashlib.sha256(b'version two\n').hexdigest())
        self.assertEqual(validate_manifest(self.root), [])

    def test_architecture_done_requires_approved_handoff(self):
        for relative in ('docs/product/vision.md', 'docs/architecture/blueprint.md'):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'{relative}\n')
        commands = [
            ('init', '--change', 'add-demo'),
            ('set-stage', 'D0', '--status', 'in-progress'),
            ('set-stage', 'D0', '--status', 'done'),
            ('set-stage', 'D1', '--status', 'in-progress'),
            ('record-gate', 'G1', '--artifact', 'docs/product/vision.md', '--decision', 'approved', '--approver', 'human'),
            ('set-stage', 'D1', '--status', 'done'),
            ('set-stage', 'D2', '--status', 'in-progress'),
            ('record-gate', 'G2', '--artifact', 'docs/architecture/blueprint.md', '--decision', 'approved', '--approver', 'human'),
        ]
        for command in commands:
            result = self.run_cli(*command)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        blocked = self.run_cli('set-stage', 'D2', '--status', 'done')
        self.assertNotEqual(blocked.returncode, 0, blocked.stdout + blocked.stderr)
        self.assertIn('handoff', blocked.stderr.lower())
        self.assertEqual(self.run_cli(
            'handoff', 'D1', 'D2', '--artifact', 'docs/product/vision.md', '--reason', 'approved',
        ).returncode, 0)
        done = self.run_cli('set-stage', 'D2', '--status', 'done')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_manifest_parent_symlink_is_rejected(self):
        outside = self.root / 'outside'
        outside.mkdir()
        (self.root / '.ai').symlink_to(outside, target_is_directory=True)
        result = self.run_cli('init', '--change', 'add-demo')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('symlink', result.stderr.lower())
        self.assertFalse((outside / 'council/workflow.json').exists())

    def test_approved_artifact_size_is_bounded(self):
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_bytes(b'x' * (1024 * 1024 + 1))
        self.manifest['gates'][0].update({
            'status': 'approved', 'artifact': 'docs/product/vision.md',
            'revision': hashlib.sha256(artifact.read_bytes()).hexdigest(),
            'decision': 'approved', 'approver': 'human', 'decidedAt': '2026-12-04T00:00:00Z',
        })
        self.write_manifest()
        self.assertIn('too large', '\n'.join(validate_manifest(self.root)).lower())

    def test_cli_rejects_malformed_existing_manifest_without_write(self):
        self.manifest['gates'] = [None]
        self.write_manifest()
        before = (self.root / '.ai/council/workflow.json').read_bytes()
        result = self.run_cli('set-stage', 'D0', '--status', 'ready')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertEqual((self.root / '.ai/council/workflow.json').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
