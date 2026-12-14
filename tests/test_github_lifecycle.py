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


class FakeIssueTransport:
    def __init__(self, issue):
        self.issue = json.loads(json.dumps(issue))
        self.comments = []
        self.calls = []
        self.fail_once = False

    def __call__(self, method, path, payload=None, credential=None):
        if credential != 'ghs_issue_test':
            raise AssertionError('Unexpected credential')
        self.calls.append((method, path, payload))
        issue_path = '/repos/owner/name/issues/7'
        if path == issue_path and method == 'GET':
            return json.loads(json.dumps(self.issue))
        if path == issue_path and method == 'PATCH':
            changes = json.loads(json.dumps(payload))
            if 'labels' in changes:
                changes['labels'] = [{'name': label} for label in changes['labels']]
            if changes.get('milestone') is not None:
                changes['milestone'] = {'number': changes['milestone']}
            self.issue.update(changes)
            if self.fail_once:
                self.fail_once = False
                from tools import council_github_app
                raise council_github_app.AppError('lost mutation response')
            return json.loads(json.dumps(self.issue))
        if path == '/repos/owner/name/issues/7/comments' and method == 'POST':
            comment = {
                'id': 700 + len(self.comments) + 1,
                'node_id': f'IC_{len(self.comments) + 1}',
                'body': payload['body'],
                'html_url': f'https://github.com/owner/name/issues/7#issuecomment-{700 + len(self.comments) + 1}',
            }
            self.comments.append(comment)
            if self.fail_once:
                self.fail_once = False
                from tools import council_github_app
                raise council_github_app.AppError('lost comment response')
            return dict(comment)
        if path.startswith('/repos/owner/name/issues/7/comments?') and method == 'GET':
            return json.loads(json.dumps(self.comments))
        raise AssertionError((method, path))


class IssueLifecycleTests(LifecycleTestCase):
    def setUp(self):
        super().setUp()
        self.remote = {
            'id': 70, 'number': 7, 'node_id': 'I_7', 'title': 'Feature one',
            'state': 'open', 'html_url': 'https://github.com/owner/name/issues/7',
            'body': 'Approved body', 'labels': [], 'milestone': None,
        }
        from tools import council_publish
        self.identity = council_publish.issue_identity(self.remote)
        self.plan = {'revision': 'a' * 64}
        self.publication = {'status': 'complete', 'revision': 'a' * 64, 'items': {self.stable_key: dict(self.identity)}}
        self.loader = lambda *args: (self.plan, self.publication)
        self.transport = FakeIssueTransport(self.remote)
        self.credential_operations = []

    def factory(self, repository, operation, **kwargs):
        self.credential_operations.append(operation)
        return {'value': 'ghs_issue_test', 'repository': repository}

    def execute(self, operation, payload):
        return lifecycle.execute_issue_operation(
            self.root, self.repository, self.stable_key, operation, payload,
            transport=self.transport, handoff_loader=self.loader, credential_factory=self.factory,
        )

    def test_close_reopen_comment_labels_and_milestone_are_recoverable(self):
        closed = self.execute('issue-close', {'issue': 7})
        self.assertEqual(closed['state'], 'closed')
        self.execute('issue-close', {'issue': 7})
        self.assertEqual(len([call for call in self.transport.calls if call[0] == 'PATCH']), 1)
        self.execute('issue-reopen', {'issue': 7})
        self.execute('issue-comment', {'issue': 7, 'body': 'Approved progress'})
        self.execute('issue-labels', {'issue': 7, 'labels': ['council', 'feature']})
        result = self.execute('issue-milestone', {'issue': 7, 'milestone': 3})
        self.assertEqual(result['milestoneNumber'], 3)
        self.assertEqual(self.credential_operations.count('issue-read'), 6)
        self.assertEqual(self.credential_operations.count('issue-write'), 5)
        record = lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        self.assertEqual(record['phase'], 'publication-verified')
        self.assertEqual(record['accepted']['issueLifecycle']['milestoneNumber'], 3)
        self.assertEqual(record['accepted']['comment']['id'], 701)

    def test_human_edit_recreated_and_later_publication_conflict_stop_mutation(self):
        self.transport.issue['id'] = 999
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute('issue-close', {'issue': 7})
        self.transport.issue['id'] = 70
        self.transport.issue['title'] = 'Human edited title'
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute('issue-close', {'issue': 7})
        self.publication['revision'] = 'b' * 64
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute('issue-close', {'issue': 7})
        self.assertFalse([call for call in self.transport.calls if call[0] in ('PATCH', 'POST')])
        self.assertEqual(self.credential_operations, ['issue-read', 'issue-read'])

    def test_lost_close_and_comment_responses_reconcile_without_duplicates(self):
        self.transport.fail_once = True
        result = self.execute('issue-close', {'issue': 7})
        self.assertEqual(result['state'], 'closed')
        self.transport.fail_once = True
        comment = self.execute('issue-comment', {'issue': 7, 'body': 'Exactly once'})
        self.assertEqual(comment['id'], 701)
        self.assertEqual(len([call for call in self.transport.calls if call[0] == 'PATCH']), 1)
        self.assertEqual(len([call for call in self.transport.calls if call[0] == 'POST']), 1)
        self.assertEqual(len(self.transport.comments), 1)

    def test_reopen_requires_closed_issue_and_invalid_scope_precedes_transport(self):
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute('issue-reopen', {'issue': 7})
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.execute_issue_operation(
                self.root, 'owner/other', self.stable_key, 'issue-close', {'issue': 7},
                configured_repository=self.repository, transport=self.transport,
                handoff_loader=self.loader, credential_factory=self.factory,
            )
        self.assertEqual(self.credential_operations, ['issue-read'])
        self.assertEqual(len(self.transport.calls), 1)

    def test_malformed_remote_response_fails_sanitized(self):
        def malformed(method, path, payload=None, credential=None):
            return []
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.execute_issue_operation(
                self.root, self.repository, self.stable_key, 'issue-close', {'issue': 7},
                transport=malformed, handoff_loader=self.loader, credential_factory=self.factory,
            )


if __name__ == '__main__':
    unittest.main()
