import importlib
import pathlib
import tempfile
import time
import unittest
from unittest import mock


class LifecycleAutomationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_lifecycle'), 'lifecycle module is missing')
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

    def test_implementation_and_review_complete_with_exact_run(self):
        calls = []
        def command(command, issue=None, root=None, change=None, host_runner=None, session=None, reconcile=False):
            calls.append((command, issue, change, session, reconcile))
            return {'state': 'launched', 'runId': 'a' * 64, 'session': session}
        with mock.patch.object(self.model, 'run_command', side_effect=command):
            implemented = self.model.submit_automation(self.root, 'implement', {
                'issue': 'owner/repo#42', 'change': 'add-feature',
            }, 'implement-0001')
            self.wait_for_status(implemented['jobId'], {'completed'})
            reviewed = self.model.submit_automation(self.root, 'review', {
                'issue': 'owner/repo#42', 'change': 'add-feature',
            }, 'review-0001')
            final = self.wait_for_status(reviewed['jobId'], {'completed'})
        self.assertEqual(final['evidence']['runId'], 'a' * 64)
        self.assertEqual([call[0] for call in calls], ['implement', 'review'])
        self.assertEqual(calls[0][1], 'owner/repo#42')
        self.assertEqual(calls[0][2], 'add-feature')

    def test_existing_run_is_not_duplicated(self):
        with mock.patch.object(self.model, 'run_command', return_value={'state': 'already-launched', 'runId': 'a' * 64}) as command:
            record = self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42'}, 'implement-0001')
            self.wait_for_status(record['jobId'], {'completed'})
            repeated = self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42'}, 'implement-0001')
        self.assertEqual(repeated['jobId'], record['jobId'])
        command.assert_called_once()

    def test_idempotent_replay_does_not_start_a_duplicate_worker(self):
        with mock.patch.object(self.model.threading, 'Thread') as thread:
            first = self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42'}, 'implement-0001')
            repeated = self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42'}, 'implement-0001')
        self.assertEqual(repeated['jobId'], first['jobId'])
        self.assertEqual(thread.call_count, 1)
        thread.return_value.start.assert_called_once_with()

    def test_uncertain_launch_preserves_exact_session(self):
        from tools.council_automation import AutomationUncertain
        with mock.patch.object(self.model, 'run_command', side_effect=AutomationUncertain('lost launch', 'council-m5-42-implementer-abcd1234')):
            record = self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42'}, 'implement-0001')
            final = self.wait_for_status(record['jobId'], {'uncertain'})
        self.assertEqual(final['evidence']['session'], 'council-m5-42-implementer-abcd1234')
        self.assertEqual(final['error'], 'lost launch')

    def test_uncertain_automation_recovers_only_exact_original_work(self):
        with mock.patch.object(self.model.threading, 'Thread') as thread:
            original = self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42'}, 'implement-0001')
            self.jobs.transition_job(
                self.root, original['jobId'], 'uncertain', 'uncertain',
                evidence_patch={'session': 'council-m5-42-implementer-abcd1234'}, error='lost launch', lease=original.worker_lease,
            )
            with self.assertRaises(self.jobs.JobError):
                self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#99'}, 'implement-0002')
            recovered = self.model.submit_automation(self.root, 'implement', {
                'issue': 'owner/repo#42', 'recoveryJobId': original['jobId'], 'recoveryKey': 'implement-0001',
            }, 'implement-0002')
        self.assertEqual(recovered['jobId'], original['jobId'])
        self.assertEqual(thread.call_count, 2)
        self.assertEqual(thread.call_args.kwargs['args'][3]['issue'], 'owner/repo#42')

    def test_uncertain_recovery_reuses_generated_session_with_reconciliation(self):
        from tools.council_automation import AutomationUncertain
        session = 'council-m5-42-implementer-abcd1234'
        calls = []
        def command(*args, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise AutomationUncertain('lost launch', session)
            return {'state': 'already-launched', 'runId': 'a' * 64, 'session': session}
        with mock.patch.object(self.model, 'run_command', side_effect=command):
            original = self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42'}, 'implement-0001')
            self.wait_for_status(original['jobId'], {'uncertain'})
            recovered = self.model.submit_automation(self.root, 'implement', {
                'issue': 'owner/repo#42', 'recoveryJobId': original['jobId'], 'recoveryKey': 'implement-0001',
            }, 'implement-0002')
            self.wait_for_status(original['jobId'], {'completed'})
        self.assertEqual(recovered['jobId'], original['jobId'])
        self.assertEqual(calls[1]['session'], session)
        self.assertTrue(calls[1]['reconcile'])

    def test_automation_payload_rejects_unknown_fields(self):
        with self.assertRaises(self.model.AutomationError):
            self.model.submit_automation(self.root, 'implement', {'issue': 'owner/repo#42', 'prompt': 'secret'}, 'implement-0001')


if __name__ == '__main__':
    unittest.main()
