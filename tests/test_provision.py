import argparse
import copy
import hashlib
import io
import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from tools import council_provision as provision


class ProvisioningCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(os.path.realpath(self.tmp.name))
        self.journals = self.root / 'journals'
        self.request = {
            'owner': 'alice', 'name': 'demo-app', 'repository': 'alice/demo-app',
            'template': 'lucianhanga/ai-council-github-template',
            'visibility': 'private', 'path': str(self.root / 'demo app'),
            'projectTitle': 'Demo Development',
        }

    def identity(self):
        return provision.identity_for_request(self.request, self.journals)

    def test_preview_validates_and_plans_without_writes_or_remote_calls(self):
        action, request = provision.parse_request([
            '--owner', 'alice', '--name', 'demo-app',
            '--template', 'lucianhanga/ai-council-github-template',
            '--path', self.request['path'], '--project-title', 'Demo Development',
        ])
        self.assertEqual(action, 'preview')
        self.assertEqual(request, self.request)
        result = provision.preview(request)
        self.assertEqual(result['requestKey'], provision.request_key(request))
        self.assertIn('create-repository', [operation['action'] for operation in result['operations']])
        self.assertFalse(self.journals.exists())

    def test_request_rejects_invalid_and_ambiguous_input(self):
        invalid = [
            ('owner', ''), ('owner', 'bad owner'), ('name', '..'), ('name', ''),
            ('template', 'not-a-repository'), ('visibility', 'internal'),
            ('projectTitle', 'bad\nproject'), ('path', self.request['path'] + '\n'),
        ]
        for field, value in invalid:
            with self.subTest(field=field, value=value):
                request = dict(self.request, **{field: value})
                with self.assertRaises(provision.ProvisionError):
                    provision.validate_request(request)
        with self.assertRaises(argparse.ArgumentError):
            provision.parse_request([
                '--owner', 'alice', '--name', 'demo', '--template', 'owner/template',
                '--path', self.request['path'], '--public', '--private',
            ])
        with self.assertRaises(argparse.ArgumentError):
            provision.parse_request([
                '--owner', 'alice', '--name', 'demo', '--template', 'owner/template',
                '--path', self.request['path'], '--unknown',
            ])
        with self.assertRaises(argparse.ArgumentError):
            provision.parse_request([
                '--owner', 'alice', '--owner', 'other', '--name', 'demo',
                '--template', 'owner/template', '--path', self.request['path'],
            ])
        with self.assertRaises(argparse.ArgumentError):
            provision.parse_request([
                '--owner', 'alice', '--own', 'other', '--name', 'demo',
                '--template', 'owner/template', '--path', self.request['path'],
            ])

    def test_github_identity_case_uses_one_canonical_request(self):
        alternate = dict(
            self.request, owner='Alice', name='Demo-App', repository='Alice/Demo-App',
            template='LucianHanga/AI-Council-GitHub-Template',
        )
        provision.validate_request(alternate)
        self.assertEqual(provision.request_key(self.request), provision.request_key(alternate))
        self.assertEqual(alternate['repository'], 'Alice/Demo-App')

    def test_journal_phases_cannot_skip_or_move_backwards(self):
        journal = provision.new_journal(self.identity(), self.request)
        with self.assertRaises(provision.ProvisionError):
            provision.advance_journal(journal, 'project-created')
        provision.advance_journal(journal, 'repository-created')
        with self.assertRaises(provision.ProvisionError):
            provision.advance_journal(journal, 'validated')

    def test_main_contains_invalid_argument_errors(self):
        stderr = io.StringIO()
        with mock.patch('sys.stderr', stderr):
            result = provision.main(['--owner', 'alice', '--own', 'other', '--name', 'demo', '--template', 'owner/template', '--path', self.request['path']])
        self.assertEqual(result, 1)
        self.assertIn('Provisioning failed:', stderr.getvalue())
        self.assertNotIn('Traceback', stderr.getvalue())

    def test_retry_uses_request_key_and_reuses_nonce_derived_remote_identity(self):
        first = self.identity()
        journal = provision.new_journal(first, self.request)
        provision.write_journal(self.journals, journal)
        second = self.identity()
        self.assertEqual(first, second)
        self.assertEqual(first['requestKey'], hashlib.sha256(provision.canonical_request(self.request)).hexdigest())
        self.assertEqual(len(first['nonce']), 32)
        self.assertRegex(first['requestId'], r'^[a-f0-9]{64}$')
        self.assertNotEqual(first['requestKey'], first['requestId'])
        markers = provision.resource_markers(first)
        self.assertIn(first['requestId'], markers['repositoryDescription'])
        self.assertIn(first['requestId'], markers['rulesetName'])
        self.assertIn(first['requestId'], markers['projectTitle'])
        self.assertIn(first['requestId'][:12], markers['setupBranch'])
        before = provision.journal_path(self.journals, first['requestKey']).read_bytes()
        third = self.identity()
        self.assertEqual(third, first)
        self.assertEqual(provision.journal_path(self.journals, first['requestKey']).read_bytes(), before)

    def test_marker_adoption_requires_persisted_absence_and_exact_marker(self):
        identity = self.identity()
        journal = provision.new_journal(identity, self.request)
        journal['markerAbsence'] = ['project']
        provision.adopt_marker(journal, 'project', identity['requestId'], True)
        with self.assertRaises(provision.ProvisionError):
            provision.adopt_marker(journal, 'project', 'different', True)
        with self.assertRaises(provision.ProvisionError):
            provision.adopt_marker(journal, 'project', identity['requestId'], False)
        journal['markerAbsence'] = []
        with self.assertRaises(provision.ProvisionError):
            provision.adopt_marker(journal, 'project', identity['requestId'], True)

    def test_repository_and_path_locks_serialize_different_request_ids(self):
        first = self.identity()
        other_request = dict(self.request, projectTitle='Other Development')
        second = provision.identity_for_request(other_request, self.journals)
        active = 0
        maximum = 0
        lock = threading.Lock()
        def worker(identity):
            nonlocal active, maximum
            with provision.target_locks(self.journals, identity, self.request):
                with lock:
                    active += 1
                    maximum = max(maximum, active)
                threading.Event().wait(0.02)
                with lock:
                    active -= 1
        threads = [threading.Thread(target=worker, args=(identity,)) for identity in (first, second)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(maximum, 1)

    def test_timestamp_update_cannot_exceed_journal_bound(self):
        journal = provision.new_journal(self.identity(), self.request)
        journal['updatedAt'] = 'x'
        journal['accepted']['padding'] = ''
        remaining = provision.MAX_JOURNAL_BYTES - len(json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode()) - 1
        journal['accepted']['padding'] = 'x' * remaining
        body = json.dumps(journal, separators=(',', ':'), ensure_ascii=True).encode() + b'\n'
        self.assertEqual(len(body), provision.MAX_JOURNAL_BYTES)
        path = provision.journal_path(self.journals, journal['requestKey'])
        path.write_bytes(body)
        path.chmod(0o600)
        with self.assertRaises(provision.ProvisionError):
            provision.write_journal(self.journals, journal)
        self.assertLessEqual(len(path.read_bytes()), provision.MAX_JOURNAL_BYTES)
        self.assertEqual(path.read_bytes(), body)

    def test_locks_reject_symlinked_journal_root_before_writing(self):
        identity = self.identity()
        outside = self.root / 'outside'
        outside.mkdir()
        self.journals.rmdir()
        self.journals.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(provision.ProvisionError):
            with provision.target_locks(self.journals, identity, self.request):
                pass
        self.assertEqual(list(outside.iterdir()), [])

    def test_journal_permissions_secret_rejection_and_deterministic_compaction(self):
        identity = self.identity()
        journal = provision.new_journal(identity, self.request)
        provision.write_journal(self.journals, journal)
        path = provision.journal_path(self.journals, identity['requestKey'])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        for index in range(150):
            provision.advance_journal(journal, 'validated', {'sequence': str(index)}, at=f'2026-12-13T00:{index // 60:02d}:{index % 60:02d}Z')
        provision.write_journal(self.journals, journal)
        self.assertLessEqual(len(path.read_bytes()), provision.MAX_JOURNAL_BYTES)
        self.assertLessEqual(len(journal['transitions']), provision.MAX_TRANSITIONS)
        self.assertEqual(journal['accepted']['sequence'], '149')
        self.assertEqual(path.read_bytes(), provision.journal_path(self.journals, identity['requestKey']).read_bytes())
        forbidden = copy.deepcopy(journal)
        forbidden['accepted']['token'] = 'forbidden'
        with self.assertRaises(provision.ProvisionError):
            provision.validate_journal(forbidden)
        path.chmod(0o644)
        with self.assertRaises(provision.ProvisionError):
            provision.load_journal(self.journals, identity['requestKey'])
        path.chmod(0o600)
        path.unlink()
        path.symlink_to(self.root / 'elsewhere.json')
        with self.assertRaises(provision.ProvisionError):
            provision.write_journal(self.journals, journal)
        path.unlink()
        self.journals.rmdir()
        self.journals.symlink_to(self.root / 'elsewhere', target_is_directory=True)
        with self.assertRaises(provision.ProvisionError):
            provision.journal_path(self.journals, identity['requestKey'])


class HostContractTests(unittest.TestCase):
    setUp = ProvisioningCase.setUp
    identity = ProvisioningCase.identity
    def test_preflight_enforces_user_template_scopes_plan_and_absence(self):
        host = mock.Mock()
        host.auth_scopes.return_value = {'repo', 'project'}
        host.owner_view.return_value = {'type': 'User', 'node_id': 'owner-node', 'plan': {'name': 'pro'}}
        host.template_view.return_value = {
            'node_id': 'template-node', 'is_template': True,
            'default_branch': 'main', 'head': 'a' * 40, 'tree': 'e' * 40,
        }
        host.repository_view.return_value = None
        result = provision.preflight(host, self.request)
        self.assertEqual(result['template']['node_id'], 'template-node')
        self.assertEqual(result['owner']['type'], 'User')
        host.auth_scopes.assert_called_once_with()
        host.template_view.assert_called_once_with(self.request['template'])
        host.repository_view.assert_called_once_with(self.request['repository'])
        for scopes in ({'project'}, {'repo'}, set()):
            with self.subTest(scopes=scopes):
                host.auth_scopes.return_value = scopes
                with self.assertRaises(provision.ProvisionError):
                    provision.preflight(host, self.request)
        host.auth_scopes.return_value = {'repo', 'project'}
        host.owner_view.return_value['type'] = 'Organization'
        with self.assertRaises(provision.ProvisionError):
            provision.preflight(host, self.request)

    def test_private_rulesets_require_supported_plan(self):
        host = mock.Mock()
        host.auth_scopes.return_value = {'repo', 'project'}
        host.owner_view.return_value = {'type': 'User', 'node_id': 'owner-node', 'plan': {'name': 'free'}}
        host.template_view.return_value = {'node_id': 'template-node', 'is_template': True, 'default_branch': 'main', 'head': 'a' * 40, 'tree': 'e' * 40}
        host.repository_view.return_value = None
        with self.assertRaises(provision.ProvisionError):
            provision.preflight(host, self.request)
        public = dict(self.request, visibility='public')
        self.assertEqual(provision.preflight(host, public)['owner']['type'], 'User')

    def test_ruleset_payload_has_exact_protection_and_no_bypass(self):
        identity = self.identity()
        payload = provision.ruleset_payload('main', identity)
        self.assertEqual(payload['target'], 'branch')
        self.assertEqual(payload['enforcement'], 'active')
        self.assertIn(identity['requestId'], payload['name'])
        self.assertNotIn('bypass_actors', payload)
        rules = payload['rules']
        self.assertIn('non_fast_forward', [rule['type'] for rule in rules])
        self.assertIn('deletion', [rule['type'] for rule in rules])
        checks = next(rule for rule in rules if rule['type'] == 'required_status_checks')
        self.assertEqual(checks['parameters'], {
            'required_status_checks': [{'context': 'quality-gate'}],
            'strict_required_status_checks_policy': True,
            'do_not_enforce_on_create': False,
        })
        pull = next(rule for rule in rules if rule['type'] == 'pull_request')
        self.assertEqual(pull['parameters'], {
            'allowed_merge_methods': ['merge', 'squash', 'rebase'],
            'dismiss_stale_reviews_on_push': True,
            'require_code_owner_review': False,
            'require_extra_approval_for_unattributed_changes': True,
            'require_last_push_approval': False,
            'required_approving_review_count': 0,
            'required_review_thread_resolution': True,
            'required_reviewers': [],
        })

    def test_delivery_mapping_and_pending_app_guard(self):
        identity = self.identity()
        project = {'id': 'PVT_1', 'number': 42}
        fields = [
            {'id': 'status-field', 'name': 'Status', 'dataType': 'SINGLE_SELECT', 'options': [
                {'id': f'opt-{name.lower().replace(" ", "-")}', 'name': name}
                for name in ('Todo', 'In Progress', 'Review', 'Blocked', 'Done')
            ]},
            {'id': 'iteration-field', 'name': 'Iteration', 'dataType': 'ITERATION'},
            {'id': 'priority-field', 'name': 'Priority', 'dataType': 'SINGLE_SELECT', 'options': [
                {'id': 'high', 'name': 'High'}, {'id': 'medium', 'name': 'Medium'}, {'id': 'low', 'name': 'Low'},
            ]},
            {'id': 'estimate-field', 'name': 'Estimate', 'dataType': 'NUMBER'},
        ]
        delivery = provision.delivery_config(self.request, project, fields)
        self.assertEqual(delivery['repository'], self.request['repository'])
        self.assertEqual(delivery['project']['id'], 'PVT_1')
        self.assertEqual(delivery['authStatus'], 'pending-app')
        self.assertEqual(delivery['fields']['iteration'], {'id': 'iteration-field'})
        self.assertEqual(delivery['fields']['priority']['id'], 'priority-field')
        self.assertEqual(delivery['fields']['estimate']['id'], 'estimate-field')
        self.assertIn('opt-done', delivery['fields']['status']['categories']['done'])

    def test_real_host_reconciles_exact_repository_ruleset_and_pr(self):
        identity = self.identity()
        markers = provision.resource_markers(identity)
        repository = {
            'node_id': 'repository-node', 'full_name': self.request['repository'],
            'default_branch': 'main', 'description': markers['repositoryDescription'],
        }
        ruleset = provision.ruleset_payload('main', identity)
        for rule in ruleset['rules']:
            if rule['type'] == 'pull_request':
                rule['parameters'].update({'dismiss_stale_reviews_on_push': True, 'required_reviewers': [], 'allowed_merge_methods': ['merge', 'squash', 'rebase']})
            if rule['type'] == 'required_status_checks':
                rule['parameters'].update({'strict_required_status_checks_policy': True, 'do_not_enforce_on_create': False})
        ruleset['rules'].reverse()
        ruleset.update({'id': 'ruleset-node', 'source_type': 'Repository', 'bypass_actors': []})
        pr = {
            'number': 7, 'url': 'https://github.com/alice/demo-app/pull/7',
            'title': markers['prTitle'], 'body': f"Provisioning request {identity['requestId']}",
            'headRefName': markers['setupBranch'], 'baseRefName': 'main',
            'headRefOid': 'b' * 40, 'state': 'OPEN', 'mergedAt': None, 'mergeCommit': None,
        }
        calls = []
        def runner(arguments, input_data, timeout, environment):
            calls.append(arguments)
            route = arguments[-1]
            if arguments[:3] == ['gh', 'pr', 'list']:
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps([pr]), stderr='')
            if route == 'repos/alice/demo-app':
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(repository), stderr='')
            if route.endswith('/git/ref/heads/main'):
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({'object': {'sha': 'a' * 40}}), stderr='')
            if route == 'repos/alice/demo-app/git/commits/' + 'a' * 40:
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({'tree': {'sha': 'e' * 40}}), stderr='')
            if route == 'repos/alice/demo-app/rulesets':
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps([{'id': 'ruleset-node', 'name': markers['rulesetName']}]), stderr='')
            if route == 'repos/alice/demo-app/rulesets/ruleset-node':
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(ruleset), stderr='')
            self.fail(f'Unexpected command: {arguments}')
        host = provision.GitHubHost(runner=runner)
        found_repository = host.find_repository(self.request, identity)
        self.assertEqual(found_repository['node_id'], 'repository-node')
        self.assertEqual(found_repository['head'], 'a' * 40)
        self.assertEqual(found_repository['tree'], 'e' * 40)
        self.assertEqual(host.find_ruleset(found_repository, identity)['id'], 'ruleset-node')
        self.assertEqual(host.find_pull_request(self.request, identity)['number'], 7)
        self.assertTrue(any(arguments[:3] == ['gh', 'pr', 'list'] for arguments in calls))

    def test_repository_creation_waits_for_generated_main(self):
        identity = self.identity()
        repository = {
            'node_id': 'repository-node', 'full_name': self.request['repository'],
            'default_branch': 'main', 'description': provision.resource_markers(identity)['repositoryDescription'],
        }
        head_reads = []
        creates = []
        def runner(arguments, input_data, timeout, environment):
            if arguments[:3] == ['gh', 'repo', 'create']:
                creates.append(arguments)
                return subprocess.CompletedProcess(arguments, 0, stdout='', stderr='')
            route = arguments[-1]
            if route == 'repos/alice/demo-app':
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(repository), stderr='')
            if route.endswith('/git/ref/heads/main'):
                head_reads.append(route)
                if len(head_reads) == 1:
                    return subprocess.CompletedProcess(arguments, 1, stdout='', stderr='HTTP 409: Git Repository is empty.')
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({'object': {'sha': 'a' * 40}}), stderr='')
            if route == 'repos/alice/demo-app/git/commits/' + 'a' * 40:
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({'tree': {'sha': 'e' * 40}}), stderr='')
            self.fail(f'Unexpected command: {arguments}')
        host = provision.GitHubHost(runner=runner)
        with mock.patch('time.sleep') as sleep:
            result = host.create_repository(self.request, identity)
        self.assertEqual(result['head'], 'a' * 40)
        self.assertEqual(result['tree'], 'e' * 40)
        self.assertEqual(len(head_reads), 2)
        self.assertEqual(len(creates), 1)
        sleep.assert_called_once_with(1)

    def test_repository_readiness_retries_only_bounded_http_409(self):
        identity = self.identity()
        repository = {
            'node_id': 'repository-node', 'full_name': self.request['repository'],
            'default_branch': 'main', 'description': provision.resource_markers(identity)['repositoryDescription'],
        }
        def exercise(diagnostic):
            creates = []
            head_reads = []
            def runner(arguments, input_data, timeout, environment):
                if arguments[:3] == ['gh', 'repo', 'create']:
                    creates.append(arguments)
                    return subprocess.CompletedProcess(arguments, 0, stdout='', stderr='')
                route = arguments[-1]
                if route == 'repos/alice/demo-app':
                    return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(repository), stderr='')
                if route.endswith('/git/ref/heads/main'):
                    head_reads.append(route)
                    return subprocess.CompletedProcess(arguments, 1, stdout='', stderr=diagnostic)
                self.fail(f'Unexpected command: {arguments}')
            host = provision.GitHubHost(runner=runner)
            with mock.patch('time.sleep') as sleep:
                with self.assertRaises(provision.ProvisionError) as caught:
                    host.create_repository(self.request, identity)
            return caught.exception, creates, head_reads, sleep
        error, creates, reads, sleep = exercise('HTTP 409: Git Repository is empty.')
        self.assertIsInstance(error, provision.ProvisionUncertain)
        self.assertEqual((len(creates), len(reads)), (1, 10))
        self.assertEqual(sleep.call_args_list, [mock.call(1)] * 9)
        for diagnostic in ('HTTP 403: policy 409 denied', 'HTTP 404: Not Found'):
            with self.subTest(diagnostic=diagnostic):
                error, creates, reads, sleep = exercise(diagnostic)
                self.assertEqual((len(creates), len(reads)), (1, 1))
                sleep.assert_not_called()
                if diagnostic.startswith('HTTP 403'):
                    self.assertNotIsInstance(error, provision.ProvisionUncertain)
                else:
                    self.assertIsInstance(error, provision.ProvisionUncertain)

    def test_repository_metadata_404_is_not_polled(self):
        calls = []
        def runner(arguments, input_data, timeout, environment):
            calls.append(arguments)
            if arguments[:3] == ['gh', 'repo', 'create']:
                return subprocess.CompletedProcess(arguments, 0, stdout='', stderr='')
            return subprocess.CompletedProcess(arguments, 1, stdout='', stderr='HTTP 404: Not Found')
        host = provision.GitHubHost(runner=runner)
        with mock.patch('time.sleep') as sleep:
            with self.assertRaises(provision.ProvisionUncertain):
                host.create_repository(self.request, self.identity())
        self.assertEqual(len(calls), 2)
        sleep.assert_not_called()

    def test_project_lookup_uses_owner_login_and_rejects_ambiguity(self):
        identity = self.identity()
        host = provision.GitHubHost()
        host.owner_view = mock.Mock(return_value={'type': 'User', 'node_id': 'owner-node'})
        marker = self.request['projectTitle'] + provision.resource_markers(identity)['projectTitle']
        host.graphql = mock.Mock(return_value={'user': {'projectsV2': {'nodes': [{'id': 'project-node', 'number': 1, 'title': marker}]}}})
        self.assertEqual(host.find_project(self.request, identity)['id'], 'project-node')
        self.assertEqual(host.graphql.call_args.args[1], {'login': 'alice'})
        host.graphql.return_value['user']['projectsV2']['nodes'].append({'id': 'other', 'number': 2, 'title': marker})
        with self.assertRaises(provision.ProvisionError):
            host.find_project(self.request, identity)

    def test_owner_must_match_the_authenticated_user(self):
        def runner(arguments, input_data, timeout, environment):
            payload = {'type': 'User', 'login': 'alice', 'node_id': 'requested-node'}
            if arguments[-1] == '/user':
                payload = {'type': 'User', 'login': 'other', 'node_id': 'authenticated-node'}
            return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(payload), stderr='')
        with self.assertRaises(provision.ProvisionError):
            provision.GitHubHost(runner=runner).owner_view('alice')

    def test_local_git_reads_disable_optional_locks(self):
        result = subprocess.CompletedProcess(['git'], 0, stdout='', stderr='')
        with mock.patch('tools.council_provision.subprocess.run', return_value=result) as run:
            provision.git_output('/tmp', 'status', '--porcelain')
        self.assertEqual(run.call_args.kwargs['env']['GIT_OPTIONAL_LOCKS'], '0')

    def test_bounded_remote_reads_fail_closed_on_truncation(self):
        identity = self.identity()
        host = provision.GitHubHost()
        host.owner_view = mock.Mock(return_value={'type': 'User', 'node_id': 'owner-node'})
        host.graphql = mock.Mock(return_value={'user': {'projectsV2': {'nodes': [], 'pageInfo': {'hasNextPage': True, 'endCursor': 'next'}}}})
        with self.assertRaises(provision.ProvisionError):
            host.find_project(self.request, identity)
        host.graphql = mock.Mock(return_value={
            'node': {'fields': {'nodes': [], 'pageInfo': {'hasNextPage': True, 'endCursor': 'next'}}},
            'repository': {'projectsV2': {'nodes': [], 'pageInfo': {'hasNextPage': False, 'endCursor': None}}},
        })
        with self.assertRaises(provision.ProvisionError):
            host.project_state({'id': 'project-node', 'repositoryId': 'repository-node'})
        host.call = mock.Mock(return_value=[{'id': index, 'name': 'unrelated'} for index in range(100)])
        with self.assertRaises(provision.ProvisionError):
            host.find_ruleset({'full_name': 'alice/demo-app', 'default_branch': 'main'}, identity)
        host.call = mock.Mock(return_value=[{'title': 'unrelated'} for _ in range(100)])
        with self.assertRaises(provision.ProvisionError):
            host.find_pull_request(self.request, identity)

    def test_real_host_commands_pin_github_host(self):
        result = subprocess.CompletedProcess(['gh'], 0, stdout='{}', stderr='')
        with mock.patch.dict(os.environ, {'GH_HOST': 'attacker.invalid'}), mock.patch('tools.council_provision.subprocess.run', return_value=result) as run:
            provision.GitHubHost().run(['gh', 'api', '/user'])
        self.assertEqual(run.call_args.kwargs['env']['GH_HOST'], 'github.com')

    def test_real_host_protection_uses_journaled_template_tree(self):
        host = provision.GitHubHost()
        host.call = mock.Mock()
        host.find_ruleset = mock.Mock(return_value={'id': 'ruleset-node', 'name': 'expected'})
        repository = {'node_id': 'repository-node', 'full_name': 'alice/demo-app', 'default_branch': 'main', 'head': 'a' * 40, 'tree': 'e' * 40}
        result = host.protect_repository(repository, self.identity(), {'head': 'b' * 40, 'tree': 'e' * 40})
        self.assertEqual(result['id'], 'ruleset-node')
        self.assertEqual(host.call.call_args.args[0][3], 'POST')
        with self.assertRaises(provision.ProvisionError):
            host.protect_repository(repository, self.identity(), {'head': 'a' * 40, 'tree': 'f' * 40})

    def test_project_configuration_recovers_lost_field_and_link_without_duplicates(self):
        for failure in (None, 'Priority', 'project-link'):
            with self.subTest(failure=failure):
                identity = self.identity()
                fields = [{'id': 'Status-id', 'name': 'Status', 'dataType': 'SINGLE_SELECT', 'options': [
                    {'id': 'Todo-id', 'name': 'Todo'}, {'id': 'Done-id', 'name': 'Done'},
                ]}]
                linked = []
                calls = []
                failed = []
                host = provision.GitHubHost()
                def graphql(query, variables):
                    if 'createProjectV2Field' in query or 'updateProjectV2Field' in query:
                        for option in variables.get('singleSelectOptions') or []:
                            self.assertTrue(option.get('color'))
                            self.assertTrue(option.get('description'))
                    if 'createProjectV2Field' in query:
                        name = variables['name']
                        calls.append(name)
                        field = {'id': f'{name}-id', 'name': name, 'dataType': variables['dataType']}
                        if variables.get('singleSelectOptions') is not None:
                            field['options'] = [{'id': f'{name}-{option["name"]}-id', 'name': option['name']} for option in variables['singleSelectOptions']]
                        if variables.get('iterationConfiguration') is not None:
                            field['configuration'] = {'duration': 14}
                        fields.append(field)
                    elif 'updateProjectV2Field' in query:
                        calls.append('update-Status')
                        field = next(item for item in fields if item['id'] == variables['fieldId'])
                        existing = {option['name']: option for option in field['options']}
                        for option in variables['singleSelectOptions']:
                            existing.setdefault(option['name'], {'id': f'Status-{option["name"]}-id', 'name': option['name']})
                        field['options'] = list(existing.values())
                    elif 'linkProjectV2ToRepository' in query:
                        calls.append('project-link')
                        linked.append('project-node')
                    elif 'query($projectId' not in query:
                        self.fail(f'Unexpected GraphQL operation: {query}')
                    if calls and failure == calls[-1] and not failed:
                        failed.append(True)
                        raise provision.ProvisionUncertain(failure)
                    if 'createProjectV2Field' in query or 'updateProjectV2Field' in query or 'linkProjectV2ToRepository' in query:
                        return {}
                    return {
                        'node': {'fields': {'nodes': copy.deepcopy(fields)}},
                        'repository': {'projectsV2': {'nodes': [{'id': value} for value in linked]}},
                    }
                host.graphql = graphql
                project = {'id': 'project-node', 'number': 1, 'repositoryId': 'repository-node'}
                progress = mock.Mock()
                if failure:
                    with self.assertRaises(provision.ProvisionUncertain):
                        host.configure_project(project, identity, progress)
                first = host.configure_project(project, identity, progress)
                self.assertEqual(len(first['fields']), 4)
                self.assertTrue(first['linked'])
                accepted = list(calls)
                second = host.configure_project(project, identity, progress)
                self.assertEqual(second['fields'], first['fields'])
                self.assertEqual(calls, accepted)
                self.assertLessEqual(calls.count('Priority'), 1)
                self.assertLessEqual(calls.count('project-link'), 1)

    def test_permission_denial_is_bounded_and_sanitized(self):
        runner = mock.Mock(return_value=subprocess.CompletedProcess(['gh'], 1, stdout='', stderr='HTTP 403: credential must not escape'))
        host = provision.GitHubHost(runner=runner)
        with self.assertRaises(provision.ProvisionError) as caught:
            host.run(['gh', 'api', '/user'])
        self.assertNotIn('credential must not escape', str(caught.exception))
        self.assertEqual(runner.call_args.args[2], 30)
        self.assertNotIn('GH_TOKEN', runner.call_args.args[3])

    def test_clone_uses_canonical_remote_and_command_scoped_credentials(self):
        host = provision.GitHubHost()
        path = pathlib.Path(self.request['path'])
        calls = []
        def runner(arguments, input_data, timeout, environment):
            calls.append((arguments, environment))
            path.mkdir(parents=True)
            subprocess.run(['git', 'init', '-q', '-b', 'main', str(path)], check=True)
            subprocess.run(['git', '-C', str(path), 'remote', 'add', 'origin', 'https://github.com/alice/demo-app.git'], check=True)
            (path / 'README.md').write_text('# Demo\n')
            subprocess.run(['git', '-C', str(path), 'add', 'README.md'], check=True)
            subprocess.run(['git', '-C', str(path), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
            return subprocess.CompletedProcess(arguments, 0, stdout='', stderr='')
        host.runner = runner
        clone = host.clone_repository(self.request, self.identity())
        self.assertEqual(clone['remote'], 'https://github.com/alice/demo-app.git')
        self.assertEqual(clone['defaultBranch'], 'main')
        arguments, environment = calls[0]
        self.assertEqual(arguments[:4], ['gh', 'repo', 'clone', 'alice/demo-app'])
        self.assertEqual(environment['GIT_TERMINAL_PROMPT'], '0')
        self.assertEqual(environment['GIT_TRACE'], '0')
        self.assertEqual(environment['GIT_CURL_VERBOSE'], '0')
        self.assertEqual(environment['GIT_CONFIG_VALUE_1'], '!gh auth git-credential')
        local_config = subprocess.check_output(['git', '-C', str(path), 'config', '--local', '--list'], text=True)
        self.assertNotIn('credential.helper', local_config)

    def test_rate_limit_is_explicit_and_never_retried(self):
        runner = mock.Mock(side_effect=subprocess.CalledProcessError(1, ['gh'], stderr='HTTP 429 Retry-After: 1'))
        host = provision.GitHubHost(runner=runner)
        with self.assertRaises(provision.ProvisionRateLimited):
            host.run(['gh', 'api', '/rate_limit'])
        self.assertEqual(runner.call_count, 1)


class FakeHost:
    def __init__(self, fail_at=None):
        self.fail_at = fail_at
        self.failed = False
        self.calls = []
        self.mutations = []
        self.repository = None
        self.ruleset = None
        self.project = None
        self.fields = []
        self.linked = False
        self.field_mutations = []
        self.clone = None
        self.clone_expected = None
        self.pr = None
        self.setup_head = None
        self.template = {'node_id': 'template-node', 'is_template': True, 'default_branch': 'main', 'head': 'a' * 40, 'tree': 'e' * 40}
        self.owner = {'type': 'User', 'node_id': 'owner-node', 'plan': {'name': 'pro'}}

    def auth_scopes(self):
        return {'repo', 'project'}

    def owner_view(self, owner):
        return self.owner

    def template_view(self, template):
        return self.template

    def repository_view(self, repository):
        return self.repository

    def maybe_fail(self, phase):
        self.calls.append(phase)
        if self.fail_at == phase and not self.failed:
            self.failed = True
            raise provision.ProvisionUncertain(phase)

    def create_repository(self, request, identity):
        self.mutations.append('repository')
        self.repository = {
            'node_id': 'repository-node', 'full_name': request['repository'], 'default_branch': 'main', 'head': 'a' * 40, 'tree': 'e' * 40,
            'description': provision.resource_markers(identity)['repositoryDescription'],
            'html_url': f"https://github.com/{request['repository']}",
            'permissions': {'admin': True},
        }
        self.maybe_fail('repository-created')
        return self.repository

    def find_repository(self, request, identity):
        if not self.repository:
            return None
        expected = provision.resource_markers(identity)['repositoryDescription']
        return self.repository if self.repository.get('description') == expected else None

    def protect_repository(self, repository, identity, template):
        if repository.get('tree') != template['tree']:
            raise provision.ProvisionError('Generated repository does not match the preflight template tree')
        self.mutations.append('ruleset')
        self.ruleset = {'id': 'ruleset-node', 'name': provision.resource_markers(identity)['rulesetName']}
        self.maybe_fail('repository-protected')
        return self.ruleset

    def find_ruleset(self, repository, identity):
        if not self.ruleset:
            return None
        expected = provision.resource_markers(identity)['rulesetName']
        return self.ruleset if self.ruleset.get('name') == expected else None

    def create_project(self, request, identity):
        self.mutations.append('project')
        self.project = {
            'id': 'project-node', 'number': 1,
            'title': provision.resource_markers(identity)['projectTitle'],
        }
        self.maybe_fail('project-created')
        return self.project

    def find_project(self, request, identity):
        if not self.project:
            return None
        expected = provision.resource_markers(identity)['projectTitle']
        if self.project.get('title') != expected:
            raise provision.ProvisionError('Existing Project identity conflicts with the request')
        return self.project

    def project_state(self, project):
        return provision.GitHubHost.project_state(self, project)

    def configure_project(self, project, identity, progress=None):
        self.mutations.append('project-fields')
        return provision.GitHubHost.configure_project(self, project, identity, progress)

    def graphql(self, query, variables):
        if 'createProjectV2Field' in query:
            name = variables['name']
            field = {'id': f'{name}-id', 'name': name, 'dataType': variables['dataType']}
            if variables.get('singleSelectOptions') is not None:
                field['options'] = [{'id': f'{name}-{option["name"]}-id', 'name': option['name']} for option in variables['singleSelectOptions']]
            if variables.get('iterationConfiguration') is not None:
                field['configuration'] = {'duration': 14}
            self.fields.append(field)
            self.field_mutations.append(name)
            self.maybe_fail(f'project-field:{name}')
            return {}
        if 'updateProjectV2Field' in query:
            field = next(item for item in self.fields if item['id'] == variables['fieldId'])
            field['options'] = [{'id': f'{field["name"]}-{option["name"]}-id', 'name': option['name']} for option in variables['singleSelectOptions']]
            self.maybe_fail(f'project-options:{field["name"]}')
            return {}
        if 'linkProjectV2ToRepository' in query:
            self.linked = True
            self.field_mutations.append('project-link')
            self.maybe_fail('project-link')
            return {}
        return {
            'node': {'fields': {'nodes': copy.deepcopy(self.fields)}},
            'repository': {'projectsV2': {'nodes': [{'id': 'project-node'}] if self.linked else []}},
        }

    def remote_tree(self, repository, head):
        if repository == 'lucianhanga/ai-council-github-template':
            return self.template['tree']
        return self.repository.get('tree', 'e' * 40)

    def find_clone(self, request, expected_head):
        self.clone_expected = expected_head
        return provision.GitHubHost.find_clone(self, request, self.clone['head'] if self.clone else expected_head)

    def clone_repository(self, request, identity):
        self.mutations.append('clone')
        path = pathlib.Path(request['path'])
        if path.exists() and any(path.iterdir()):
            raise provision.ProvisionError('Clone path is occupied or unrelated')
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(path)], check=True)
        subprocess.run(['git', '-C', str(path), 'remote', 'add', 'origin', f"https://github.com/{request['repository']}.git"], check=True)
        (path / 'README.md').write_text('# Demo\n')
        subprocess.run(['git', '-C', str(path), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(path), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        self.clone = {'path': str(path), 'head': subprocess.check_output(['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True).strip()}
        self.maybe_fail('cloned')
        return self.clone

    def setup_pull_request(self, request, identity, clone):
        self.mutations.append('setup-pr')
        self.setup_head = 'd' * 40
        self.pr = {
            'number': 1, 'url': f"https://github.com/{request['repository']}/pull/1",
            'headSha': clone['head'], 'headRefOid': self.setup_head, 'base': 'main', 'state': 'OPEN', 'mergeCommit': None,
        }
        self.maybe_fail('setup-pr-created')
        return self.pr

    def find_setup_head(self, identity, clone):
        return self.setup_head

    def find_pull_request(self, request, identity):
        if not self.pr:
            return None
        return self.pr if self.pr['state'] in ('OPEN', 'MERGED') else None


class ProvisioningFlowTests(unittest.TestCase):
    setUp = ProvisioningCase.setUp
    identity = ProvisioningCase.identity
    def test_complete_original_provision_is_ordered_and_stops_for_human_merge(self):
        host = FakeHost()
        result = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(result['phase'], 'awaiting-human-merge')
        self.assertEqual(host.mutations, ['repository', 'ruleset', 'project', 'project-fields', 'clone', 'setup-pr'])
        self.assertTrue(pathlib.Path(self.request['path'], '.git').exists())
        config = json.loads(pathlib.Path(self.request['path'], '.ai/council/project.json').read_text())
        self.assertEqual(config['delivery']['authStatus'], 'pending-app')
        self.assertEqual(config['test_command'], provision.DEFAULT_TEST_COMMAND)
        journal = provision.load_journal(self.journals, result['requestKey'])
        self.assertEqual(journal['accepted']['repository']['node_id'], 'repository-node')
        self.assertNotIn('permissions', journal['accepted']['repository'])
        self.assertNotIn('html_url', journal['accepted']['repository'])
        self.assertEqual(journal['accepted']['pr']['number'], 1)

    def test_generated_new_root_commit_with_equal_tree_is_accepted(self):
        host = FakeHost()
        original = host.create_repository
        def new_root(request, identity):
            repository = original(request, identity)
            repository['head'] = 'b' * 40
            return repository
        host.create_repository = new_root
        result = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(result['template']['head'], 'a' * 40)
        self.assertEqual(result['accepted']['repository']['head'], 'b' * 40)
        self.assertEqual(result['accepted']['repository']['tree'], 'e' * 40)

    def test_generated_tree_mismatch_is_never_accepted_or_protected(self):
        host = FakeHost()
        original = host.create_repository
        def mismatch(request, identity):
            repository = original(request, identity)
            repository['tree'] = 'f' * 40
            return repository
        host.create_repository = mismatch
        with self.assertRaises(provision.ProvisionError):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        journal = provision.load_journal(self.journals, provision.request_key(self.request))
        self.assertNotIn('repository', journal['accepted'])
        self.assertNotIn('ruleset', host.mutations)

    def test_reconcile_rejects_repository_tree_mismatch(self):
        host = FakeHost(fail_at='repository-created')
        with self.assertRaises(provision.ProvisionUncertain):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        host.repository['tree'] = 'f' * 40
        with self.assertRaises(provision.ProvisionError):
            provision.provision(self.request, 'reconcile', host=host, journal_root=self.journals)
        journal = provision.load_journal(self.journals, provision.request_key(self.request))
        self.assertNotIn('repository', journal['accepted'])

    def test_clone_recovery_uses_generated_commit_not_template_commit(self):
        host = FakeHost(fail_at='cloned')
        original = host.create_repository
        def generated_root(request, identity):
            repository = original(request, identity)
            repository['head'] = 'b' * 40
            return repository
        host.create_repository = generated_root
        with self.assertRaises(provision.ProvisionUncertain):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        result = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(host.clone_expected, 'b' * 40)

    def test_pre_tree_journal_recovers_ids_from_journaled_commits(self):
        host = FakeHost()
        identity = self.identity()
        journal = provision.new_journal(identity, self.request)
        journal['template'] = {'node_id': 'template-node', 'head': 'a' * 40}
        repository = host.create_repository(self.request, identity)
        repository.pop('tree')
        provision.advance_journal(journal, 'repository-created', {'repository': repository})
        provision.write_journal(self.journals, journal)
        result = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(result['template']['tree'], 'e' * 40)
        self.assertEqual(result['accepted']['repository']['tree'], 'e' * 40)
        self.assertEqual(host.mutations.count('repository'), 1)

    def test_repeat_apply_has_no_duplicate_mutation(self):
        host = FakeHost()
        first = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        calls = list(host.calls)
        second = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(second['requestId'], first['requestId'])
        self.assertEqual(host.mutations, ['repository', 'ruleset', 'project', 'project-fields', 'clone', 'setup-pr'])
        self.assertEqual(host.calls, calls)

    def test_lost_repository_response_reconciles_before_mutation(self):
        host = FakeHost(fail_at='repository-created')
        with self.assertRaises(provision.ProvisionUncertain):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        result = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(host.mutations.count('repository'), 1)

    def test_lost_project_ruleset_and_pr_responses_are_adopted(self):
        for phase in ('repository-protected', 'project-created', 'setup-pr-created'):
            with self.subTest(phase=phase):
                request = dict(
                    self.request, name=f'demo-{phase}', repository=f'alice/demo-{phase}',
                    path=str(self.root / phase),
                )
                host = FakeHost(fail_at=phase)
                with self.assertRaises(provision.ProvisionUncertain):
                    provision.provision(request, 'apply', host=host, journal_root=self.journals / phase)
                result = provision.provision(request, 'apply', host=host, journal_root=self.journals / phase)
                self.assertEqual(result['status'], 'awaiting-human-merge')
                key = {'repository-protected': 'ruleset', 'project-created': 'project', 'setup-pr-created': 'setup-pr'}[phase]
                self.assertEqual(host.mutations.count(key), 1)

    def test_lost_field_and_link_responses_reconcile_without_duplicate_mutation(self):
        for failure in ('project-field:Priority', 'project-link'):
            with self.subTest(failure=failure):
                request = dict(
                    self.request, name=f'demo-{failure.replace(":", "-")}',
                    repository=f'alice/demo-{failure.replace(":", "-")}',
                    path=str(self.root / failure.replace(':', '-')),
                )
                journals = self.journals / failure.replace(':', '-')
                host = FakeHost(fail_at=failure)
                with self.assertRaises(provision.ProvisionUncertain):
                    provision.provision(request, 'apply', host=host, journal_root=journals)
                journal = provision.load_journal(journals, provision.request_key(request))
                self.assertIn(failure, journal['markerAbsence'])
                mutations = list(host.field_mutations)
                reconciled = provision.provision(request, 'reconcile', host=host, journal_root=journals)
                self.assertNotIn(failure, reconciled['markerAbsence'])
                self.assertEqual(host.field_mutations, mutations)
                result = provision.provision(request, 'apply', host=host, journal_root=journals)
                self.assertEqual(result['status'], 'awaiting-human-merge')
                self.assertEqual(host.field_mutations.count('Priority'), 1)
                self.assertEqual(host.field_mutations.count('project-link'), 1)

    def test_related_dirty_clone_is_refused_without_changes(self):
        host = FakeHost()
        host.clone_repository(self.request, self.identity())
        path = pathlib.Path(self.request['path'])
        dirty = path / 'README.md'
        dirty.write_text('local work\n')
        before = dirty.read_bytes()
        with self.assertRaises(provision.ProvisionError):
            host.find_clone(self.request, host.clone['head'])
        self.assertEqual(dirty.read_bytes(), before)
        self.assertEqual(subprocess.check_output(['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True).strip(), host.clone['head'])

    def test_lost_clone_response_recovers_without_recloning(self):
        host = FakeHost(fail_at='cloned')
        with self.assertRaises(provision.ProvisionUncertain):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        head = subprocess.check_output(['git', '-C', self.request['path'], 'rev-parse', 'HEAD'], text=True).strip()
        reconciled = provision.provision(self.request, 'reconcile', host=host, journal_root=self.journals)
        self.assertEqual(reconciled['accepted']['clone']['head'], head)
        self.assertEqual(host.mutations.count('clone'), 1)
        result = provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(host.mutations.count('clone'), 1)

    def test_recovered_pr_must_match_generated_setup_head(self):
        host = FakeHost(fail_at='setup-pr-created')
        with self.assertRaises(provision.ProvisionUncertain):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        host.pr['headRefOid'] = 'b' * 40
        with self.assertRaises(provision.ProvisionError):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        journal = provision.load_journal(self.journals, provision.request_key(self.request))
        self.assertNotIn('pr', journal['accepted'])

    def test_status_and_reconcile_do_not_mutate_remote_or_git(self):
        host = FakeHost()
        provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        before = list(host.mutations)
        for action in ('status', 'reconcile'):
            with self.subTest(action=action):
                result = provision.provision(self.request, action, host=host, journal_root=self.journals)
                self.assertIn(result['status'], ('awaiting-human-merge', 'complete'))
                self.assertEqual(host.mutations, before)

    def test_status_completes_only_with_exact_merged_pr_and_commit(self):
        host = FakeHost()
        provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        host.pr['state'] = 'MERGED'
        host.pr['mergeCommit'] = {'oid': 'c' * 40}
        before = list(host.mutations)
        result = provision.provision(self.request, 'status', host=host, journal_root=self.journals)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['phase'], 'complete')
        self.assertEqual(result['accepted']['merge']['oid'], 'c' * 40)
        self.assertEqual(host.mutations, before)

    def test_saturated_journal_blocks_before_remote_or_local_mutation(self):
        identity = self.identity()
        journal = provision.new_journal(identity, self.request)
        provision.write_journal(self.journals, journal)
        path = provision.journal_path(self.journals, identity['requestKey'])
        journal['accepted']['oversized'] = 'x' * provision.MAX_JOURNAL_BYTES
        path.write_text(json.dumps(journal))
        path.chmod(0o600)
        host = FakeHost()
        with self.assertRaises(provision.ProvisionError):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(host.mutations, [])
        self.assertFalse(pathlib.Path(self.request['path']).exists())

    def test_pending_app_blocks_ambient_host_jobs_but_existing_config_remains(self):
        from tools import council_host_jobs
        config_root = self.root / 'new repo'
        config_root.mkdir()
        (config_root / '.ai/council').mkdir(parents=True)
        config = {
            'schema': 1, 'profile': 'python', 'test_command': 'python3 -m unittest',
            'delivery': {'repository': 'alice/demo-app', 'authStatus': 'pending-app'},
        }
        (config_root / '.ai/council/project.json').write_text(json.dumps(config))
        with self.assertRaises(council_host_jobs.HostJobError):
            council_host_jobs.repository(config_root)
        config['delivery'].pop('authStatus')
        (config_root / '.ai/council/project.json').write_text(json.dumps(config))
        self.assertEqual(council_host_jobs.repository(config_root), 'alice/demo-app')
        with mock.patch.object(council_host_jobs, 'load_delivery_config', return_value={'repository': 'alice/demo-app', 'authStatus': 'pending-app'}), mock.patch.object(council_host_jobs, 'publish_plan') as publish:
            with self.assertRaises(council_host_jobs.HostJobError):
                council_host_jobs.execute(config_root, {'action': 'publish', 'revision': 'a' * 64})
            publish.assert_not_called()


    def test_occupied_path_fails_before_any_remote_mutation(self):
        path = pathlib.Path(self.request['path'])
        path.mkdir()
        (path / 'unrelated.txt').write_text('preserve')
        host = FakeHost()
        with self.assertRaises(provision.ProvisionError):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(host.mutations, [])
        self.assertEqual((path / 'unrelated.txt').read_text(), 'preserve')

    def test_preexisting_project_marker_conflicts_before_any_create(self):
        host = FakeHost()
        identity = self.identity()
        host.project = {'id': 'preexisting', 'number': 99, 'title': provision.resource_markers(identity)['projectTitle']}
        with self.assertRaises(provision.ProvisionError):
            provision.provision(self.request, 'apply', host=host, journal_root=self.journals)
        self.assertEqual(host.mutations, [])
        self.assertEqual(host.project['id'], 'preexisting')

    def test_symlink_parent_aliases_share_one_path_lock(self):
        real = self.root / 'real'
        real.mkdir()
        (self.root / 'alias').symlink_to(real, target_is_directory=True)
        first = dict(self.request, path=str(real / 'clone'))
        second = dict(self.request, name='other', repository='alice/other', path=str(self.root / 'alias/clone'), projectTitle='Other')
        provision.validate_request(first)
        provision.validate_request(second)
        active = 0
        maximum = 0
        guard = threading.Lock()
        def worker(request):
            nonlocal active, maximum
            identity = provision.identity_for_request(request, self.journals)
            with provision.target_locks(self.journals, identity, request):
                with guard:
                    active += 1
                    maximum = max(maximum, active)
                threading.Event().wait(0.02)
                with guard:
                    active -= 1
        threads = [threading.Thread(target=worker, args=(request,)) for request in (first, second)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(first['path'], second['path'])
        self.assertEqual(maximum, 1)

    def test_concurrent_different_requests_cannot_both_create_target_repository(self):
        first = dict(self.request, name='shared-repo', repository='alice/shared-repo')
        second = dict(first, projectTitle='Second independent request')
        host = FakeHost()
        errors = []
        def run(request):
            try:
                provision.provision(request, 'apply', host=host, journal_root=self.journals)
            except Exception as error:
                errors.append(error)
        first_thread = threading.Thread(target=run, args=(first,))
        second_thread = threading.Thread(target=run, args=(second,))
        first_thread.start()
        second_thread.start()
        first_thread.join()
        second_thread.join()
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], provision.ProvisionError)
        self.assertEqual(host.mutations.count('repository'), 1)

    def test_concurrent_same_request_reuses_one_journal_identity(self):
        results = []
        errors = []
        host = FakeHost(fail_at='repository-created')
        def run():
            try:
                results.append(provision.provision(self.request, 'apply', host=host, journal_root=self.journals))
            except Exception as error:
                errors.append(error)
        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(len(errors), 1, errors)
        self.assertIsInstance(errors[0], provision.ProvisionUncertain)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['requestId'], provision.load_journal(self.journals, provision.request_key(self.request))['requestId'])
        self.assertEqual(host.mutations.count('repository'), 1)
        self.assertEqual(len(list(self.journals.glob('*.json'))), 1)

    def test_preexisting_project_identity_conflicts_instead_of_duplicating(self):
        host = FakeHost()
        host.project = {'id': 'other-project', 'number': 99, 'title': 'Unrelated Project'}
        identity = self.identity()
        journal = provision.new_journal(identity, self.request)
        journal['markerAbsence'] = ['project']
        with self.assertRaises(provision.ProvisionError):
            provision.reconcile_resources(host, self.request, identity, journal)

    def test_clone_rejects_occupied_or_conflicting_existing_repository(self):
        host = FakeHost()
        clone_path = pathlib.Path(self.request['path'])
        clone_path.mkdir()
        (clone_path / 'unrelated.txt').write_text('preserve me')
        host = provision.GitHubHost(runner=mock.Mock())
        with self.assertRaises(provision.ProvisionError):
            host.clone_repository(self.request, self.identity())
        self.assertEqual((clone_path / 'unrelated.txt').read_text(), 'preserve me')

    def test_configuration_preserves_project_fields_and_never_follows_symlinks(self):
        clone_path = pathlib.Path(self.request['path'])
        config_path = clone_path / '.ai/council/project.json'
        config_path.parent.mkdir(parents=True)
        config_path.write_text(json.dumps({'schema': 1, 'profile': 'custom', 'test_command': 'make test', 'projectOwned': {'keep': True}, 'delivery': {'old': True}}))
        clone = {'path': str(clone_path)}
        provision.write_delivery_config(clone, {'version': 1, 'authStatus': 'pending-app'})
        written = json.loads(config_path.read_text())
        self.assertEqual(written['profile'], 'custom')
        self.assertEqual(written['test_command'], 'make test')
        self.assertEqual(written['projectOwned'], {'keep': True})
        original = config_path.read_bytes()
        config_path.unlink()
        outside = self.root / 'outside.json'
        outside.write_text('preserve')
        config_path.symlink_to(outside)
        with self.assertRaises(provision.ProvisionError):
            provision.write_delivery_config(clone, {'version': 2})
        self.assertEqual(outside.read_text(), 'preserve')
        self.assertTrue(config_path.is_symlink())
        config_path.unlink()
        config_path.write_bytes(original)
        (clone_path / '.ai').rename(clone_path / 'original-ai')
        (clone_path / '.ai').symlink_to(self.root)
        with self.assertRaises(provision.ProvisionError):
            provision.write_delivery_config(clone, {'version': 3})
        self.assertFalse((self.root / 'council/project.json').exists())

    def test_setup_push_and_pr_use_exact_head_and_no_persistent_helper_changes(self):
        host = provision.GitHubHost()
        clone_path = pathlib.Path(self.request['path'])
        clone_path.mkdir()
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(clone_path)], check=True)
        (clone_path / 'README.md').write_text('# Demo\n')
        subprocess.run(['git', '-C', str(clone_path), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(clone_path), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        (clone_path / '.ai/council').mkdir(parents=True)
        identity = self.identity()
        clone = {'path': str(clone_path), 'head': subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip(), 'defaultBranch': 'main'}
        provision.write_delivery_config(clone, {'version': 1})
        calls = []
        push_calls = []
        def runner(arguments, input_data, timeout, environment):
            calls.append((arguments, environment))
            if 'push' in arguments:
                push_calls.append(arguments)
                return subprocess.CompletedProcess(arguments, 0, stdout='', stderr='')
            if arguments[:2] == ['gh', 'pr']:
                if '--json' in arguments:
                    url = next(value for value in arguments if value.startswith('https://github.com/'))
                    current_head = subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip()
                    payload = {'number': int(url.rsplit('/', 1)[-1]), 'url': url, 'headRefName': provision.resource_markers(identity)['setupBranch'], 'baseRefName': 'main', 'headRefOid': current_head, 'state': 'OPEN'}
                    return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(payload), stderr='')
                return subprocess.CompletedProcess(arguments, 0, stdout=f"https://github.com/{self.request['repository']}/pull/{7 if 'test_setup_push' in self.id() else 8}\n", stderr='')
            if 'rulesets' in arguments[-1]:
                return subprocess.CompletedProcess(arguments, 0, stdout='[{"id":"ruleset-node"}]', stderr='')
            if 'git/ref' in arguments[-1]:
                if not push_calls:
                    raise subprocess.CalledProcessError(1, arguments, stderr='HTTP 404')
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({'object': {'sha': subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip()}}), stderr='')
            return subprocess.CompletedProcess(arguments, 0, stdout='{}', stderr='')
        host.runner = runner
        result = host.setup_pull_request(self.request, identity, clone)
        self.assertEqual(result['number'], 7)
        pushed = next(arguments for arguments, environment in calls if 'push' in arguments)
        self.assertIn('credential.helper=!gh auth git-credential', pushed)
        config = subprocess.check_output(['git', '-C', str(clone_path), 'config', '--local', '--list'], text=True)
        self.assertNotIn('credential.helper', config)
        self.assertEqual(config_path_mode(clone_path), 0o600)

    def test_lost_pr_response_reuses_existing_setup_branch_and_commit(self):
        host = provision.GitHubHost()
        clone_path = pathlib.Path(self.request['path'])
        clone_path.mkdir()
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(clone_path)], check=True)
        (clone_path / 'README.md').write_text('# Demo\n')
        subprocess.run(['git', '-C', str(clone_path), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(clone_path), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        identity = self.identity()
        clone = {'path': str(clone_path), 'head': subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip(), 'defaultBranch': 'main'}
        provision.write_delivery_config(clone, {'version': 1})
        create_calls = []
        push_calls = []
        def runner(arguments, input_data, timeout, environment):
            if 'git/ref' in arguments[-1]:
                if not push_calls:
                    raise subprocess.CalledProcessError(1, arguments, stderr='HTTP 404')
                head = subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip()
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({'object': {'sha': head}}), stderr='')
            if 'push' in arguments:
                push_calls.append(arguments)
                return subprocess.CompletedProcess(arguments, 0, stdout='', stderr='')
            if arguments[:3] == ['gh', 'pr', 'create']:
                create_calls.append(arguments)
                if len(create_calls) == 1:
                    raise subprocess.CalledProcessError(1, arguments, stderr='lost PR response')
                return subprocess.CompletedProcess(arguments, 0, stdout='https://github.com/alice/demo-app/pull/9\n', stderr='')
            if arguments[:3] == ['gh', 'pr', 'view']:
                head = subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip()
                payload = {'number': 9, 'url': 'https://github.com/alice/demo-app/pull/9', 'headRefName': provision.resource_markers(identity)['setupBranch'], 'baseRefName': 'main', 'headRefOid': head, 'state': 'OPEN'}
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(payload), stderr='')
            return subprocess.CompletedProcess(arguments, 0, stdout='{}', stderr='')
        host.runner = runner
        with self.assertRaises(provision.ProvisionError):
            host.setup_pull_request(self.request, identity, clone)
        first_head = subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip()
        result = host.setup_pull_request(self.request, identity, clone)
        self.assertEqual(result['number'], 9)
        self.assertEqual(subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip(), first_head)
        self.assertEqual(len(create_calls), 2)
        self.assertEqual(len(push_calls), 1)

    def test_lost_setup_push_reconciles_remote_head_before_pr_creation(self):
        host = provision.GitHubHost()
        clone_path = pathlib.Path(self.request['path'])
        clone_path.mkdir()
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(clone_path)], check=True)
        (clone_path / 'README.md').write_text('# Demo\n')
        subprocess.run(['git', '-C', str(clone_path), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(clone_path), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        (clone_path / '.ai/council').mkdir(parents=True)
        identity = self.identity()
        clone = {'path': str(clone_path), 'head': subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip(), 'defaultBranch': 'main'}
        provision.write_delivery_config(clone, {'version': 1})
        calls = []
        push_attempts = []
        def runner(arguments, input_data, timeout, environment):
            calls.append(arguments)
            if 'push' in arguments:
                push_attempts.append(arguments)
                if len(push_attempts) == 1:
                    raise subprocess.CalledProcessError(1, arguments, stderr='lost push response')
                return subprocess.CompletedProcess(arguments, 0, stdout='', stderr='')
            if 'git/ref' in arguments[-1]:
                if not push_attempts:
                    raise subprocess.CalledProcessError(1, arguments, stderr='HTTP 404')
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({'object': {'sha': subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip()}}), stderr='')
            if arguments[:2] == ['gh', 'pr']:
                if '--json' in arguments:
                    url = next(value for value in arguments if value.startswith('https://github.com/'))
                    current_head = subprocess.check_output(['git', '-C', str(clone_path), 'rev-parse', 'HEAD'], text=True).strip()
                    payload = {'number': int(url.rsplit('/', 1)[-1]), 'url': url, 'headRefName': provision.resource_markers(identity)['setupBranch'], 'baseRefName': 'main', 'headRefOid': current_head, 'state': 'OPEN'}
                    return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(payload), stderr='')
                return subprocess.CompletedProcess(arguments, 0, stdout=f"https://github.com/{self.request['repository']}/pull/8\n", stderr='')
            return subprocess.CompletedProcess(arguments, 0, stdout='{}', stderr='')
        host.runner = runner
        result = host.setup_pull_request(self.request, identity, clone)
        self.assertEqual(result['number'], 8)
        self.assertIn('push', [arguments for arguments in calls if 'push' in arguments][-1])


def config_path_mode(clone_path):
    return (clone_path / '.ai/council/project.json').stat().st_mode & 0o777


if __name__ == '__main__':
    unittest.main()
