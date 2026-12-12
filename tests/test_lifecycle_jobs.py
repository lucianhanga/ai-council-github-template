import copy
import importlib
import json
import pathlib
import tempfile
import unittest


class LifecycleJobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_jobs'), 'lifecycle job module is missing')
        self.model = importlib.import_module('tools.council_jobs')

    def evidence(self):
        return {'reviewId': 'a' * 64, 'approver': 'human', 'rationale': 'Exact approval'}

    def test_submission_is_bounded_idempotent_and_secret_free(self):
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'bootstrap-run', dict(self.evidence(), prompt='secret prompt'), 'idem-0001')
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'short')
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'x' * 129)
        record = self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'idem-0001')
        self.assertEqual(record['status'], 'accepted')
        self.assertEqual(record['stage'], 'initiated')
        self.assertEqual(record['evidence']['reviewId'], 'a' * 64)
        self.assertNotIn('prompt', json.dumps(record))
        self.assertNotIn('secret', json.dumps(record))
        repeated = self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'idem-0001')
        self.assertEqual(repeated['jobId'], record['jobId'])
        self.assertEqual(len(self.model.load_jobs(self.root)), 1)
        path = self.model.jobs_path(self.root)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)

    def test_active_job_and_idempotency_conflicts_fail_closed(self):
        record = self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'idem-0001')
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'bootstrap-resume', self.evidence(), 'idem-0002')
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'bootstrap-run', {'reviewId': 'b' * 64}, 'idem-0001')
        self.assertEqual(self.model.get_job(self.root, record['jobId'])['status'], 'accepted')

    def test_transitions_and_terminal_states_are_validated(self):
        record = self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'idem-0001')
        running = self.model.transition_job(self.root, record['jobId'], 'running', 'discovery', lease=record.worker_lease)
        self.assertEqual(running['stage'], 'discovery')
        waiting = self.model.transition_job(self.root, record['jobId'], 'waiting-approval', 'awaiting-approval', lease=record.worker_lease)
        self.assertEqual(waiting['status'], 'waiting-approval')
        complete = self.model.transition_job(self.root, record['jobId'], 'completed', 'complete', lease=record.worker_lease)
        self.assertEqual(complete['status'], 'completed')
        with self.assertRaises(self.model.JobError):
            self.model.transition_job(self.root, record['jobId'], 'running', 'discovery', lease=record.worker_lease)
        with self.assertRaises(self.model.JobError):
            self.model.transition_job(self.root, '0' * 32, 'failed', 'synthesis', error='failure')
        with self.assertRaises(self.model.JobError):
            self.model.transition_job(self.root, record['jobId'], 'failed', 'synthesis', error='x' * 501)

    def test_restart_marks_only_active_jobs_uncertain_without_launching(self):
        complete = self.model.submit_job(self.root, 'publish', {'revision': 'abc'}, 'idem-0002')
        self.model.transition_job(self.root, complete['jobId'], 'running', 'publication', lease=complete.worker_lease)
        self.model.transition_job(self.root, complete['jobId'], 'completed', 'complete', lease=complete.worker_lease)
        active = self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'idem-0001')
        recovered = self.model.recover_jobs(self.root)
        self.assertEqual(len(recovered), 2)
        self.assertEqual(self.model.get_job(self.root, active['jobId'])['status'], 'uncertain')
        self.assertEqual(self.model.get_job(self.root, complete['jobId'])['status'], 'completed')
        recovered = self.model.submit_job(
            self.root, 'bootstrap-run', self.evidence(), 'idem-0001', recover_job_id=active['jobId'],
        )
        self.assertEqual(recovered['status'], 'accepted')
        self.model.transition_job(self.root, recovered['jobId'], 'running', 'synthesis', lease=recovered.worker_lease)
        self.model.transition_job(self.root, recovered['jobId'], 'waiting-approval', 'awaiting-approval', lease=recovered.worker_lease)
        waiting = self.model.submit_job(self.root, 'bootstrap-approve', self.evidence(), 'idem-0004')
        self.assertEqual(waiting['status'], 'accepted')

    def test_recovery_requires_original_identity_and_worker_ownership(self):
        original = self.model.submit_job(self.root, 'host-pr-merge', {'number': '83'}, 'old-recovery-0001', worker='host')
        self.model.recover_jobs(self.root, worker='host')
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'host-pr-merge', {'number': '99'}, 'new-recovery-0002', worker='host')
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'host-pr-merge', {'number': '83'}, 'old-recovery-0001', worker='host')
        recovered = self.model.submit_job(
            self.root, 'host-pr-merge', {'number': '83'}, 'old-recovery-0001',
            worker='host', recover_job_id=original['jobId'],
        )
        self.assertEqual(recovered['jobId'], original['jobId'])
        self.assertIsNotNone(recovered.worker_lease)
        replay = self.model.submit_job(
            self.root, 'host-pr-merge', {'number': '83'}, 'old-recovery-0001',
            worker='host', recover_job_id=original['jobId'],
        )
        self.assertIsNone(replay.worker_lease)

    def test_dashboard_recovery_preserves_host_worker(self):
        record = self.model.submit_job(self.root, 'host-publish', {'revision': 'abc'}, 'publish-0001', worker='host')
        self.model.transition_job(self.root, record['jobId'], 'running', 'publication', worker='host', lease=record.worker_lease)
        recovered = self.model.recover_jobs(self.root, worker='dashboard')
        self.assertEqual(recovered[0]['status'], 'running')
        recovered = self.model.recover_jobs(self.root, worker='host')
        self.assertEqual(recovered[0]['status'], 'uncertain')

    def test_hundredth_history_is_pruned_atomically(self):
        for index in range(100):
            record = self.model.submit_job(self.root, 'publish', {'revision': str(index)}, f'job-{index:04d}')
            self.model.transition_job(self.root, record['jobId'], 'running', 'publication', lease=record.worker_lease)
            self.model.transition_job(self.root, record['jobId'], 'completed', 'complete', lease=record.worker_lease)
        latest = self.model.submit_job(self.root, 'publish', {'revision': 'latest'}, 'job-0100')
        self.assertEqual(latest['status'], 'accepted')
        records = self.model.load_jobs(self.root)
        self.assertEqual(len(records), 100)
        self.assertEqual(records[-1]['evidence']['revision'], 'latest')
        self.assertEqual(self.model.recover_jobs(self.root)[-1]['status'], 'uncertain')

    def test_restart_preserves_waiting_approval(self):
        record = self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'idem-0001')
        self.model.transition_job(self.root, record['jobId'], 'running', 'synthesis', lease=record.worker_lease)
        self.model.transition_job(self.root, record['jobId'], 'waiting-approval', 'awaiting-approval', lease=record.worker_lease)
        self.model.recover_jobs(self.root)
        self.assertEqual(self.model.get_job(self.root, record['jobId'])['status'], 'waiting-approval')

    def test_lifecycle_events_track_transitions_recovery_and_bounds(self):
        record = self.model.submit_job(self.root, 'bootstrap-run', {'name': 'Post-it'}, 'events-0001')
        self.assertEqual(record['events'][0]['kind'], 'submission')
        self.model.transition_job(self.root, record['jobId'], 'running', 'discovery', lease=record.worker_lease)
        self.model.recover_jobs(self.root, worker='dashboard')
        recovered = self.model.submit_job(
            self.root, 'bootstrap-run', {'name': 'Post-it'}, 'events-0001', recover_job_id=record['jobId'],
        )
        self.assertIn('restart', [event['kind'] for event in recovered['events']])
        self.assertIn('recovery', [event['kind'] for event in recovered['events']])
        current = self.model.transition_job(self.root, record['jobId'], 'running', 'synthesis', lease=recovered.worker_lease)
        for _ in range(60):
            current = self.model.transition_job(
                self.root, record['jobId'], 'failed', 'failed', error='provider failed', lease=recovered.worker_lease,
            )
            current = self.model.transition_job(self.root, record['jobId'], 'running', 'retry', lease=recovered.worker_lease)
        self.assertLessEqual(len(current['events']), 50)
        self.assertEqual(current['events'][-1]['status'], 'running')
        self.assertEqual(current['events'][-1]['stage'], 'retry')
        self.assertNotIn('provider failed', json.dumps(current['events']))

    def test_legacy_job_events_normalize_without_rewriting_store(self):
        record = self.model.submit_job(self.root, 'bootstrap-run', {'name': 'Legacy'}, 'legacy-0001')
        path = self.model.jobs_path(self.root)
        payload = json.loads(path.read_text())
        payload[0].pop('events', None)
        path.write_text(json.dumps(payload))
        before = path.read_bytes()
        loaded = self.model.load_jobs(self.root)[0]
        self.assertEqual(len(loaded['events']), 1)
        self.assertEqual(loaded['events'][0]['kind'], 'observed')
        self.assertEqual(path.read_bytes(), before)
        payload[0]['events'] = [{'at': loaded['createdAt'], 'status': 'accepted', 'stage': 'initiated', 'kind': 'observed', 'prompt': 'forbidden'}]
        path.write_text(json.dumps(payload))
        with self.assertRaises(self.model.JobError):
            self.model.load_jobs(self.root)

    def test_lifecycle_events_expose_bounded_public_evidence_references(self):
        record = self.model.submit_job(self.root, 'bootstrap-run', {'name': 'Post-it'}, 'event-evidence-0001')
        running = self.model.transition_job(
            self.root, record['jobId'], 'running', 'implementation',
            evidence_patch={'runId': 'b' * 64}, lease=record.worker_lease,
        )
        self.assertEqual(running['events'][-1]['evidenceRef'], f"runId:{'b' * 64}")
        running['events'][-1]['evidenceRef'] = 'prompt:forbidden raw prompt'
        with self.assertRaises(self.model.JobError):
            self.model.validate_job(running)

    def test_read_model_isolates_malformed_jobs_while_mutations_fail_closed(self):
        first = self.model.submit_job(self.root, 'publish', {'revision': 'one'}, 'read-valid-0001')
        self.model.transition_job(self.root, first['jobId'], 'running', 'publication', lease=first.worker_lease)
        first = self.model.transition_job(self.root, first['jobId'], 'completed', 'complete', lease=first.worker_lease)
        second = self.model.submit_job(self.root, 'publish', {'revision': 'two'}, 'read-invalid-0002')
        path = self.model.jobs_path(self.root)
        payload = json.loads(path.read_text())
        payload[1]['events'] = [{'at': second['createdAt'], 'status': 'accepted', 'stage': 'initiated', 'kind': 'submission', 'prompt': 'forbidden'}]
        path.write_text(json.dumps(payload))
        before = path.read_bytes()
        with self.assertRaises(self.model.JobError):
            self.model.load_jobs(self.root)
        records, errors = self.model.load_jobs_for_read(self.root)
        self.assertEqual([record['jobId'] for record in records], [first['jobId']])
        self.assertEqual(errors, [{'index': 1, 'error': 'Invalid lifecycle job record'}])
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'publish', {'revision': 'three'}, 'read-mutation-0003')
        self.assertEqual(path.read_bytes(), before)

    def test_aggregate_event_history_prunes_deterministically_and_preserves_terminal_writes(self):
        template = self.model.submit_job(self.root, 'publish', {'revision': 'x' * 512}, 'base-job-0001')
        records = []
        for index in range(self.model.MAX_JOBS):
            record = copy.deepcopy(template)
            record['jobId'] = f'{index:032x}'
            record['idempotencyKey'] = f'job-{index:04d}'
            record['leaseHash'] = self.model.lease_hash(f'lease-{index}')
            record['requestHash'] = self.model.request_hash(record['type'], record['requestEvidence'], record['worker'])
            events = []
            for event_index in range(self.model.MAX_EVENTS):
                events.append({
                    'at': record['createdAt'], 'status': 'accepted', 'stage': 'initiated',
                    'kind': 'latest' if event_index == self.model.MAX_EVENTS - 1 else 'observed',
                    'evidenceRef': f"runId:{'y' * 512}",
                })
            record['events'] = events
            self.model.validate_job(record)
            records.append(record)
        self.assertGreater(len(json.dumps(records).encode()), self.model.MAX_STORE_BYTES)
        unpruned = copy.deepcopy(records)
        self.model.write_jobs_unlocked(self.root, records)
        path = self.model.jobs_path(self.root)
        first_bytes = path.read_bytes()
        self.model.write_jobs_unlocked(self.root, copy.deepcopy(unpruned))
        self.assertEqual(path.read_bytes(), first_bytes)
        self.assertLessEqual(path.stat().st_size, self.model.MAX_STORE_BYTES)
        stored = self.model.load_jobs(self.root)
        self.assertEqual(len(stored), self.model.MAX_JOBS)
        self.assertTrue(all(1 <= len(record['events']) <= self.model.MAX_EVENTS for record in stored))
        self.assertTrue(all(record['events'][-1]['kind'] == 'latest' for record in stored))
        active_id = f'{self.model.MAX_JOBS - 1:032x}'
        running = self.model.transition_job(
            self.root, active_id, 'running', 'publication', lease=f'lease-{self.model.MAX_JOBS - 1}',
        )
        self.assertEqual(running['status'], 'running')
        completed = self.model.transition_job(
            self.root, active_id, 'completed', 'complete', lease=f'lease-{self.model.MAX_JOBS - 1}',
        )
        self.assertEqual(completed['status'], 'completed')
        self.assertEqual(completed['events'][-1]['kind'], 'transition')
        self.assertLessEqual(path.stat().st_size, self.model.MAX_STORE_BYTES)

    def test_malformed_store_fails_closed_without_overwriting(self):
        path = self.model.jobs_path(self.root)
        path.parent.mkdir(parents=True)
        path.write_text('{invalid')
        before = path.read_bytes()
        with self.assertRaises(self.model.JobError):
            self.model.load_jobs(self.root)
        with self.assertRaises(self.model.JobError):
            self.model.submit_job(self.root, 'bootstrap-run', self.evidence(), 'idem-0001')
        self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
