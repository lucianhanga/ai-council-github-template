import importlib
import pathlib
import tempfile
import time
import unittest
from unittest import mock


class LifecycleBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_lifecycle'), 'lifecycle bootstrap module is missing')
        self.model = importlib.import_module('tools.council_lifecycle')
        from tools import council_jobs
        self.jobs = council_jobs

    def wait_for_status(self, job_id, statuses):
        for _ in range(100):
            record = self.jobs.get_job(self.root, job_id)
            if record['status'] in statuses:
                return record
            time.sleep(0.01)
        self.fail(f'job did not reach {statuses}: {record}')

    def test_bootstrap_run_is_background_idempotent_and_waits_for_approval(self):
        calls = []
        def inception(root, name=None, description=None, reconcile=False):
            calls.append((root, name, description, reconcile))
            return {'stage': 'awaiting-approval', 'reviewId': 'a' * 64, 'sessions': {}, 'runs': {}}
        with mock.patch.object(self.model, 'prepare_bootstrap_worktree', return_value=self.root.resolve()), \
                mock.patch.object(self.model, 'run_inception', side_effect=inception):
            record = self.model.submit_bootstrap(self.root, 'run', {
                'name': 'Post-it Wall', 'description': 'A local note wall',
            }, 'run-0001')
            self.assertEqual(record['status'], 'accepted')
            final = self.wait_for_status(record['jobId'], {'waiting-approval'})
            repeated = self.model.submit_bootstrap(self.root, 'run', {
                'name': 'Post-it Wall', 'description': 'A local note wall',
            }, 'run-0001')
        self.assertEqual(repeated['jobId'], record['jobId'])
        self.assertEqual(final['evidence']['reviewId'], 'a' * 64)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], 'Post-it Wall')
        self.assertEqual(calls[0][2], 'A local note wall')

    def test_idempotent_replay_does_not_start_a_duplicate_worker(self):
        with mock.patch.object(self.model.threading, 'Thread') as thread:
            first = self.model.submit_bootstrap(self.root, 'run', {
                'name': 'Post-it Wall', 'description': 'A local note wall',
            }, 'run-0001')
            repeated = self.model.submit_bootstrap(self.root, 'run', {
                'name': 'Post-it Wall', 'description': 'A local note wall',
            }, 'run-0001')
        self.assertEqual(repeated['jobId'], first['jobId'])
        self.assertEqual(thread.call_count, 1)
        thread.return_value.start.assert_called_once_with()

    def test_uncertain_resume_reuses_original_job_evidence_and_key(self):
        with mock.patch.object(self.model.threading, 'Thread') as thread:
            original = self.model.submit_bootstrap(self.root, 'run', {
                'name': 'Post-it Wall', 'description': 'A local note wall',
            }, 'run-0001')
            self.jobs.recover_jobs(self.root, worker='dashboard')
            with self.assertRaises(self.jobs.JobError):
                self.model.submit_bootstrap(self.root, 'resume', {}, 'resume-0001')
            recovered = self.model.submit_bootstrap(self.root, 'resume', {
                'recoveryJobId': original['jobId'],
                'recoveryKey': 'run-0001',
                'recoveryEvidence': original['requestEvidence'],
            }, 'resume-0001')
        self.assertEqual(recovered['jobId'], original['jobId'])
        self.assertEqual(thread.call_count, 2)
        self.assertEqual(thread.call_args.kwargs['target'].__name__, 'execute_bootstrap_job')
        self.assertEqual(thread.call_args.kwargs['args'][2], 'resume')
        self.assertEqual(thread.call_args.kwargs['args'][3], {})

    def test_resume_reconcile_and_approval_use_exact_evidence(self):
        def inception(root, name=None, description=None, reconcile=False):
            self.assertTrue(reconcile)
            return {'stage': 'awaiting-approval', 'reviewId': 'a' * 64, 'sessions': {}, 'runs': {}}
        with mock.patch.object(self.model, 'prepare_bootstrap_worktree', return_value=self.root.resolve()), \
                mock.patch.object(self.model, 'run_inception', side_effect=inception), \
                mock.patch.object(self.model, 'approve_architecture') as approve, \
                mock.patch.object(self.model, 'generate_plan', return_value={'stage': 'complete'}):
            resumed = self.model.submit_bootstrap(self.root, 'reconcile', {}, 'resume-0001')
            self.wait_for_status(resumed['jobId'], {'waiting-approval'})
            approved = self.model.submit_bootstrap(self.root, 'approve', {
                'reviewId': 'a' * 64, 'approver': 'human', 'rationale': 'Reviewed exact evidence',
            }, 'approve-0001')
            final = self.wait_for_status(approved['jobId'], {'completed'})
        self.assertEqual(final['stage'], 'complete')
        approve.assert_called_once_with(self.root.resolve(), 'a' * 64, 'human', 'Reviewed exact evidence', False)

    def test_canonical_bootstrap_failure_is_finalized_and_evidence_is_secret_free(self):
        from tools.council_bootstrap import BootstrapError, load_state, new_state, write_state
        write_state(self.root, new_state('Post-it Wall', 'sensitive description'))
        with mock.patch.object(self.model, 'prepare_bootstrap_worktree', return_value=self.root.resolve()), \
                mock.patch.object(self.model, 'run_inception', side_effect=BootstrapError('Provider reported a failed result')):
            record = self.model.submit_bootstrap(self.root, 'run', {
                'name': 'Post-it Wall', 'description': 'sensitive description',
            }, 'run-0001')
            final = self.wait_for_status(record['jobId'], {'failed'})
        state = load_state(self.root)
        self.assertEqual(state['status'], 'failed')
        self.assertEqual(state['error'], 'Provider reported a failed result')
        self.assertEqual(final['error'], 'Provider reported a failed result')
        self.assertNotIn('sensitive description', self.jobs.jobs_path(self.root).read_text())

    def test_provider_failure_is_bounded_and_does_not_claim_completion(self):
        from tools.council_bootstrap import BootstrapError
        with mock.patch.object(self.model, 'prepare_bootstrap_worktree', return_value=self.root.resolve()), \
                mock.patch.object(self.model, 'run_inception', side_effect=BootstrapError('Provider reported a failed result')):
            record = self.model.submit_bootstrap(self.root, 'resume', {}, 'resume-0001')
            final = self.wait_for_status(record['jobId'], {'failed'})
        self.assertEqual(final['error'], 'Provider reported a failed result')
        self.assertNotEqual(final['stage'], 'complete')


if __name__ == '__main__':
    unittest.main()
