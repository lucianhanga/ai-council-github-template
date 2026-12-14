import contextlib
import json
import os
import pathlib
import tempfile
import threading
import unittest

from tools import council_github_lifecycle as lifecycle


class LifecycleTestCase(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = pathlib.Path(self.temporary.name)
        self.repository = 'owner/name'
        self.stable_key = 'feature-one'
        self.identity = {
            'number': 7, 'id': 70, 'nodeId': 'I_7',
            'url': 'https://github.com/owner/name/issues/7',
            'contentHash': 'b' * 64, 'milestoneNumber': None,
        }

    def handoff(self, revision=None, status='complete'):
        return {
            'repository': self.repository,
            'stableKey': self.stable_key,
            'publicationRevision': revision or 'a' * 64,
            'issue': dict(self.identity),
            'publicationStatus': status,
        }

    def journal(self):
        return lifecycle.new_lifecycle_journal(self.handoff())

    def test_operation_scope_rejects_unknown_repository_routes_and_credentials(self):
        lifecycle.validate_operation(self.repository, 'issue-close', {'issue': 7}, configured_repository=self.repository)
        lifecycle.validate_operation(self.repository, 'issue-comment', {'issue': 7, 'body': 'Use owner/other and token text as data'}, configured_repository=self.repository)
        for repository, operation, payload in (
            ('owner/other', 'issue-close', {'issue': 7}),
            (self.repository, 'merge', {'issue': 7}),
            (self.repository, 'issue-close', {'issue': 7, 'route': '/repos/owner/other'}),
            (self.repository, 'issue-close', {'issue': 7, 'credential': 'value'}),
            (self.repository, 'issue-close', {'issue': 7, 'nested': {'authorization': 'value'}}),
            (self.repository, 'issue-comment', {'issue': 7, 'body': 9}),
        ):
            with self.subTest(repository=repository, operation=operation, payload=payload):
                with self.assertRaises(lifecycle.LifecycleError):
                    lifecycle.validate_operation(repository, operation, payload, configured_repository=self.repository)

    def test_publication_handoff_uses_complete_current_journal_and_lock_order(self):
        events = []
        journal = {'status': 'complete', 'revision': 'a' * 64, 'items': {self.stable_key: dict(self.identity)}}
        @contextlib.contextmanager
        def publication_lock(root):
            events.append('publication-lock-start')
            yield
            events.append('publication-lock-end')
        def loader(root, repository):
            events.append('publication-load')
            return {'revision': 'a' * 64}, journal
        result = lifecycle.verify_publication_handoff(
            self.root, self.repository, self.stable_key,
            loader=loader, publication_lock=publication_lock,
        )
        self.assertEqual(result, self.handoff())
        self.assertEqual(events, ['publication-lock-start', 'publication-load', 'publication-lock-end'])
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.verify_publication_handoff(
                self.root, self.repository, 'missing', loader=loader, publication_lock=publication_lock,
            )

    def test_handoff_rejects_incomplete_or_mismatched_publication(self):
        for revision, status in (('b' * 64, 'complete'), ('a' * 64, 'in-progress')):
            journal = {'status': status, 'revision': revision, 'items': {self.stable_key: dict(self.identity)}}
            with self.subTest(revision=revision, status=status):
                with self.assertRaises(lifecycle.LifecycleError):
                    lifecycle.verify_publication_handoff(self.root, self.repository, self.stable_key, loader=lambda *args: ({'revision': 'a' * 64}, journal), publication_lock=contextlib.nullcontext)

    def test_journal_round_trip_order_compaction_and_secret_rejection(self):
        record = self.journal()
        for phase in lifecycle.PHASES[1:]:
            lifecycle.advance_lifecycle_journal(record, phase, {phase: phase})
            lifecycle.advance_lifecycle_journal(record, phase, {phase: phase})
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.advance_lifecycle_journal(record, 'planned')
        lifecycle.write_lifecycle_journal(self.root, record)
        loaded = lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        self.assertEqual(loaded['phase'], 'complete')
        self.assertEqual(loaded['status'], 'complete')
        for _ in range(110):
            loaded['transitions'].append(dict(loaded['transitions'][-1]))
        lifecycle.write_lifecycle_journal(self.root, loaded)
        compacted = lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        self.assertLessEqual(len(compacted['transitions']), lifecycle.MAX_TRANSITIONS)
        secret = self.journal()
        secret['accepted']['nested'] = {'authorization': 'value'}
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.write_lifecycle_journal(self.root, secret)

    def test_malformed_symlinked_and_wrong_mode_journals_fail_closed(self):
        record = self.journal()
        lifecycle.write_lifecycle_journal(self.root, record)
        path = lifecycle.lifecycle_journal_path(self.root, self.repository, self.stable_key)
        path.chmod(0o644)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        path.chmod(0o600)
        path.write_text('{not-json')
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        path.unlink()
        path.symlink_to(self.root / 'elsewhere.json')
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)

    def test_locks_serialize_same_item(self):
        events = []
        first_acquired = threading.Event()
        second_acquired = threading.Event()
        def first():
            with lifecycle.lifecycle_locks(self.root, self.repository, self.stable_key):
                events.append('first-start')
                first_acquired.set()
                second_acquired.wait(2)
                events.append('first-end')
        def second():
            first_acquired.wait(2)
            with lifecycle.lifecycle_locks(self.root, self.repository, self.stable_key):
                events.append('second')
                second_acquired.set()
        one = threading.Thread(target=first)
        two = threading.Thread(target=second)
        one.start()
        two.start()
        one.join(3)
        two.join(3)
        self.assertFalse(one.is_alive() or two.is_alive())
        self.assertEqual(events, ['first-start', 'first-end', 'second'])

    def test_uncertain_error_is_sanitized_and_recoverable(self):
        record = self.journal()
        lifecycle.record_lifecycle_error(record, 'uncertain', 'transport-uncertain')
        self.assertEqual(record['status'], 'uncertain')
        self.assertEqual(record['error'], 'transport-uncertain')
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.record_lifecycle_error(record, 'uncertain', 'raw authorization header')
        recovered = lifecycle.recover_lifecycle_journal(record)
        self.assertEqual(recovered['status'], 'running')
        self.assertIsNone(recovered['error'])

    def test_handoff_can_be_loaded_without_changing_publication(self):
        record = self.journal()
        lifecycle.write_lifecycle_journal(self.root, record)
        path = lifecycle.lifecycle_journal_path(self.root, self.repository, self.stable_key)
        before = path.read_bytes()
        self.assertEqual(lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)['stableKey'], self.stable_key)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(oct(path.stat().st_mode & 0o777), '0o600')
        self.assertEqual(oct(path.parent.stat().st_mode & 0o777), '0o700')


if __name__ == '__main__':
    unittest.main()
