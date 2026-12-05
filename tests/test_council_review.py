import hashlib
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import time
import unittest

from tools.council_runs import exact_run_id, write_record


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools/council_review.py'
ARTIFACT = 'docs/architecture/blueprint.md'


class ReviewCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.artifact = self.root / ARTIFACT
        self.artifact.parent.mkdir(parents=True)
        self.artifact.write_text('# Blueprint\n\nUse a small HTTP service.\n')

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), '--root', str(self.root), *args],
            capture_output=True,
            text=True,
        )

    def start(self, *extra):
        result = self.run_cli('start', '--artifact', ARTIFACT, *extra)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)['reviewId']

    def read_review(self, review_id):
        return json.loads((self.root / '.ai/council/runtime/reviews' / f'{review_id}.json').read_text())

    def review_path(self, review_id):
        return self.root / '.ai/council/runtime/reviews' / f'{review_id}.json'

    def write_run(self, provider, name):
        worktree = self.root / '.worktrees' / name
        worktree.mkdir(parents=True, exist_ok=True)
        (worktree / '.git').write_text('gitdir: fixture\n')
        record = {
            'schema': 1,
            'runId': exact_run_id(f'cao-{name}', f'inc-{name}'),
            'repository': str(self.root.resolve()),
            'issue': 'owner/name#42',
            'change': 'add-independent-architecture-review',
            'terminalId': f'{abs(hash(name)) % 0xffffffff:08x}',
            'sessionName': f'cao-{name}',
            'incarnation': f'inc-{name}',
            'role': 'reviewer',
            'provider': provider,
            'model': f'{provider}-model',
            'worktree': str(worktree),
            'firstSeenAt': '2026-12-05T12:00:00Z',
            'lastSeenAt': '2026-12-05T12:05:00Z',
        }
        write_record(self.root, record)
        return record

    def assign(self, review_id, provider, name=None):
        run = self.write_run(provider, name or provider)
        result = self.run_cli(
            'assign', '--review', review_id, '--provider', provider, '--run', run['runId'],
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return run

    def write_findings(self, name, payload):
        path = self.root / '.ai/council/runtime/review-input' / f'{name}.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload))
        return str(path.relative_to(self.root))

    def record(self, review_id, provider, payload):
        findings = self.write_findings(f'{review_id}-{provider}', payload)
        return self.run_cli(
            'record', '--review', review_id, '--provider', provider, '--findings', findings,
        )

    def test_start_binds_exact_revision_and_uses_private_atomic_records(self):
        review_id = self.start()
        expected = hashlib.sha256(json.dumps(
            [ARTIFACT, hashlib.sha256(self.artifact.read_bytes()).hexdigest(), 1],
            separators=(',', ':'), ensure_ascii=True,
        ).encode()).hexdigest()
        self.assertEqual(review_id, expected)
        record = self.read_review(review_id)
        self.assertEqual(record['artifact'], ARTIFACT)
        self.assertEqual(record['artifactHash'], hashlib.sha256(self.artifact.read_bytes()).hexdigest())
        self.assertEqual([item['provider'] for item in record['reviewers']], ['claude_code', 'codex'])
        self.assertEqual([item['status'] for item in record['reviewers']], ['pending', 'pending'])
        self.assertIsNone(record['resolution'])
        self.assertEqual(stat.S_IMODE(self.review_path(review_id).stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.review_path(review_id).parent.stat().st_mode), 0o700)
        self.assertEqual([path.name for path in self.review_path(review_id).parent.iterdir()], [f'{review_id}.json'])

    def test_start_is_idempotent_until_an_explicit_retry(self):
        review_id = self.start()
        before = self.review_path(review_id).read_bytes()
        self.assertEqual(self.start(), review_id)
        self.assertEqual(self.review_path(review_id).read_bytes(), before)
        refused = self.run_cli('start', '--artifact', ARTIFACT, '--retry')
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn('terminal', refused.stderr.lower())
        self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_changed_artifact_creates_a_new_revision_without_rewriting_history(self):
        original_id = self.start()
        self.assign(original_id, 'claude_code')
        before = self.review_path(original_id).read_bytes()
        self.artifact.write_text('# Blueprint\n\nUse a queue instead.\n')
        new_id = self.start()
        self.assertNotEqual(new_id, original_id)
        self.assertEqual(self.read_review(new_id)['round'], 1)
        self.assertEqual(self.review_path(original_id).read_bytes(), before)

    def test_artifact_paths_must_be_regular_confined_non_symlink_files(self):
        outside = self.root.parent / 'outside-blueprint.md'
        outside.write_text('outside\n')
        self.addCleanup(outside.unlink)
        linked = self.root / 'docs/architecture/linked.md'
        linked.symlink_to(self.artifact)
        for value in ('../outside-blueprint.md', str(outside), 'docs/architecture/missing.md', 'docs/architecture/linked.md'):
            with self.subTest(value=value):
                result = self.run_cli('start', '--artifact', value)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('Traceback', result.stderr)
                self.assertNotIn("can't open file", result.stderr)
        self.assertFalse((self.root / '.ai/council/runtime/reviews').exists())

    def test_assign_requires_exact_provider_reviewer_run_and_distinct_real_worktrees(self):
        review_id = self.start()
        claude = self.write_run('claude_code', 'claude')
        codex = self.write_run('codex', 'codex')
        wrong = self.run_cli('assign', '--review', review_id, '--provider', 'codex', '--run', claude['runId'])
        self.assertNotEqual(wrong.returncode, 0)
        self.assertEqual(self.read_review(review_id)['reviewers'][1]['status'], 'pending')
        accepted = self.run_cli('assign', '--review', review_id, '--provider', 'claude_code', '--run', claude['runId'])
        self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
        duplicate_worktree = dict(codex, worktree=claude['worktree'])
        write_record(self.root, duplicate_worktree)
        refused = self.run_cli('assign', '--review', review_id, '--provider', 'codex', '--run', codex['runId'])
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn('separate', refused.stderr.lower())
        self.assertEqual(self.read_review(review_id)['reviewers'][1]['status'], 'pending')

    def test_assign_rejects_unknown_run_and_unconfined_worktree_without_partial_writes(self):
        review_id = self.start()
        before = self.review_path(review_id).read_bytes()
        missing = self.run_cli('assign', '--review', review_id, '--provider', 'codex', '--run', '0' * 64)
        self.assertNotEqual(missing.returncode, 0)
        run = self.write_run('codex', 'outside')
        outside = self.root.parent / f'{self.root.name}-outside-worktree'
        outside.mkdir()
        self.addCleanup(lambda: __import__('shutil').rmtree(outside))
        run['worktree'] = str(outside)
        with self.assertRaises(ValueError):
            write_record(self.root, run)
        self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_record_stores_only_bounded_structured_findings(self):
        review_id = self.start()
        run = self.assign(review_id, 'claude_code')
        result = self.record(review_id, 'claude_code', {
            'status': 'complete',
            'findings': [{
                'id': 'boundary', 'severity': 'high',
                'evidence': '<img src=x onerror=alert(1)> is inert evidence',
                'location': f'{ARTIFACT}:3',
            }],
        })
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        reviewer = self.read_review(review_id)['reviewers'][0]
        self.assertEqual(reviewer['status'], 'complete')
        self.assertEqual(reviewer['runId'], run['runId'])
        self.assertEqual(reviewer['findings'][0], {
            'id': 'boundary', 'severity': 'high',
            'evidence': '<img src=x onerror=alert(1)> is inert evidence',
            'location': f'{ARTIFACT}:3',
        })

    def test_record_rejects_malformed_unassigned_and_transcript_fields_without_writing(self):
        review_id = self.start()
        self.assign(review_id, 'claude_code')
        before = self.review_path(review_id).read_bytes()
        cases = (
            None,
            {'status': 'complete', 'findings': [{'id': 'x'}]},
            {'status': 'complete', 'findings': [], 'prompt': 'do not retain'},
            {'status': 'complete', 'findings': [{'id': 'x', 'severity': 'critical', 'evidence': 'x', 'location': 'https://example.com'}]},
        )
        for payload in cases:
            with self.subTest(payload=payload):
                result = self.record(review_id, 'claude_code', payload)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.review_path(review_id).read_bytes(), before)
        unassigned = self.record(review_id, 'codex', {'status': 'complete', 'findings': []})
        self.assertNotEqual(unassigned.returncode, 0)
        self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_record_failure_and_unavailability_are_not_approval(self):
        review_id = self.start()
        self.assign(review_id, 'claude_code')
        self.assign(review_id, 'codex')
        failed = self.record(review_id, 'claude_code', {'status': 'failed', 'findings': []})
        unavailable = self.record(review_id, 'codex', {'status': 'unavailable', 'findings': []})
        self.assertEqual(failed.returncode, 0, failed.stdout + failed.stderr)
        self.assertEqual(unavailable.returncode, 0, unavailable.stdout + unavailable.stderr)
        record = self.read_review(review_id)
        self.assertEqual([item['status'] for item in record['reviewers']], ['failed', 'unavailable'])
        self.assertEqual(record['synthesis']['status'], 'incomplete')
        self.assertTrue(record['escalation']['required'])
        self.assertIsNone(record['resolution'])

    def test_stale_review_refuses_record_and_preserves_original_evidence(self):
        review_id = self.start()
        self.assign(review_id, 'claude_code')
        before = self.review_path(review_id).read_bytes()
        self.artifact.write_text('# Changed during review\n')
        result = self.record(review_id, 'claude_code', {'status': 'complete', 'findings': []})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('stale', result.stderr.lower())
        self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_two_round_limit_applies_to_each_exact_revision(self):
        first = self.start()
        for provider in ('claude_code', 'codex'):
            self.assign(first, provider)
            self.assertEqual(self.record(first, provider, {'status': 'failed', 'findings': []}).returncode, 0)
        second = self.start('--retry')
        self.assertNotEqual(second, first)
        self.assertEqual(self.read_review(second)['round'], 2)
        for provider in ('claude_code', 'codex'):
            self.assign(second, provider, f'{provider}-second')
            self.assertEqual(self.record(second, provider, {'status': 'unavailable', 'findings': []}).returncode, 0)
        third = self.run_cli('start', '--artifact', ARTIFACT, '--retry')
        self.assertNotEqual(third.returncode, 0)
        self.assertIn('two', third.stderr.lower())
        self.assertTrue(self.review_path(second).exists())

    def complete_review(self):
        review_id = self.start()
        for provider in ('claude_code', 'codex'):
            self.assign(review_id, provider)
            result = self.record(review_id, provider, {
                'status': 'complete',
                'findings': [{
                    'id': 'storage', 'severity': 'high' if provider == 'claude_code' else 'medium',
                    'evidence': f'{provider} storage position',
                    'location': f'{ARTIFACT}:3',
                }],
            })
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return review_id

    def synthesis_input(self, status='complete'):
        return self.write_findings('kimi-synthesis', {
            'status': status,
            'agreement': [],
            'disagreement': [{
                'summary': 'Material disagreement about storage ownership',
                'references': [
                    {'provider': 'claude_code', 'findingId': 'storage'},
                    {'provider': 'codex', 'findingId': 'storage'},
                ],
            }] if status == 'complete' else [],
            'unresolved': [],
        })

    def synthesize(self, review_id, findings=None, provider='kimi_cli'):
        run = self.write_run(provider, 'kimi-synthesis')
        return self.run_cli(
            'synthesize', '--review', review_id, '--run', run['runId'],
            '--findings', findings or self.synthesis_input(),
        )

    def test_synthesis_preserves_disagreement_and_human_resolution_keeps_evidence(self):
        review_id = self.complete_review()
        reviewers_before = self.read_review(review_id)['reviewers']
        synthesized = self.synthesize(review_id)
        self.assertEqual(synthesized.returncode, 0, synthesized.stdout + synthesized.stderr)
        record = self.read_review(review_id)
        self.assertEqual(record['synthesis']['status'], 'complete')
        self.assertEqual(record['synthesis']['runId'], exact_run_id('cao-kimi-synthesis', 'inc-kimi-synthesis'))
        self.assertEqual(record['synthesis']['disagreement'][0]['references'], [
            {'provider': 'claude_code', 'findingId': 'storage'},
            {'provider': 'codex', 'findingId': 'storage'},
        ])
        self.assertTrue(record['escalation']['required'])
        self.assertIsNone(record['resolution'])
        resolved = self.run_cli(
            'resolve', '--review', review_id, '--decision', 'changes-required',
            '--approver', 'human-owner', '--rationale', 'Define storage ownership before implementation',
        )
        self.assertEqual(resolved.returncode, 0, resolved.stdout + resolved.stderr)
        record = self.read_review(review_id)
        self.assertEqual(record['reviewers'], reviewers_before)
        self.assertEqual(record['resolution']['decision'], 'changes-required')
        self.assertEqual(record['resolution']['approver'], 'human-owner')
        self.assertEqual(record['resolution']['rationale'], 'Define storage ownership before implementation')
        self.assertTrue(record['resolution']['resolvedAt'].endswith('Z'))
        self.assertEqual(record['escalation']['status'], 'resolved')

    def test_synthesis_requires_complete_current_reviewers_and_exact_kimi_run(self):
        review_id = self.start()
        self.assign(review_id, 'claude_code')
        self.assertEqual(self.record(review_id, 'claude_code', {'status': 'complete', 'findings': []}).returncode, 0)
        before = self.review_path(review_id).read_bytes()
        missing = self.synthesize(review_id, self.write_findings('empty-synthesis', {
            'status': 'complete', 'agreement': [], 'disagreement': [], 'unresolved': [],
        }))
        self.assertNotEqual(missing.returncode, 0)
        self.assertEqual(self.review_path(review_id).read_bytes(), before)
        self.artifact.write_text('# Complete current revision\n')
        complete_id = self.complete_review()
        wrong_provider = self.synthesize(complete_id, self.synthesis_input(), provider='codex')
        self.assertNotEqual(wrong_provider.returncode, 0)
        self.assertIn('kimi_cli', wrong_provider.stderr)
        self.assertEqual(self.read_review(complete_id)['synthesis']['status'], 'pending')
        self.artifact.write_text('# Stale before synthesis\n')
        stale = self.synthesize(complete_id)
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn('stale', stale.stderr.lower())
        self.assertEqual(self.read_review(complete_id)['synthesis']['status'], 'pending')

    def test_synthesis_rejects_omitted_minority_findings_and_raw_output(self):
        review_id = self.complete_review()
        before = self.review_path(review_id).read_bytes()
        cases = (
            {'status': 'complete', 'agreement': [], 'disagreement': [], 'unresolved': []},
            {'status': 'complete', 'agreement': [], 'disagreement': [], 'unresolved': [], 'rawOutput': 'provider transcript'},
            {'status': 'complete', 'agreement': [], 'disagreement': [{'summary': 'Missing one side', 'references': [{'provider': 'claude_code', 'findingId': 'storage'}]}], 'unresolved': []},
        )
        for payload in cases:
            with self.subTest(payload=payload):
                result = self.synthesize(review_id, self.write_findings('invalid-synthesis', payload))
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('invalid choice', result.stderr)
                self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_provider_failure_after_final_round_remains_unresolved_until_human_decision(self):
        review_id = self.start()
        for provider in ('claude_code', 'codex'):
            self.assign(review_id, provider)
            self.assertEqual(self.record(review_id, provider, {'status': 'failed', 'findings': []}).returncode, 0)
        second = self.start('--retry')
        for provider in ('claude_code', 'codex'):
            self.assign(second, provider, f'{provider}-final')
            self.assertEqual(self.record(second, provider, {'status': 'unavailable', 'findings': []}).returncode, 0)
        before = self.review_path(second).read_bytes()
        refused = self.synthesize(second)
        self.assertNotEqual(refused.returncode, 0)
        self.assertNotIn('invalid choice', refused.stderr)
        self.assertEqual(self.review_path(second).read_bytes(), before)
        record = self.read_review(second)
        self.assertEqual(record['synthesis']['status'], 'incomplete')
        self.assertTrue(record['escalation']['required'])
        self.assertIsNone(record['resolution'])
        for alias in ('kimi_cli', 'Kimi Code', 'Claude Code', 'claude-code'):
            with self.subTest(alias=alias):
                agent = self.run_cli(
                    'resolve', '--review', second, '--decision', 'approved',
                    '--approver', alias, '--rationale', 'Agent cannot approve',
                )
                self.assertNotEqual(agent.returncode, 0)
                self.assertNotIn('invalid choice', agent.stderr)
                self.assertIsNone(self.read_review(second)['resolution'])

    def test_failed_kimi_synthesis_is_explicit_and_escalated(self):
        review_id = self.complete_review()
        result = self.synthesize(review_id, self.synthesis_input(status='failed'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        record = self.read_review(review_id)
        self.assertEqual(record['synthesis']['status'], 'failed')
        self.assertEqual(record['synthesis']['disagreement'], [])
        self.assertTrue(record['escalation']['required'])
        self.assertIsNone(record['resolution'])

    def test_stale_resolution_and_repeat_resolution_preserve_decision_bytes(self):
        review_id = self.complete_review()
        self.assertEqual(self.synthesize(review_id).returncode, 0)
        self.assertEqual(self.run_cli(
            'resolve', '--review', review_id, '--decision', 'approved',
            '--approver', 'human-owner', '--rationale', 'Reviewed exact revision',
        ).returncode, 0)
        before = self.review_path(review_id).read_bytes()
        repeated = self.run_cli(
            'resolve', '--review', review_id, '--decision', 'rejected',
            '--approver', 'other-human', '--rationale', 'Must not replace history',
        )
        self.assertNotEqual(repeated.returncode, 0)
        self.assertEqual(self.review_path(review_id).read_bytes(), before)
        self.artifact.write_text('# Changed before human resolution\n')
        stale = self.run_cli(
            'resolve', '--review', review_id, '--decision', 'approved',
            '--approver', 'human-owner', '--rationale', 'Must not approve stale content',
        )
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn('stale', stale.stderr.lower())
        self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_terminal_reviewer_cannot_be_reassigned_or_erased_without_retry(self):
        review_id = self.start()
        run = self.assign(review_id, 'claude_code')
        repeated = self.run_cli(
            'assign', '--review', review_id, '--provider', 'claude_code', '--run', run['runId'],
        )
        self.assertEqual(repeated.returncode, 0, repeated.stdout + repeated.stderr)
        before_running = self.review_path(review_id).read_bytes()
        self.assertEqual(self.review_path(review_id).read_bytes(), before_running)
        self.assertEqual(self.record(review_id, 'claude_code', {
            'status': 'complete',
            'findings': [{'id': 'keep', 'severity': 'low', 'evidence': 'preserve me', 'location': ARTIFACT}],
        }).returncode, 0)
        before = self.review_path(review_id).read_bytes()
        refused = self.run_cli(
            'assign', '--review', review_id, '--provider', 'claude_code', '--run', run['runId'],
        )
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn('retry', refused.stderr.lower())
        self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_record_revalidates_exact_run_provenance_without_partial_write(self):
        review_id = self.start()
        run = self.assign(review_id, 'claude_code')
        path = self.root / '.ai/council/runtime/runs' / f"{run['runId']}.json"
        original = path.read_bytes()
        for mode in ('missing', 'malformed', 'wrong-provider'):
            with self.subTest(mode=mode):
                before = self.review_path(review_id).read_bytes()
                if mode == 'missing':
                    path.unlink()
                elif mode == 'malformed':
                    path.write_text('{invalid')
                else:
                    tampered = json.loads(original)
                    tampered['provider'] = 'codex'
                    path.write_text(json.dumps(tampered))
                result = self.record(review_id, 'claude_code', {'status': 'complete', 'findings': []})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.review_path(review_id).read_bytes(), before)
                if path.exists():
                    path.unlink()
                path.write_bytes(original)
                path.chmod(0o600)

    def test_terminal_synthesis_and_resolved_records_reject_replacement(self):
        review_id = self.complete_review()
        self.assertEqual(self.synthesize(review_id, self.synthesis_input(status='failed')).returncode, 0)
        before = self.review_path(review_id).read_bytes()
        repeated = self.synthesize(review_id)
        self.assertNotEqual(repeated.returncode, 0)
        self.assertIn('already', repeated.stderr.lower())
        self.assertEqual(self.review_path(review_id).read_bytes(), before)
        self.assertEqual(self.run_cli(
            'resolve', '--review', review_id, '--decision', 'rejected',
            '--approver', 'human-owner', '--rationale', 'Synthesis unavailable',
        ).returncode, 0)
        before = self.review_path(review_id).read_bytes()
        post_resolution = self.synthesize(review_id)
        self.assertNotEqual(post_resolution.returncode, 0)
        self.assertEqual(self.review_path(review_id).read_bytes(), before)

    def test_concurrent_reviewer_transitions_are_serialized_and_keep_both_findings(self):
        from tools import council_review
        self.assertTrue(hasattr(council_review, 'review_lock'), 'review transitions need an interprocess lock')
        review_id = self.start()
        for provider in ('claude_code', 'codex'):
            self.assign(review_id, provider)
            payload = {'status': 'complete', 'findings': [{
                'id': provider.replace('_', '-'), 'severity': 'low',
                'evidence': f'{provider} finding', 'location': ARTIFACT,
            }]}
            self.write_findings(f'{review_id}-{provider}', payload)
        before = self.review_path(review_id).read_bytes()
        with council_review.review_lock(self.root, review_id):
            first = subprocess.Popen([
                sys.executable, str(SCRIPT), '--root', str(self.root), 'record', '--review', review_id,
                '--provider', 'claude_code', '--findings', f'.ai/council/runtime/review-input/{review_id}-claude_code.json',
            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(0.2)
            self.assertIsNone(first.poll())
            self.assertEqual(self.review_path(review_id).read_bytes(), before)
        second = subprocess.Popen([
            sys.executable, str(SCRIPT), '--root', str(self.root), 'record', '--review', review_id,
            '--provider', 'codex', '--findings', f'.ai/council/runtime/review-input/{review_id}-codex.json',
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for process in (first, second):
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, stdout + stderr)
        record = self.read_review(review_id)
        self.assertEqual([item['status'] for item in record['reviewers']], ['complete', 'complete'])
        self.assertEqual([item['findings'][0]['id'] for item in record['reviewers']], ['claude-code', 'codex'])

    def test_start_is_serialized_with_existing_review_transitions(self):
        from tools import council_review
        review_id = self.start()
        self.assign(review_id, 'claude_code')
        self.write_findings(f'{review_id}-claude_code', {
            'status': 'complete',
            'findings': [{'id': 'kept', 'severity': 'high', 'evidence': 'must survive start', 'location': ARTIFACT}],
        })
        before = self.review_path(review_id).read_bytes()
        with council_review.review_lock(self.root, review_id):
            delayed_start = subprocess.Popen([
                sys.executable, str(SCRIPT), '--root', str(self.root), 'start', '--artifact', ARTIFACT,
            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            record = subprocess.Popen([
                sys.executable, str(SCRIPT), '--root', str(self.root), 'record', '--review', review_id,
                '--provider', 'claude_code', '--findings', f'.ai/council/runtime/review-input/{review_id}-claude_code.json',
            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(0.2)
            self.assertIsNone(delayed_start.poll())
            self.assertIsNone(record.poll())
            self.assertEqual(self.review_path(review_id).read_bytes(), before)
        for process in (delayed_start, record):
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, stdout + stderr)
        reviewer = self.read_review(review_id)['reviewers'][0]
        self.assertEqual(reviewer['status'], 'complete')
        self.assertEqual(reviewer['findings'][0]['id'], 'kept')

    def test_cli_reports_aggregate_state_instead_of_first_reviewer_state(self):
        review_id = self.start()
        self.assertEqual(json.loads(self.run_cli('start', '--artifact', ARTIFACT).stdout)['state'], 'pending')
        self.assign(review_id, 'claude_code')
        completed = self.record(review_id, 'claude_code', {'status': 'complete', 'findings': []})
        self.assertEqual(json.loads(completed.stdout)['state'], 'pending')
        self.assign(review_id, 'codex')
        self.assertEqual(json.loads(self.record(review_id, 'codex', {'status': 'complete', 'findings': []}).stdout)['state'], 'awaiting-synthesis')
        synthesis = self.write_findings('clean-synthesis', {
            'status': 'complete', 'agreement': [], 'disagreement': [], 'unresolved': [],
        })
        self.assertEqual(json.loads(self.synthesize(review_id, synthesis).stdout)['state'], 'synthesized')
        resolved = self.run_cli(
            'resolve', '--review', review_id, '--decision', 'approved',
            '--approver', 'human-owner', '--rationale', 'All evidence reviewed',
        )
        self.assertEqual(json.loads(resolved.stdout)['state'], 'resolved:approved')

    def test_tampered_review_schema_is_refused_without_rewriting_it(self):
        review_id = self.start()
        run = self.write_run('codex', 'codex')
        path = self.review_path(review_id)
        record = self.read_review(review_id)
        record['rawTranscript'] = 'not allowed'
        path.write_text(json.dumps(record))
        before = path.read_bytes()
        result = self.run_cli('assign', '--review', review_id, '--provider', 'codex', '--run', run['runId'])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('field', result.stderr.lower())
        self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
