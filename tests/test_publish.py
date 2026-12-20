import importlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from tools import council_github_app
from tools import council_github_lifecycle


class FakeGitHub:
    def __init__(self):
        self.remote = []
        self.milestones = []
        self.parents = set()
        self.blockers = set()
        self.project_items = set()
        self.calls = []
        self.fail_path = None
        self.wrong_create = False
        self.nonobject_create = False
        self.lost_update = False
        self.null_project_content = False
        self.lost_relationship = False
        self.graphql_writes = 0
        self.credentials = []
        self.wrong_assignment = False
        self.wrong_milestone = False
        self.lost_milestone = False

    def issue(self, number, title, body, state='open', milestone=None):
        return {
            'id': 1000 + number, 'node_id': f'node-{number}', 'number': number,
            'title': title, 'body': body, 'state': state, 'milestone': milestone,
            'html_url': f'https://github.com/owner/name/issues/{number}',
        }

    def milestone(self, number, key, title='Walking skeleton', description=None, due_on='2026-12-31T00:00:00Z', state='open'):
        marker = f'<!-- ai-council:key={key} -->'
        return {
            'id': 5000 + number, 'node_id': f'milestone-node-{number}', 'number': number,
            'url': f'https://api.github.com/repos/owner/name/milestones/{number}',
            'html_url': f'https://github.com/owner/name/milestone/{number}',
            'labels_url': f'https://api.github.com/repos/owner/name/milestones/{number}/labels',
            'title': title, 'description': f'First usable product slice\n\n{marker}' if description is None else description,
            'creator': {'login': 'owner'}, 'open_issues': 0, 'closed_issues': 0,
            'state': state, 'created_at': '2026-12-06T00:00:00Z', 'updated_at': '2026-12-06T00:00:00Z',
            'due_on': due_on, 'closed_at': None,
        }

    @staticmethod
    def page(items, path):
        page = int(__import__('re').search(r'[?&]page=(\d+)', path).group(1)) if 'page=' in path else 1
        return items[(page - 1) * 100:page * 100]

    def __call__(self, method, path, payload, token):
        self.credentials.append(token)
        self.calls.append((method, path, 'write' if token == 'write-token' else 'read'))
        if method == 'GET' and path.startswith('/repos/owner/name/milestones?'):
            return 200, self.page(self.milestones, path)
        if method == 'POST' and path == '/repos/owner/name/milestones':
            number = 10 + len(self.milestones)
            milestone = self.milestone(number, 'created', title=payload['title'], description=payload['description'], due_on=payload.get('due_on'))
            if self.wrong_milestone:
                milestone['title'] = 'Wrong remote milestone'
            self.milestones.append(milestone)
            if self.lost_milestone:
                self.lost_milestone = False
                raise OSError('response lost after accepted milestone')
            return 201, milestone
        if method == 'PATCH' and path.startswith('/repos/owner/name/milestones/'):
            number = int(path.rsplit('/', 1)[1])
            milestone = next(value for value in self.milestones if value['number'] == number)
            milestone.update(title=payload['title'], description=payload['description'], due_on=payload.get('due_on'))
            return 200, milestone
        if method == 'GET' and path.startswith('/repos/owner/name/issues?'):
            return 200, self.page(self.remote, path)
        if method == 'POST' and path == '/repos/owner/name/issues':
            number = 50 + len(self.remote)
            milestone_number = 999 if self.wrong_assignment else payload.get('milestone')
            milestone = next((value for value in self.milestones if value['number'] == milestone_number), None)
            issue = self.issue(number, 'Wrong remote title' if self.wrong_create else payload['title'], payload['body'], milestone=milestone)
            self.remote.append(issue)
            return 201, [] if self.nonobject_create else issue
        if method == 'PATCH' and path.startswith('/repos/owner/name/issues/'):
            number = int(path.rsplit('/', 1)[1])
            issue = next(issue for issue in self.remote if issue['number'] == number)
            milestone = next((value for value in self.milestones if value['number'] == payload.get('milestone')), None)
            issue.update(title=payload['title'], body=payload['body'], milestone=milestone)
            if self.lost_update:
                self.lost_update = False
                raise OSError('response lost after accepted update')
            return 200, issue
        if '/sub_issues' in path:
            parent = int(path.split('/issues/')[1].split('/')[0])
            parent_id = next(issue['id'] for issue in self.remote if issue['number'] == parent)
            children = [issue for issue in self.remote if (parent_id, issue['id']) in self.parents]
            if method == 'GET':
                return 200, self.page(sorted(children, key=lambda issue: issue['id'], reverse=True), path)
            if self.fail_path == path:
                self.fail_path = None
                raise OSError('injected interruption')
            child = next(issue for issue in self.remote if issue['id'] == payload['sub_issue_id'])
            self.parents.add((parent_id, child['id']))
            return 201, child
        if '/dependencies/blocked_by' in path:
            number = int(path.split('/issues/')[1].split('/')[0])
            issue_id = 1000 + number
            blockers = [issue for issue in self.remote if (issue_id, issue['id']) in self.blockers]
            if method == 'GET':
                return 200, self.page(sorted(blockers, key=lambda issue: issue['id'], reverse=True), path)
            if self.fail_path == path:
                self.fail_path = None
                raise OSError('injected interruption')
            blocker = next(issue for issue in self.remote if issue['id'] == payload['issue_id'])
            self.blockers.add((issue_id, blocker['id']))
            if self.lost_relationship:
                self.lost_relationship = False
                raise OSError('response lost after accepted relationship')
            return 201, blocker
        if path == '/graphql':
            if 'CouncilProjectMembership' in payload['query']:
                nodes = [{'content': {'id': node_id}} for node_id in sorted(self.project_items)]
                if self.null_project_content:
                    nodes.insert(0, {'content': None})
                return 200, {'data': {'node': {'items': {'pageInfo': {'hasNextPage': False, 'endCursor': None}, 'nodes': nodes}}}}
            self.graphql_writes += 1
            self.project_items.add(payload['variables']['contentId'])
            if self.fail_path == '/graphql-lost':
                self.fail_path = None
                raise OSError('response lost after accepted project mutation')
            return 200, {'data': {'addProjectV2ItemById': {'item': {'id': 'project-item'}}}}
        raise AssertionError((method, path))


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_publish'), 'publisher is missing')
        self.publisher = importlib.import_module('tools.council_publish')
        self.planning = importlib.import_module('tools.council_planning')
        self.fake = FakeGitHub()
        self.project_credentials = mock.patch('tools.council_project_credentials.available', return_value=False)
        self.project_credentials.start()
        self.addCleanup(self.project_credentials.stop)

    def approved_plan(self):
        plan = load = self.planning.load_plan(self.root)
        for item in (
            {'key': 'EPIC-001', 'title': 'Document manager', 'description': 'Product epic', 'kind': 'epic', 'priority': 'high', 'parent': '', 'dependsOn': []},
            {'key': 'FEATURE-001', 'title': 'Upload documents', 'description': 'Upload slice', 'kind': 'feature', 'priority': 'urgent', 'parent': 'EPIC-001', 'dependsOn': ['EPIC-001']},
        ):
            plan = self.planning.create_item(self.root, item, plan['revision'])
        return self.planning.approve_plan(self.root, plan['revision'], 'human-owner')

    def approved_milestone_plan(self):
        plan = self.planning.load_plan(self.root)
        plan = self.planning.create_milestone(self.root, {
            'key': 'RELEASE-001', 'title': 'Walking skeleton',
            'description': 'First usable product slice', 'dueOn': '2026-12-31', 'state': 'open',
        }, plan['revision'])
        for item in (
            {'key': 'EPIC-001', 'title': 'Document manager', 'description': 'Product epic', 'kind': 'epic', 'priority': 'high', 'parent': '', 'dependsOn': [], 'milestone': 'RELEASE-001'},
            {'key': 'FEATURE-001', 'title': 'Upload documents', 'description': 'Upload slice', 'kind': 'feature', 'priority': 'urgent', 'parent': 'EPIC-001', 'dependsOn': ['EPIC-001'], 'milestone': 'RELEASE-001'},
        ):
            plan = self.planning.create_item(self.root, item, plan['revision'])
        return self.planning.approve_plan(self.root, plan['revision'], 'human-owner')

    def publish(self, revision, **changes):
        options = {
            'repository': 'owner/name', 'project_id': None,
            'read_token': 'read-token', 'write_token': 'write-token', 'transport': self.fake,
        }
        options.update(changes)
        return self.publisher.publish_plan(self.root, True, revision, **options)

    def test_milestones_publish_before_assigned_issues_and_retry_without_duplicates(self):
        plan = self.approved_milestone_plan()
        result = self.publish(plan['revision'])
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['schema'], 2)
        self.assertEqual(result['milestones']['RELEASE-001']['number'], 10)
        self.assertEqual(result['items']['EPIC-001']['milestoneNumber'], 10)
        self.assertEqual(self.fake.milestones[0]['due_on'], '2026-12-31T00:00:00Z')
        self.assertTrue(all(issue['milestone']['number'] == 10 for issue in self.fake.remote))
        writes = [call for call in self.fake.calls if call[0] != 'GET']
        self.assertEqual(writes[0][1], '/repos/owner/name/milestones')
        self.assertEqual(writes[1][1], '/repos/owner/name/issues')
        self.publish(plan['revision'])
        self.assertEqual(len(self.fake.milestones), 1)
        self.assertEqual(len(self.fake.remote), 2)

    def test_milestone_conflict_stops_all_remote_mutations(self):
        plan = self.approved_milestone_plan()
        exact = self.fake.milestone(90, 'RELEASE-001')
        for change in (
            {'title': 'Human edited'},
            {'state': 'closed'},
            {'due_on': '2027-01-01T00:00:00Z'},
        ):
            with self.subTest(change=change):
                changed = dict(exact, **change)
                self.fake.milestones = [changed]
                self.fake.calls = []
                with self.assertRaises(self.publisher.PublicationConflict):
                    self.publish(plan['revision'])
                self.assertFalse(any(call[0] != 'GET' for call in self.fake.calls))
        self.fake.milestones = [exact, dict(exact, id=9999, number=91)]
        self.fake.calls = []
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(plan['revision'])
        self.assertFalse(any(call[0] != 'GET' for call in self.fake.calls))

    def test_milestone_read_paginates_and_reuses_exact_stable_key(self):
        plan = self.approved_milestone_plan()
        unrelated = [self.fake.milestone(number, f'OTHER-{number:03d}') for number in range(100)]
        exact = self.fake.milestone(100, 'RELEASE-001')
        self.fake.milestones = unrelated + [exact]
        result = self.publish(plan['revision'])
        self.assertEqual(result['milestones']['RELEASE-001']['number'], 100)
        self.assertEqual(len([call for call in self.fake.calls if call[:2] == ('POST', '/repos/owner/name/milestones')]), 0)

    def test_wrong_milestone_or_issue_assignment_is_not_success(self):
        plan = self.approved_milestone_plan()
        self.fake.wrong_milestone = True
        with self.assertRaises(ValueError):
            self.publish(plan['revision'])
        self.assertEqual(self.fake.remote, [])
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertNotEqual(journal['status'], 'complete')
        self.fake.wrong_milestone = False
        self.fake.milestones = []
        self.fake.wrong_assignment = True
        with self.assertRaises(ValueError):
            self.publish(plan['revision'])
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertNotEqual(journal['status'], 'complete')
        self.assertEqual(self.fake.parents, set())
        self.assertEqual(self.fake.blockers, set())

    def test_lost_milestone_response_is_reconciled_without_duplicate(self):
        plan = self.approved_milestone_plan()
        self.fake.lost_milestone = True
        with self.assertRaises(self.publisher.PublicationUncertain):
            self.publish(plan['revision'])
        self.assertEqual(len(self.fake.milestones), 1)
        self.assertEqual(self.fake.remote, [])
        result = self.publish(plan['revision'])
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(len(self.fake.milestones), 1)
        self.assertEqual(len(self.fake.remote), 2)

    def test_later_revision_updates_milestone_and_removes_assignment(self):
        plan = self.approved_milestone_plan()
        first = self.publish(plan['revision'])
        milestone = dict(self.planning.load_plan(self.root)['milestones'][0], title='MVP', dueOn='')
        changed = self.planning.update_milestone(self.root, 'RELEASE-001', milestone, plan['revision'])
        feature = dict(changed['items'][1], milestone='')
        changed = self.planning.update_item(self.root, 'FEATURE-001', feature, changed['revision'])
        approved = self.planning.approve_plan(self.root, changed['revision'], 'human-owner')
        second = self.publish(approved['revision'])
        self.assertEqual(second['status'], 'complete')
        self.assertEqual(self.fake.milestones[0]['title'], 'MVP')
        self.assertIsNone(self.fake.milestones[0]['due_on'])
        self.assertIsNone(self.fake.remote[1]['milestone'])
        self.assertEqual(second['previousRevision'], first['revision'])
        archived = self.root / '.ai/council/runtime/publication-history' / f"{first['revision']}.json"
        self.assertTrue(archived.is_file())

    def test_schema_one_journal_history_can_publish_normalized_milestone_revision(self):
        plan = self.approved_plan()
        first = self.publish(plan['revision'])
        path = self.root / '.ai/council/runtime/publication.json'
        legacy = json.loads(path.read_text())
        legacy['schema'] = 1
        del legacy['milestones']
        for identity in legacy['items'].values():
            del identity['milestoneNumber']
        path.write_text(json.dumps(legacy))
        current = self.planning.load_plan(self.root)
        current = self.planning.create_milestone(self.root, {
            'key': 'RELEASE-001', 'title': 'Walking skeleton', 'description': 'First usable product slice',
            'dueOn': '2026-12-31', 'state': 'open',
        }, current['revision'])
        item = dict(current['items'][0], milestone='RELEASE-001')
        current = self.planning.update_item(self.root, 'EPIC-001', item, current['revision'])
        current = self.planning.approve_plan(self.root, current['revision'], 'human-owner')
        second = self.publish(current['revision'])
        self.assertEqual(second['schema'], 2)
        self.assertEqual(second['previousRevision'], first['revision'])
        self.assertEqual(second['items']['EPIC-001']['milestoneNumber'], 10)

    def test_malformed_milestone_description_stops_before_mutation(self):
        plan = self.approved_milestone_plan()
        malformed = self.fake.milestone(90, 'OTHER-001')
        malformed['description'] = 0
        self.fake.milestones = [malformed]
        with self.assertRaises(ValueError):
            self.publish(plan['revision'])
        self.assertFalse(any(call[0] != 'GET' for call in self.fake.calls))

    def test_recreated_issue_identity_conflicts_on_later_revision(self):
        plan = self.approved_plan()
        self.publish(plan['revision'])
        item = dict(self.planning.load_plan(self.root)['items'][0], title='Later title')
        changed = self.planning.update_item(self.root, 'EPIC-001', item, plan['revision'])
        changed = self.planning.approve_plan(self.root, changed['revision'], 'human-owner')
        original = self.fake.remote[0]
        self.fake.remote[0] = self.fake.issue(80, original['title'], original['body'])
        self.fake.calls = []
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(changed['revision'])
        self.assertFalse(any(call[0] != 'GET' for call in self.fake.calls))

    def test_recreated_milestone_identity_conflicts_on_later_revision(self):
        plan = self.approved_milestone_plan()
        self.publish(plan['revision'])
        milestone = dict(self.planning.load_plan(self.root)['milestones'][0], title='Later milestone')
        changed = self.planning.update_milestone(self.root, 'RELEASE-001', milestone, plan['revision'])
        changed = self.planning.approve_plan(self.root, changed['revision'], 'human-owner')
        self.fake.milestones[0] = self.fake.milestone(90, 'RELEASE-001')
        self.fake.calls = []
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(changed['revision'])
        self.assertFalse(any(call[0] != 'GET' for call in self.fake.calls))

    def test_default_is_preview_without_credentials_or_network(self):
        plan = self.approved_plan()
        with mock.patch.object(self.publisher, 'read_write_token', side_effect=AssertionError('credential used')):
            result = self.publisher.publish_plan(self.root, False, None, transport=self.fake)
        self.assertEqual(result['publication'], 'not-attempted')
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(result['revision'], plan['revision'])

    def test_apply_requires_current_exact_human_approval_before_network(self):
        plan = self.approved_plan()
        for revision in (None, '0' * 64):
            with self.subTest(revision=revision):
                with self.assertRaises(ValueError):
                    self.publish(revision)
        self.assertEqual(self.fake.calls, [])
        self.planning.update_item(self.root, 'EPIC-001', dict(self.planning.load_plan(self.root)['items'][0], title='Changed'), plan['revision'])
        with self.assertRaises(ValueError):
            self.publish(plan['revision'])
        self.assertEqual(self.fake.calls, [])

    def test_write_credential_must_be_separate_and_owner_only(self):
        plan = self.approved_plan()
        with self.assertRaises(ValueError):
            self.publish(plan['revision'], write_token='read-token')
        self.assertEqual(self.fake.calls, [])
        path = self.root / 'write-token'
        path.write_text('write-token\n')
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            self.publisher.read_write_token(path)
        path.chmod(0o600)
        self.assertEqual(self.publisher.read_write_token(path), 'write-token')
        linked = self.root / 'linked-token'
        linked.symlink_to(path)
        with self.assertRaises(ValueError):
            self.publisher.read_write_token(linked)

    def test_app_ready_publication_acquires_separate_operation_credentials(self):
        plan = self.approved_plan()
        self.write_app_config('app-ready')
        with mock.patch('tools.council_publish.council_github_app.issue_credential', side_effect=[
            {'value': 'read-token'}, {'value': 'write-token'},
        ]) as issue:
            result = self.publish(plan['revision'], read_token=None, write_token=None)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(issue.call_args_list, [
            mock.call('owner/name', 'publication-read', expected_app='12345', expected_installation=777),
            mock.call('owner/name', 'publication-write', expected_app='12345', expected_installation=777),
        ])

    def test_project_pat_insertion_uses_separate_project_credentials(self):
        plan = self.approved_plan()
        self.write_app_config('app-ready')
        with mock.patch('tools.council_publish.council_github_app.issue_credential', side_effect=[
            {'value': 'read-token'}, {'value': 'write-token'},
        ]) as issue, mock.patch('tools.council_project_credentials.available', return_value=True), \
                mock.patch('tools.council_project_credentials.load', side_effect=[
                    {'value': 'project-read-token', 'source': 'project-pat'},
                    {'value': 'project-write-token', 'source': 'project-pat'},
                ]) as project_load:
            result = self.publish(plan['revision'], project_id='PVT_test', read_token=None, write_token=None)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(issue.call_args_list, [
            mock.call('owner/name', 'publication-read', expected_app='12345', expected_installation=777, repository_only=True),
            mock.call('owner/name', 'publication-write', expected_app='12345', expected_installation=777, repository_only=True),
        ])
        self.assertEqual(project_load.call_count, 2)
        graphql_tokens = [token for method, path, token in zip(
            [call[0] for call in self.fake.calls], [call[1] for call in self.fake.calls], self.fake.credentials,
        ) if path == '/graphql']
        self.assertIn('project-read-token', graphql_tokens)
        self.assertIn('project-write-token', graphql_tokens)
        self.assertNotIn('project-write-token', [call[2] for call in self.fake.calls if call[1] != '/graphql'])

    def test_active_lifecycle_blocks_later_publication_revision(self):
        plan = self.approved_plan()
        handoff = {
            'repository': 'owner/name', 'stableKey': 'feature-one', 'publicationRevision': plan['revision'],
            'issue': {
                'number': 1, 'id': 1001, 'nodeId': 'I_1', 'url': 'https://github.com/owner/name/issues/1',
                'contentHash': 'b' * 64, 'milestoneNumber': None,
            }, 'publicationStatus': 'complete',
        }
        record = council_github_lifecycle.new_lifecycle_journal(handoff)
        council_github_lifecycle.write_lifecycle_journal(self.root, record)
        with self.assertRaises(council_github_lifecycle.LifecycleConflict):
            self.publish(plan['revision'])
        self.assertEqual(self.fake.calls, [])

    def test_app_write_credential_failure_prevents_remote_mutation(self):
        plan = self.approved_plan()
        self.write_app_config('app-ready')
        with mock.patch('tools.council_publish.council_github_app.issue_credential', side_effect=[
            {'value': 'read-token'}, council_github_app.AppError('write unavailable'),
        ]):
            with self.assertRaises(self.publisher.PublicationError):
                self.publish(plan['revision'], read_token=None, write_token=None)
        self.assertEqual(self.fake.calls, [])

    def write_app_config(self, status):
        path = self.root / '.ai/council/project.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'delivery': {
            'version': 1, 'repository': 'owner/name', 'authStatus': status,
            'app': {'appId': '12345', 'installationId': 777},
            'project': {'ownerType': 'user', 'owner': 'owner', 'number': 1, 'id': 'PVT_test'},
        }}))

    def test_redirects_and_unexpected_statuses_are_not_success(self):
        plan = self.approved_plan()
        for response in ((302, {}), (403, {'message': 'forbidden'}), (204, {})):
            with self.subTest(response=response):
                with mock.patch.object(self.publisher, 'http_transport', return_value=response):
                    with self.assertRaises(ValueError):
                        self.publisher.api_request('GET', '/repos/owner/name/issues?state=all&per_page=100&page=1', None, 'read-token')
        with self.assertRaises(ValueError):
            self.publisher.api_request('GET', 'https://example.com/secret', None, 'read-token')

    def test_ordered_native_publication_and_project_insertion(self):
        plan = self.approved_plan()
        result = self.publish(plan['revision'], project_id='PVT_test')
        self.assertEqual(result['status'], 'complete')
        self.assertEqual([issue['title'] for issue in self.fake.remote], ['Document manager', 'Upload documents'])
        epic, feature = self.fake.remote
        self.assertIn((epic['id'], feature['id']), self.fake.parents)
        self.assertIn((feature['id'], epic['id']), self.fake.blockers)
        self.assertEqual(self.fake.project_items, {epic['node_id'], feature['node_id']})
        self.assertTrue(all('ai-council:key=' in issue['body'] for issue in self.fake.remote))
        self.assertTrue(all(call[2] == 'read' for call in self.fake.calls if call[0] == 'GET'))
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertEqual(journal['status'], 'complete')
        self.assertEqual(journal['revision'], plan['revision'])
        self.assertNotIn('write-token', json.dumps(journal))
        self.assertNotIn('Upload slice', json.dumps(journal))

    def test_exact_existing_issue_is_idempotent_but_human_edit_or_closed_conflicts(self):
        plan = self.approved_plan()
        item = self.planning.load_plan(self.root)['items'][0]
        expected_body = self.publisher.issue_body(item)
        self.fake.remote = [self.fake.issue(80, item['title'], expected_body)]
        first = self.publish(plan['revision'])
        self.assertEqual(first['status'], 'complete')
        self.assertEqual(len(self.fake.remote), 2)
        create_count = len([call for call in self.fake.calls if call[:2] == ('POST', '/repos/owner/name/issues')])
        second = self.publish(plan['revision'])
        self.assertEqual(second['status'], 'complete')
        self.assertEqual(len([call for call in self.fake.calls if call[:2] == ('POST', '/repos/owner/name/issues')]), create_count)
        self.fake.remote[0]['title'] = 'Human edited title'
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(plan['revision'])
        self.fake.remote[0]['title'] = item['title']
        self.fake.remote[0]['state'] = 'closed'
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(plan['revision'])

    def test_interrupted_relationship_retry_does_not_duplicate_or_claim_early_success(self):
        plan = self.approved_plan()
        self.fake.fail_path = '/repos/owner/name/issues/51/dependencies/blocked_by'
        with self.assertRaises(self.publisher.PublicationUncertain):
            self.publish(plan['revision'])
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertEqual(journal['status'], 'uncertain')
        self.assertEqual(len(self.fake.remote), 2)
        result = self.publish(plan['revision'])
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(len(self.fake.remote), 2)
        creates = [call for call in self.fake.calls if call[:2] == ('POST', '/repos/owner/name/issues')]
        self.assertEqual(len(creates), 2)

    def test_configured_repository_without_project_is_supported(self):
        plan = self.approved_plan()
        with mock.patch.object(self.publisher, 'load_delivery_config', return_value={'repository': 'owner/name', 'project': None}):
            result = self.publish(plan['revision'], repository=None)
        self.assertEqual(result['status'], 'complete')

    def test_concurrent_publication_runs_cannot_create_duplicates(self):
        self.assertTrue(hasattr(self.publisher, 'publication_lock'), 'publication needs an interprocess lock')
        plan = self.approved_plan()
        class DelayedFake(FakeGitHub):
            def __call__(self, method, path, payload, token):
                response = super().__call__(method, path, payload, token)
                if method == 'GET' and path.startswith('/repos/owner/name/issues?'):
                    time.sleep(0.2)
                return response

        self.fake = DelayedFake()
        barrier = threading.Barrier(3)
        outcomes = []

        def run():
            barrier.wait()
            try:
                outcomes.append(self.publish(plan['revision']))
            except Exception as error:
                outcomes.append(error)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(timeout=10)
        self.assertTrue(all(not isinstance(outcome, Exception) for outcome in outcomes))
        self.assertEqual(len(self.fake.remote), 2)

    def test_publication_uses_one_approved_snapshot_when_plan_changes_during_read(self):
        plan = self.approved_plan()
        read_done = threading.Event()
        resume = threading.Event()

        class EditingFake(FakeGitHub):
            def __call__(self, method, path, payload, token):
                response = super().__call__(method, path, payload, token)
                if method == 'GET' and path.startswith('/repos/owner/name/issues?') and not read_done.is_set():
                    read_done.set()
                    resume.wait(5)
                return response

        self.fake = EditingFake()
        outcome = []
        def run_publication():
            try:
                outcome.append(self.publish(plan['revision']))
            except self.publisher.PublicationConflict as error:
                outcome.append(error)
        thread = threading.Thread(target=run_publication)
        thread.start()
        self.assertTrue(read_done.wait(5))
        current = self.planning.load_plan(self.root)
        item = dict(current['items'][1], dependsOn=[])
        self.planning.update_item(self.root, 'FEATURE-001', item, current['revision'])
        resume.set()
        thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertTrue(self.fake.blockers, 'approved blocker disappeared after a concurrent plan edit')
        self.assertIsInstance(outcome[0], self.publisher.PublicationConflict)
        self.assertNotEqual(self.planning.load_plan(self.root)['approvalStatus'], 'approved')

    def test_new_approved_revision_updates_unedited_issue_and_archives_prior_journal(self):
        plan = self.approved_plan()
        self.publish(plan['revision'])
        current = self.planning.load_plan(self.root)
        changed = self.planning.update_item(
            self.root, 'EPIC-001', dict(current['items'][0], title='Renamed document manager'), current['revision'],
        )
        approved = self.planning.approve_plan(self.root, changed['revision'], 'human-owner')
        result = self.publish(approved['revision'])
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(self.fake.remote[0]['title'], 'Renamed document manager')
        history = self.root / '.ai/council/runtime/publication-history' / f"{plan['revision']}.json"
        self.assertTrue(history.is_file())
        self.assertEqual(json.loads(history.read_text())['revision'], plan['revision'])

    def test_remote_deletion_and_human_edit_cannot_leave_complete_journal(self):
        plan = self.approved_plan()
        self.publish(plan['revision'])
        self.fake.remote = []
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(plan['revision'])
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertNotEqual(journal['status'], 'complete')
        self.fake.remote = [self.fake.issue(80, 'Human edit', 'different')]
        self.fake.remote[0]['body'] = self.publisher.issue_body(self.planning.load_plan(self.root)['items'][0])
        self.fake.remote[0]['title'] = 'Human edited title'
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(plan['revision'])
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertEqual(journal['status'], 'conflict')

    def test_lost_project_response_is_reconciled_before_retry(self):
        plan = self.approved_plan()
        self.fake.fail_path = '/graphql-lost'
        with self.assertRaises(self.publisher.PublicationUncertain):
            self.publish(plan['revision'], project_id='PVT_test')
        result = self.publish(plan['revision'], project_id='PVT_test')
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(self.fake.graphql_writes, 2)

    def test_create_response_content_and_relationship_pagination_are_verified(self):
        plan = self.approved_plan()
        self.fake.wrong_create = True
        with self.assertRaises(ValueError):
            self.publish(plan['revision'])
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertNotEqual(journal['status'], 'complete')

    def test_page_two_relationship_is_reconciled_without_repeat_mutation(self):
        plan = self.approved_plan()
        self.fake.lost_relationship = True
        with self.assertRaises(self.publisher.PublicationUncertain):
            self.publish(plan['revision'])
        feature = next(issue for issue in self.fake.remote if issue['title'] == 'Upload documents')
        for index in range(100):
            issue = self.fake.issue(1000 + index, f'Other {index}', '')
            self.fake.remote.append(issue)
            self.fake.blockers.add((feature['id'], issue['id']))
        result = self.publish(plan['revision'])
        self.assertEqual(result['status'], 'complete')
        blocker_writes = [call for call in self.fake.calls if call[0] == 'POST' and '/dependencies/blocked_by' in call[1]]
        self.assertEqual(len(blocker_writes), 1)

    def test_same_credential_path_and_malformed_journal_are_refused(self):
        plan = self.approved_plan()
        with mock.patch.dict(os.environ, {
            'AI_COUNCIL_GITHUB_TOKEN_FILE': str(self.root / 'same-token'),
            'AI_COUNCIL_GITHUB_WRITE_TOKEN_FILE': str(self.root / 'same-token'),
        }):
            with self.assertRaises(ValueError):
                self.publish(plan['revision'], read_token=None, write_token=None)
        self.assertEqual(self.fake.calls, [])
        self.publish(plan['revision'])
        path = self.root / '.ai/council/runtime/publication.json'
        journal = json.loads(path.read_text())
        journal['items']['EPIC-001']['contentHash'] = []
        path.write_text(json.dumps(journal))
        with self.assertRaises(ValueError):
            self.publish(plan['revision'])

    def test_interrupted_later_revision_update_retries_using_archived_hashes(self):
        plan = self.approved_plan()
        self.publish(plan['revision'])
        current = self.planning.load_plan(self.root)
        changed = self.planning.update_item(self.root, 'EPIC-001', dict(current['items'][0], title='Retry renamed epic'), current['revision'])
        approved = self.planning.approve_plan(self.root, changed['revision'], 'human-owner')
        self.fake.lost_update = True
        with self.assertRaises(self.publisher.PublicationUncertain):
            self.publish(approved['revision'])
        result = self.publish(approved['revision'])
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(self.fake.remote[0]['title'], 'Retry renamed epic')

    def test_two_overrides_cannot_bypass_configured_identity(self):
        from tests.test_delivery import base_config
        plan = self.approved_plan()
        config_path = self.root / '.ai/council/project.json'
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps({'delivery': base_config()}))
        with self.assertRaises(self.publisher.PublicationConflict):
            self.publish(plan['revision'], repository='other/repository', project_id='PVT_other')
        self.assertEqual(self.fake.calls, [])

    def test_null_project_content_and_nonobject_create_are_handled(self):
        plan = self.approved_plan()
        self.fake.null_project_content = True
        result = self.publish(plan['revision'], project_id='PVT_test')
        self.assertEqual(result['status'], 'complete')
        self.fake.nonobject_create = True
        current = self.planning.load_plan(self.root)
        current = self.planning.create_item(self.root, {
            'key': 'TASK-001', 'title': 'Additional task', 'description': '', 'kind': 'task', 'priority': 'low', 'parent': '', 'dependsOn': [],
        }, current['revision'])
        approved = self.planning.approve_plan(self.root, current['revision'], 'human-owner')
        with self.assertRaises(self.publisher.PublicationUncertain):
            self.publish(approved['revision'])
        journal = json.loads((self.root / '.ai/council/runtime/publication.json').read_text())
        self.assertNotEqual(journal['status'], 'complete')

    def test_malformed_journal_types_have_bounded_validation_errors(self):
        plan = self.approved_plan()
        self.publish(plan['revision'])
        path = self.root / '.ai/council/runtime/publication.json'
        original = path.read_bytes()
        for change in ('revision', 'operations'):
            path.write_bytes(original)
            journal = json.loads(path.read_text())
            if change == 'revision':
                journal['revision'] = []
            else:
                journal['completedOperations'] = [{}]
            path.write_text(json.dumps(journal))
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    self.publish(plan['revision'])

    def test_cli_dry_run_has_no_credential_requirement(self):
        plan = self.approved_plan()
        env = os.environ.copy()
        env.pop('AI_COUNCIL_GITHUB_TOKEN_FILE', None)
        env.pop('AI_COUNCIL_GITHUB_WRITE_TOKEN_FILE', None)
        script = pathlib.Path(__file__).resolve().parents[1] / 'tools/council_publish.py'
        result = subprocess.run([
            sys.executable, str(script), '--root', str(self.root), '--repository', 'owner/name',
        ], capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['publication'], 'not-attempted')
        self.assertEqual(self.fake.calls, [])


if __name__ == '__main__':
    unittest.main()
