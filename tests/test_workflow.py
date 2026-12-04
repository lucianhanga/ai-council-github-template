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
                    f'{collection} entries must be objects',
                    validate_manifest(self.root),
                )

    def test_rejects_non_array_stage_references(self):
        self.manifest['stages'][0]['artifacts'] = 'docs/product/vision.md'
        self.manifest['stages'][0]['dependsOn'] = 'D1'
        self.write_manifest()
        self.assertIn(
            'Stage D0 artifacts and dependsOn must be arrays',
            validate_manifest(self.root),
        )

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
        gate = json.loads((self.root / '.ai/council/workflow.json').read_text())['gates'][0]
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


if __name__ == '__main__':
    unittest.main()
