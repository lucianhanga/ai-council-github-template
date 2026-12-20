import contextlib
import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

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

    def test_lock_order_is_publication_then_lifecycle(self):
        events = []
        @contextlib.contextmanager
        def publication(root):
            events.append('publication-start')
            yield
            events.append('publication-end')
        @contextlib.contextmanager
        def lifecycle_lock(root, repository, key):
            events.append('lifecycle-start')
            yield
            events.append('lifecycle-end')
        with mock.patch.object(lifecycle, 'publication_lock_context', publication), mock.patch.object(lifecycle, 'lifecycle_locks', lifecycle_lock):
            with lifecycle.ordered_lifecycle_locks(self.root, self.repository, self.stable_key):
                events.append('operation')
        self.assertEqual(events, ['publication-start', 'lifecycle-start', 'operation', 'lifecycle-end', 'publication-end'])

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
        secret = self.journal()
        secret['accepted']['note'] = 'ghp_example_secret_value'
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.write_lifecycle_journal(self.root, secret)
        malformed = self.journal()
        malformed['accepted']['review'] = {'runId': 'b' * 64, 'role': 'reviewer', 'commit': 'c' * 64, 'tree': 'd' * 64, 'quality': {'status': 'passed', 'check': 'quality-gate', 'headSha': 'c' * 64, 'unexpected': 'value'}}
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.write_lifecycle_journal(self.root, malformed)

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
        self.blockers = set()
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
            import re
            page = int(re.search(r'[?&]page=(\d+)', path).group(1)) if 'page=' in path else 1
            return json.loads(json.dumps(self.comments[(page - 1) * 100:page * 100]))
        if path.startswith('/repos/owner/name/issues/7/dependencies/blocked_by?') and method == 'GET':
            return [json.loads(json.dumps(self.issue))] if self.blockers else []
        if path == '/repos/owner/name/issues/7/dependencies/blocked_by' and method == 'POST':
            self.blockers.add(payload['issue_id'])
            return json.loads(json.dumps(self.issue))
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

    def test_human_label_edit_conflicts_before_mutation(self):
        self.execute('issue-close', {'issue': 7})
        self.transport.issue['labels'] = [{'name': 'human-edit'}]
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute('issue-reopen', {'issue': 7})
        self.assertEqual(len([call for call in self.transport.calls if call[0] == 'PATCH']), 1)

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

    def test_lost_comment_reconciles_by_marker_after_page_one(self):
        self.transport.comments = [{
            'id': index, 'node_id': f'IC_{index}', 'body': 'Exactly once',
            'html_url': f'https://github.com/owner/name/issues/7#issuecomment-{index}',
        } for index in range(1, 101)]
        self.transport.fail_once = True
        result = self.execute('issue-comment', {'issue': 7, 'body': 'Exactly once'})
        self.assertEqual(result['id'], 801)
        self.execute('issue-comment', {'issue': 7, 'body': 'Exactly once'})
        self.assertEqual(len(self.transport.comments), 101)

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


class FakeProjectTransport:
    def __init__(self):
        self.items = set()
        self.values = {}
        self.calls = []
        self.fail_once = False

    @staticmethod
    def respond(data, scope):
        return {'payload': {'data': data}, 'headers': {'X-OAuth-Scopes': scope}}

    def __call__(self, method, path, payload=None, credential=None):
        self.calls.append((method, path, payload, credential))
        scope = 'read:project' if credential == 'project-read-token' else 'project'
        if path != '/graphql':
            raise AssertionError(path)
        query = payload['query']
        variables = payload['variables']
        if query.count('{') != query.count('}'):
            return {'payload': {'errors': [{'message': 'Malformed GraphQL document'}]}, 'headers': {'X-OAuth-Scopes': scope}}
        if 'content { id }' in query:
            return {'payload': {'errors': [{'message': 'Selections cannot be made directly on unions'}]}, 'headers': {'X-OAuth-Scopes': scope}}
        if 'CouncilProjectMembership' in query:
            items = {
                'pageInfo': {'hasNextPage': False, 'endCursor': None},
                'nodes': [{'id': 'item-1', 'content': {'id': value}} for value in sorted(self.items)],
            }
            return self.respond({'node': {'items': items}}, scope)
        if 'updateProjectV2ItemFieldValue' in query:
            self.values[variables['fieldId']] = [{'field': {'id': variables['fieldId']}, **variables['value']}]
            if self.fail_once:
                self.fail_once = False
                from tools import council_project_credentials
                raise council_project_credentials.ProjectCredentialError('lost Project mutation')
            updated = {'projectV2Item': {'id': variables['itemId']}}
            return self.respond({'updateProjectV2ItemFieldValue': updated}, scope)
        if 'CouncilProjectField' in query:
            field = {
                'id': variables['fieldId'],
                'options': [{'id': 'opt-t', 'name': 'Todo'}],
                'configuration': {'iterations': [{'id': 'iter-1', 'title': 'Iteration 1'}]},
            }
            return self.respond({'node': field}, scope)
        if 'CouncilProjectItem' in query:
            item = {'id': 'item-1', 'fieldValues': {'nodes': self.values.get('F_status', [])}}
            return self.respond({'node': item}, scope)
        if 'addProjectV2ItemById' in query:
            self.items.add(variables['contentId'])
            if self.fail_once:
                self.fail_once = False
                from tools import council_project_credentials
                raise council_project_credentials.ProjectCredentialError('lost Project mutation')
            created = {'addProjectV2ItemById': {'item': {'id': 'item-1'}}}
            return self.respond(created, scope)
        raise AssertionError(query)


class ProjectLifecycleTests(IssueLifecycleTests):
    def setUp(self):
        super().setUp()
        self.config = {
            'repository': 'owner/name',
            'project': {'ownerType': 'user', 'owner': 'owner', 'number': 7, 'id': 'P_1'},
            'fields': {
                'status': {'id': 'F_status', 'categories': {'todo': ['opt-t']}},
                'iteration': {'id': 'F_iter'},
                'priority': {'id': 'F_priority'},
                'estimate': {'id': 'F_estimate'},
            },
        }
        self.project_transport = FakeProjectTransport()
        self.project_roles = []

    def project_loader(self, role, config, **kwargs):
        self.project_roles.append(role)
        return {'value': f'{role}-token', 'source': 'project-pat'}

    def execute_project(self, operation, payload):
        return lifecycle.execute_project_operation(
            self.root, self.repository, self.stable_key, operation, payload, self.config,
            transport=self.project_transport, handoff_loader=self.loader,
            project_credential_loader=self.project_loader,
            issue_credential_factory=self.factory, issue_transport=self.transport,
        )

    def test_project_insert_is_idempotent_and_recovers_lost_response(self):
        self.project_transport.fail_once = True
        result = self.execute_project('project-insert', {'issue': 7})
        self.assertEqual(result['itemId'], 'item-1')
        result = self.execute_project('project-insert', {'issue': 7})
        self.assertEqual(result['itemId'], 'item-1')
        self.assertEqual(len([call for call in self.project_transport.calls if 'addProjectV2ItemById' in call[2]['query']]), 1)
        self.assertEqual(self.project_roles, ['project-read', 'project-write', 'project-read'])
        record = lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        self.assertEqual(record['phase'], 'project-verified')

    def test_project_field_requires_unset_or_accepted_value(self):
        self.execute_project('project-insert', {'issue': 7})
        result = self.execute_project('project-field', {'item': 'item-1', 'field': 'status', 'value': 'opt-t'})
        self.assertEqual(result['itemId'], 'item-1')
        self.execute_project('project-field', {'item': 'item-1', 'field': 'status', 'value': 'opt-t'})
        self.project_transport.values['F_status'] = [{'field': {'id': 'F_status'}, 'singleSelectOptionId': 'human-edit'}]
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute_project('project-field', {'item': 'item-1', 'field': 'status', 'value': 'opt-t'})
        with self.assertRaises(lifecycle.LifecycleError):
            self.execute_project('project-field', {'item': 'item-1', 'field': 'unknown', 'value': 'opt-t'})
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute_project('project-field', {'item': 'item-other', 'field': 'status', 'value': 'opt-t'})
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.execute_project('project-dependency', {'issue': 999, 'blockedBy': 70})

    def test_project_field_lost_response_reconciles_exact_pending_value(self):
        self.execute_project('project-insert', {'issue': 7})
        self.project_transport.fail_once = True
        result = self.execute_project('project-field', {'item': 'item-1', 'field': 'status', 'value': 'opt-t'})
        self.assertEqual(result['itemId'], 'item-1')
        self.execute_project('project-field', {'item': 'item-1', 'field': 'status', 'value': 'opt-t'})
        self.assertEqual(len([call for call in self.project_transport.calls if 'updateProjectV2ItemFieldValue' in call[2]['query']]), 1)

    def test_project_credential_failure_stops_before_mutation(self):
        from tools import council_project_credentials
        def unavailable(role, config, **kwargs):
            raise council_project_credentials.ProjectCredentialError('expired')
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.execute_project_operation(
                self.root, self.repository, self.stable_key, 'project-insert', {'issue': 7}, self.config,
                transport=self.project_transport, handoff_loader=self.loader,
                project_credential_loader=unavailable, issue_credential_factory=self.factory,
            )
        self.assertEqual(self.project_transport.calls, [])

    def test_native_dependency_uses_repository_credentials_without_project_pat(self):
        self.execute_project('project-insert', {'issue': 7})
        result = self.execute_project('project-dependency', {'issue': 7, 'blockedBy': 70})
        self.assertEqual(result['blockedBy'], 70)
        result = self.execute_project('project-dependency', {'issue': 7, 'blockedBy': 70})
        self.assertEqual(result['blockedBy'], 70)
        self.assertEqual(self.project_roles, ['project-read', 'project-write', 'project-read', 'project-read'])
        self.assertIn('issue-read', self.credential_operations)
        self.assertIn('issue-write', self.credential_operations)
        self.assertEqual(len(self.transport.blockers), 1)


class FakePullTransport:
    def __init__(self, clone):
        self.clone = clone
        self.pr = None
        self.lost_once = False
        self.calls = []

    def __call__(self, method, path, payload=None, credential=None):
        self.calls.append((method, path, payload))
        branch = 'council/7-change-implement'
        if path.startswith('/repos/owner/name/pulls?') and method == 'GET':
            return [self.pr] if self.pr else []
        if path == '/repos/owner/name/pulls' and method == 'POST':
            head = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
            self.pr = {
                'number': 1, 'html_url': 'https://github.com/owner/name/pull/1',
                'title': payload['title'], 'body': payload['body'], 'state': 'open',
                'head': {'ref': payload['head'], 'sha': head}, 'base': {'ref': payload['base']},
                'merged_at': None, 'merge_commit_sha': None,
            }
            if self.lost_once:
                self.lost_once = False
                from tools import council_github_app
                raise council_github_app.AppError('lost PR response')
            return self.pr
        if path == '/repos/owner/name/pulls/1' and method == 'GET':
            return self.pr
        if path == '/graphql' and method == 'POST':
            return {'data': {'repository': {'pullRequest': {
                'state': 'MERGED', 'mergedAt': self.pr['merged_at'],
                'mergeCommit': {'oid': 'c' * 40}, 'headRefOid': self.pr['head']['sha'], 'baseRefName': 'main',
            }}}}
        if path == f'/repos/owner/name/git/ref/heads/{branch}':
            try:
                return {'object': {'sha': subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'council/7-change-implement'], text=True).strip()}}
            except subprocess.CalledProcessError:
                from tools import council_github_app
                raise council_github_app.AppNotFound()
        raise AssertionError((method, path))


class GitLifecycleTests(LifecycleTestCase):
    def setUp(self):
        super().setUp()
        self.plan = {'revision': 'a' * 64}
        self.publication = {'status': 'complete', 'revision': 'a' * 64, 'items': {self.stable_key: dict(self.identity)}}
        self.loader = lambda *args: (self.plan, self.publication)
        self.credential_operations = []
        from tools import council_runs
        self.run_id = council_runs.exact_run_id('implement-session', '1')
        self.clone = self.root / '.cao/worktrees/7-change-implement'
        self.clone.mkdir(parents=True)
        self.bare = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', '-q', str(self.bare)], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'init', '-q', '-b', 'main'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'config', 'user.name', 'Test'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'config', 'user.email', 'test@example.invalid'], check=True)
        (self.clone / 'feature.txt').write_text('base\n')
        subprocess.run(['git', '-C', str(self.clone), 'add', 'feature.txt'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'commit', '-q', '-m', 'Base'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'switch', '-c', 'council/7-change-implement'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'remote', 'add', 'origin', 'https://github.com/owner/name.git'], check=True)
        real_run = subprocess.run
        def runner(arguments, **kwargs):
            arguments = [str(self.bare) if value == 'https://github.com/owner/name.git' else value for value in arguments]
            return real_run(arguments, **kwargs)
        self.runner = runner
        self.push_runner = mock.patch('tools.council_github_app.subprocess.run', side_effect=runner)
        self.push_runner.start()
        self.addCleanup(self.push_runner.stop)
        self.base = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
        self.run_record = {
            'schema': 1, 'runId': self.run_id, 'repository': str(self.root),
            'issue': 'owner/name#7', 'change': 'change', 'terminalId': 'deadbeef',
            'sessionName': 'implement-session', 'incarnation': '1', 'role': 'implementer',
            'provider': 'kimi', 'model': 'test-model', 'worktree': str(self.clone),
            'firstSeenAt': '2026-12-14T00:00:00Z', 'lastSeenAt': '2026-12-14T00:00:00Z',
        }
        record = self.journal()
        lifecycle.advance_lifecycle_journal(record, 'publication-verified')
        lifecycle.advance_lifecycle_journal(record, 'project-verified')
        lifecycle.write_lifecycle_journal(self.root, record)

    def factory(self, repository, operation, **kwargs):
        self.credential_operations.append(operation)
        return {'value': 'ghs_issue_test', 'repository': repository}

    def link(self):
        return lifecycle.link_implementation_run(
            self.root, self.repository, self.stable_key, self.run_id,
            run_loader=lambda root: [self.run_record], handoff_loader=self.loader,
        )

    def test_link_commit_and_review_gated_push(self):
        linked = self.link()
        self.assertEqual(linked['baseline'], self.base)
        (self.clone / 'feature.txt').write_text('implementation\n')
        committed = lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)
        self.assertEqual(committed['changedPaths'], ['feature.txt'])
        self.assertEqual(committed['phase'], 'implementation-committed')
        with self.assertRaises(lifecycle.LifecycleConflict):
            lifecycle.push_implementation(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, handoff_loader=self.loader)
        record = lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        lifecycle.advance_lifecycle_journal(record, 'review-approved')
        lifecycle.write_lifecycle_journal(self.root, record)
        def remote(method, path, payload=None, credential=None):
            branch = 'council/7-change-implement'
            if path == f'/repos/owner/name/git/ref/heads/{branch}':
                try:
                    return {'object': {'sha': subprocess.check_output(['git', '-C', str(self.bare), 'rev-parse', 'council/7-change-implement'], text=True).strip()}}
                except subprocess.CalledProcessError:
                    from tools import council_github_app
                    raise council_github_app.AppNotFound()
            raise AssertionError(path)
        result = lifecycle.push_implementation(
            self.root, self.repository, self.stable_key, self.run_id,
            credential_factory=self.factory, transport=remote, handoff_loader=self.loader,
        )
        self.assertEqual(result['phase'], 'pushed')
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.bare), 'rev-parse', 'council/7-change-implement'], text=True).strip(), committed['commit'])
        local_config = subprocess.run(['git', '-C', str(self.clone), 'config', '--local', '--get-regexp', '^(url|http|credential)\\.'], text=True, capture_output=True).stdout
        self.assertEqual(local_config, '')

    def test_link_rejects_unrelated_preexisting_changes_and_wrong_worktree(self):
        (self.clone / 'unrelated.txt').write_text('preserve')
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.link()
        self.assertEqual((self.clone / 'unrelated.txt').read_text(), 'preserve')
        (self.clone / 'unrelated.txt').unlink()
        self.run_record['worktree'] = str(self.root / 'outside')
        with self.assertRaises(lifecycle.LifecycleError):
            self.link()

    def test_commit_rejects_symlinked_content(self):
        self.link()
        (self.clone / 'linked.txt').symlink_to(self.root / 'outside.txt')
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)

    def test_commit_journal_interruption_adopts_exact_commit_without_duplicate(self):
        self.link()
        (self.clone / 'feature.txt').write_text('implementation\n')
        original_write = lifecycle.write_lifecycle_journal
        calls = []
        def interrupted(root, record):
            calls.append(record)
            if len(calls) == 1:
                raise lifecycle.LifecycleError('journal write interrupted')
            return original_write(root, record)
        with mock.patch.object(lifecycle, 'write_lifecycle_journal', side_effect=interrupted):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)
            result = lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)
        head = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
        self.assertEqual(result['commit'], head)
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.clone), 'rev-list', '--count', 'HEAD'], text=True).strip(), '2')

    def test_lost_push_reconciles_without_second_push(self):
        self.link()
        (self.clone / 'feature.txt').write_text('implementation\n')
        lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)
        record = lifecycle.load_lifecycle_journal(self.root, self.repository, self.stable_key)
        lifecycle.advance_lifecycle_journal(record, 'review-approved')
        lifecycle.write_lifecycle_journal(self.root, record)
        branch = 'council/7-change-implement'
        def remote(method, path, payload=None, credential=None):
            if path == f'/repos/owner/name/git/ref/heads/{branch}':
                try:
                    return {'object': {'sha': subprocess.check_output(['git', '-C', str(self.bare), 'rev-parse', 'council/7-change-implement'], text=True).strip()}}
                except subprocess.CalledProcessError:
                    from tools import council_github_app
                    raise council_github_app.AppNotFound()
            raise AssertionError(path)
        real_run = subprocess.run
        calls = []
        def lost_runner(arguments, **kwargs):
            calls.append(arguments)
            if 'push' in arguments:
                arguments = [str(self.bare) if value == 'https://github.com/owner/name.git' else value for value in arguments]
                self.runner(arguments, **kwargs)
                raise OSError('lost push response')
            return self.runner(arguments, **kwargs)
        with mock.patch('tools.council_github_app.subprocess.run', side_effect=lost_runner):
            result = lifecycle.push_implementation(
                self.root, self.repository, self.stable_key, self.run_id,
                credential_factory=self.factory, transport=remote, handoff_loader=self.loader,
            )
        self.assertEqual(result['phase'], 'pushed')
        self.assertEqual(len([call for call in calls if 'push' in call]), 1)


class ReviewLifecycleTests(GitLifecycleTests):
    def setUp(self):
        super().setUp()
        self.pulls = FakePullTransport(self.clone)
        from tools import council_runs
        self.reviewer_run_id = council_runs.exact_run_id('review-session', '1')
        self.reviewer_record = {
            'schema': 1, 'runId': self.reviewer_run_id, 'repository': str(self.root),
            'issue': 'owner/name#7', 'change': 'change', 'terminalId': 'cafebabe',
            'sessionName': 'review-session', 'incarnation': '1', 'role': 'reviewer',
            'provider': 'codex', 'model': 'review-model', 'worktree': '',
            'firstSeenAt': '2026-12-14T00:00:00Z', 'lastSeenAt': '2026-12-14T00:00:00Z',
        }
        self.check_calls = []

    def approve(self, commit, tree):
        review_worktree = self.root / f'.cao/worktrees/7-change-review-{commit[:8]}'
        if not review_worktree.exists():
            subprocess.run(['git', '-C', str(self.clone), 'worktree', 'add', str(review_worktree), commit], check=True)
        self.reviewer_record['worktree'] = str(review_worktree)
        return lifecycle.approve_implementation_review(
            self.root, self.repository, self.stable_key, self.run_id, {
                'runId': self.reviewer_run_id, 'role': 'reviewer', 'commit': commit, 'tree': tree,
                'quality': {'status': 'passed', 'check': 'quality-gate', 'headSha': commit},
            }, run_loader=lambda root: [self.reviewer_record], handoff_loader=self.loader,
        )

    def check_runner(self, root, number, commit):
        self.check_calls.append((number, commit))
        return {'state': 'OPEN'}

    def test_exact_review_pr_recovery_and_human_merge_status(self):
        self.link()
        (self.clone / 'feature.txt').write_text('implementation\n')
        committed = lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)
        self.approve(committed['commit'], committed['tree'])
        self.pulls.lost_once = True
        lifecycle.push_implementation(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader)
        result = lifecycle.create_or_reconcile_pr(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader, check_runner=self.check_runner)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(self.check_calls, [(1, committed['commit'])])
        self.assertEqual(len([call for call in self.pulls.calls if call[0] == 'POST']), 1)
        repeated = lifecycle.create_or_reconcile_pr(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader, check_runner=self.check_runner)
        self.assertEqual(repeated['pr']['number'], 1)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.merge_implementation()
        self.pulls.pr.update({'state': 'closed', 'merged_at': '2026-12-14T00:00:00Z', 'merge_commit_sha': 'b' * 40})
        completed = lifecycle.pr_status(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader)
        self.assertEqual(completed['status'], 'complete')
        self.assertEqual(completed['mergeCommit'], 'b' * 40)

    def test_pr_status_reconciles_missing_rest_merge_commit(self):
        self.link()
        (self.clone / 'feature.txt').write_text('implementation\n')
        committed = lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)
        self.approve(committed['commit'], committed['tree'])
        lifecycle.push_implementation(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader)
        lifecycle.create_or_reconcile_pr(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader, check_runner=self.check_runner)
        self.pulls.pr.update({'state': 'closed', 'merged_at': '2026-12-14T00:00:00Z', 'merge_commit_sha': None})
        completed = lifecycle.pr_status(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader)
        self.assertEqual(completed['status'], 'complete')
        self.assertEqual(completed['mergeCommit'], 'c' * 40)

    def test_review_fix_invalidates_previous_approval(self):
        self.link()
        (self.clone / 'feature.txt').write_text('first\n')
        first = lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'First implementation', handoff_loader=self.loader)
        self.approve(first['commit'], first['tree'])
        (self.clone / 'feature.txt').write_text('second\n')
        second = lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Review fix', handoff_loader=self.loader)
        with self.assertRaises(lifecycle.LifecycleConflict):
            self.approve(first['commit'], first['tree'])
        self.approve(second['commit'], second['tree'])

    def test_closed_unmerged_pr_conflicts(self):
        self.link()
        (self.clone / 'feature.txt').write_text('implementation\n')
        committed = lifecycle.commit_implementation(self.root, self.repository, self.stable_key, self.run_id, 'Implement feature', handoff_loader=self.loader)
        self.approve(committed['commit'], committed['tree'])
        self.pulls.pr = {
            'number': 1, 'html_url': 'https://github.com/owner/name/pull/1',
            'title': f'AI Council implementation [run:{self.run_id}]',
            'body': 'Implementation evidence', 'state': 'closed',
            'head': {'ref': 'council/7-change-implement', 'sha': committed['commit']},
            'base': {'ref': 'main'}, 'merged_at': None, 'merge_commit_sha': None,
        }
        lifecycle.push_implementation(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader)
        with self.assertRaises(lifecycle.LifecycleConflict):
            lifecycle.create_or_reconcile_pr(self.root, self.repository, self.stable_key, self.run_id, credential_factory=self.factory, transport=self.pulls, handoff_loader=self.loader, check_runner=self.check_runner)


if __name__ == '__main__':
    unittest.main()
