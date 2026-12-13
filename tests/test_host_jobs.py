import http.client
import json
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

from tools import council_github_app, council_host_jobs, council_jobs
from tools.council_host_jobs import HostJobServer, HostJobError


class HostJobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        environment = mock.patch.dict(os.environ, {'AI_COUNCIL_HOST_CONFIG_HOME': str(self.root / 'host-config')})
        environment.start()
        self.addCleanup(environment.stop)
        (self.root / '.ai/council').mkdir(parents=True)
        (self.root / '.ai/council/project.json').write_text(json.dumps({'delivery': {'repository': 'owner/repo'}}))
        self.server = HostJobServer(self.root)
        self.addCleanup(self.server.close)

    def request(self, payload, token=None, worktree=None):
        payload = dict(payload, idempotencyKey=payload.get('idempotencyKey', f"{payload.get('action')}-0001"))
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        self.addCleanup(connection.close)
        headers = {'Authorization': f'Bearer {token or self.server.token}', 'Content-Type': 'application/json'}
        if worktree is not None:
            headers['X-Council-Worktree'] = worktree
        connection.request('POST', '/jobs', json.dumps(payload), headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    def wait_for_job(self, job_id):
        import time
        for _ in range(100):
            record = council_jobs.get_job(self.root, job_id)
            if record['status'] not in ('accepted', 'running'):
                return record
            time.sleep(0.01)
        self.fail('host job did not finish')

    def test_publication_uses_exact_revision_and_loopback_token(self):
        self.assertEqual(self.server.httpd.server_address[0], '127.0.0.1')
        self.assertEqual(self.server.token_path.stat().st_mode & 0o777, 0o600)
        with mock.patch('tools.council_host_jobs.publish_plan', return_value={'status': 'complete'}) as publish:
            status, result = self.request({'action': 'publish', 'revision': 'a' * 64})
            self.assertEqual(status, 202)
            self.assertEqual(self.wait_for_job(result['jobId'])['status'], 'completed')
        publish.assert_called_once_with(self.root.resolve(), apply=True, revision='a' * 64)
        self.assertEqual(self.request({'action': 'publish', 'revision': 'a' * 64}, token='wrong')[0], 403)
        self.assertEqual(self.request({'action': 'unknown'})[0], 400)
        self.assertEqual(self.request({'action': 'publish', 'revision': 'a' * 64, 'token': 'secret'})[0], 400)

    def test_duplicate_broker_start_does_not_recover_live_jobs(self):
        record = council_jobs.submit_job(self.root, 'host-publish', {'revision': 'a' * 64}, 'publish-live-0001', worker='host')
        with self.assertRaises(OSError):
            HostJobServer(self.root)
        self.assertEqual(council_jobs.get_job(self.root, record['jobId'])['status'], 'accepted')

    def test_publication_maps_real_journal_to_bounded_evidence(self):
        journal = {
            'schema': 2, 'repository': 'owner/repo', 'revision': 'a' * 64, 'status': 'complete',
            'items': {'DOC-001': {'number': 42}}, 'milestones': {},
            'completedOperations': [{'action': 'create-issue', 'number': 42}],
        }
        with mock.patch('tools.council_host_jobs.publish_plan', return_value=journal):
            status, result = self.request({'action': 'publish', 'revision': 'a' * 64})
            self.assertEqual(status, 202)
            final = self.wait_for_job(result['jobId'])
        self.assertEqual(final['status'], 'completed', final)
        self.assertEqual(final['evidence']['status'], 'complete')
        self.assertNotIn('items', final['evidence'])
        self.assertNotIn('completedOperations', final['evidence'])

    def test_publication_rejects_unconfined_worktree_header(self):
        with mock.patch('tools.council_host_jobs.publish_plan') as publish:
            status, _ = self.request(
                {'action': 'publish', 'revision': 'a' * 64, 'idempotencyKey': 'publish-unconfined-0001'},
                worktree='../outside',
            )
        self.assertEqual(status, 400)
        publish.assert_not_called()

    def test_idempotent_replay_does_not_start_a_duplicate_worker(self):
        with mock.patch('tools.council_host_jobs.threading.Thread') as thread:
            from tools.council_host_jobs import submit_host_job
            first = submit_host_job(self.root, {'action': 'publish', 'revision': 'a' * 64}, 'publish-0001')
            repeated = submit_host_job(self.root, {'action': 'publish', 'revision': 'a' * 64}, 'publish-0001')
        self.assertEqual(repeated['jobId'], first['jobId'])
        self.assertEqual(thread.call_count, 1)
        thread.return_value.start.assert_called_once_with()

    def test_uncertain_host_recovery_binds_original_work_and_worktree(self):
        task = self.root / '.cao/task'
        other = self.root / '.cao/other'
        task.mkdir(parents=True)
        other.mkdir(parents=True)
        from tools.council_host_jobs import submit_host_job
        with mock.patch('tools.council_host_jobs.threading.Thread') as thread:
            original = submit_host_job(
                self.root, {'action': 'publish', 'revision': 'a' * 64}, 'publish-0001', execution_root=task,
            )
            council_jobs.recover_jobs(self.root, worker='host')
            with self.assertRaises(council_jobs.JobError):
                submit_host_job(
                    self.root, {'action': 'publish', 'revision': 'b' * 64}, 'publish-0002', execution_root=task,
                )
            recovered = submit_host_job(
                self.root,
                {'action': 'publish', 'revision': 'a' * 64, 'recoveryJobId': original['jobId'], 'recoveryKey': 'publish-0001'},
                'publish-0002', execution_root=task,
            )
        self.assertEqual(recovered['jobId'], original['jobId'])
        self.assertEqual(thread.call_count, 2)
        self.assertEqual(thread.call_args.kwargs['args'][3], task.resolve())

    def test_pr_create_and_merge_require_exact_head_base_and_green_checks(self):
        calls = []
        def runner(arguments, **kwargs):
            calls.append(arguments)
            if arguments[:3] == ['gh', 'pr', 'list']:
                return subprocess.CompletedProcess(arguments, 0, stdout='[]', stderr='')
            if arguments[:3] == ['gh', 'pr', 'create']:
                return subprocess.CompletedProcess(arguments, 0, stdout='https://github.com/owner/repo/pull/83\n', stderr='')
            if arguments[:3] == ['gh', 'pr', 'view']:
                number = arguments[2]
                if any('statusCheckRollup' in argument for argument in arguments):
                    return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({
                        'number': 83, 'headRefName': 'feature', 'baseRefName': 'main', 'headRefOid': 'a' * 40,
                        'statusCheckRollup': [{'conclusion': 'SUCCESS', 'status': 'COMPLETED'}],
                        'state': 'OPEN', 'mergeCommit': None, 'url': 'https://github.com/owner/repo/pull/83',
                    }), stderr='')
                state = 'OPEN' if arguments[3].startswith('https://') else 'MERGED'
                return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({
                    'number': 83, 'headRefName': 'feature', 'baseRefName': 'main', 'headRefOid': 'a' * 40, 'url': 'https://github.com/owner/repo/pull/83',
                    'state': state, 'mergeCommit': {'oid': 'b' * 40},
                }), stderr='')
            if arguments[:3] == ['gh', 'pr', 'merge']:
                return subprocess.CompletedProcess(arguments, 0, stdout='Merged\n', stderr='')
            if arguments[:2] == ['gh', 'api']:
                return subprocess.CompletedProcess(arguments, 0, stdout='{"contexts": []}', stderr='')
            raise AssertionError(arguments)
        evidence = {'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'headSha': 'a' * 40}
        with mock.patch('tools.council_host_jobs.run_gh', side_effect=runner), \
                mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence):
            status, created = self.request({'action': 'pr-create', 'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'title': 'Feature', 'body': 'Evidence'})
            self.assertEqual(status, 202)
            created = self.wait_for_job(created['jobId'])
            status, merged = self.request({'action': 'pr-merge', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40})
            self.assertEqual(status, 202, merged)
            merged = self.wait_for_job(merged['jobId'])
        self.assertEqual(created['status'], 'completed', created)
        self.assertEqual(created['evidence']['number'], '83')
        self.assertEqual(merged['evidence']['state'], 'MERGED')
        self.assertTrue(any(call[:3] == ['gh', 'pr', 'merge'] for call in calls))
        views = [call for call in calls if call[:3] == ['gh', 'pr', 'view']]
        self.assertTrue(views)
        for view in views:
            if view[3].startswith('https://'):
                self.assertEqual(view[3], 'https://github.com/owner/repo/pull/83')
            else:
                self.assertIn('--repo', view)
                self.assertIn('owner/repo', view)

    def test_pr_checks_report_green_evidence(self):
        def runner(arguments, **kwargs):
            if arguments[:2] == ['gh', 'api']:
                return subprocess.CompletedProcess(arguments, 0, stdout='{"contexts": []}', stderr='')
            return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({
                'number': 83, 'headRefName': 'feature', 'baseRefName': 'main', 'headRefOid': 'a' * 40,
                'statusCheckRollup': [{'conclusion': 'SUCCESS', 'status': 'COMPLETED'}],
                'state': 'OPEN', 'mergeCommit': None, 'url': 'https://github.com/owner/repo/pull/83',
            }), stderr='')
        evidence = {'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'headSha': 'a' * 40}
        with mock.patch('tools.council_host_jobs.run_gh', side_effect=runner), \
                mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence):
            status, result = self.request({'action': 'pr-checks', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40})
            self.assertEqual(status, 202)
            final = self.wait_for_job(result['jobId'])
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['evidence']['state'], 'green')

    def test_implementation_evidence_derives_identity_from_real_git_run(self):
        from tools.council_host_jobs import implementation_evidence
        from tools.council_runs import exact_run_id, write_record
        def git(*args, cwd=self.root):
            return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
        git('init', '-b', 'main')
        git('config', 'user.email', 'council@example.invalid')
        git('config', 'user.name', 'Council Test')
        git('commit', '--allow-empty', '-m', 'Initial')
        worktree = self.root / '.cao/worktrees/42-add-feature-implementer'
        git('worktree', 'add', '-b', 'council/42-add-feature-implement', str(worktree))
        run_id = exact_run_id('council-implementer', 'incarnation-1')
        write_record(self.root, {
            'schema': 1, 'runId': run_id, 'repository': str(self.root.resolve()),
            'issue': 'owner/repo#42', 'change': 'add-feature', 'terminalId': 'abc12345',
            'sessionName': 'council-implementer', 'incarnation': 'incarnation-1', 'role': 'implementer',
            'provider': 'kimi_cli', 'model': 'kimi-code/k3.1-pro', 'worktree': str(worktree),
            'firstSeenAt': '2026-12-09T12:00:00Z', 'lastSeenAt': '2026-12-09T12:05:00Z',
        })
        evidence = implementation_evidence(self.root, run_id)
        self.assertEqual(evidence['branch'], 'council/42-add-feature-implement')
        self.assertEqual(evidence['base'], 'main')
        self.assertEqual(evidence['headSha'], git('rev-parse', 'HEAD', cwd=worktree))

    def test_checks_refuse_merged_pr_and_unavailable_required_contexts(self):
        evidence = {'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'headSha': 'a' * 40}
        current = {
            'number': 83, 'headRefName': 'feature', 'baseRefName': 'main', 'headRefOid': 'a' * 40,
            'statusCheckRollup': [{'conclusion': 'SUCCESS', 'status': 'COMPLETED'}],
            'state': 'MERGED', 'mergeCommit': {'oid': 'b' * 40}, 'url': 'https://github.com/owner/repo/pull/83',
        }
        with mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence), \
                mock.patch('tools.council_host_jobs.json_gh', side_effect=[current, current]):
            status, result = self.request({'action': 'pr-checks', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40})
            self.assertEqual(status, 202)
            self.assertEqual(self.wait_for_job(result['jobId'])['status'], 'failed')
        current['state'] = 'OPEN'
        with mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence), \
                mock.patch('tools.council_host_jobs.json_gh', side_effect=[current, current, None]):
            status, result = self.request({'action': 'pr-checks', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40, 'idempotencyKey': 'pr-checks-unavailable-0001'})
            self.assertEqual(status, 202)
            final = self.wait_for_job(result['jobId'])
            self.assertEqual(final['status'], 'uncertain', final)

    def test_unexpected_adapter_exception_becomes_uncertain_not_stuck_running(self):
        evidence = {'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'headSha': 'a' * 40}
        with mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence), \
                mock.patch('tools.council_host_jobs.json_gh', side_effect=KeyError('baseRefName')):
            status, result = self.request({'action': 'pr-merge', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40})
            self.assertEqual(status, 202)
            final = self.wait_for_job(result['jobId'])
        self.assertEqual(final['status'], 'uncertain')
        self.assertNotIn('baseRefName', final['error'])

    def test_create_and_merge_adopt_exact_remote_success(self):
        evidence = {'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'headSha': 'a' * 40}
        current = {
            'number': 83, 'headRefName': 'feature', 'baseRefName': 'main', 'headRefOid': 'a' * 40,
            'state': 'OPEN', 'url': 'https://github.com/owner/repo/pull/83', 'mergeCommit': None,
        }
        with mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence), \
                mock.patch('tools.council_host_jobs.run_gh', return_value=subprocess.CompletedProcess([], 0, stdout=json.dumps([current]), stderr='')):
            status, result = self.request({'action': 'pr-create', 'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'title': 'Feature', 'body': 'Evidence'})
            self.assertEqual(status, 202)
            created = self.wait_for_job(result['jobId'])
        self.assertEqual(created['status'], 'completed', created)
        self.assertEqual(created['evidence']['number'], '83')
        merged = dict(current, state='MERGED', mergeCommit={'oid': 'b' * 40})
        merge_calls = []
        def merged_runner(arguments, **kwargs):
            merge_calls.append(arguments)
            return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(merged), stderr='')
        with mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence), \
                mock.patch('tools.council_host_jobs.run_gh', side_effect=merged_runner):
            status, result = self.request({'action': 'pr-merge', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40})
            self.assertEqual(status, 202)
            final = self.wait_for_job(result['jobId'])
        self.assertEqual(final['status'], 'completed', final)
        self.assertFalse(any(call[:3] == ['gh', 'pr', 'merge'] for call in merge_calls))
        self.assertEqual(final['evidence']['state'], 'MERGED')
        self.assertEqual(final['evidence']['mergeCommit'], 'b' * 40)

    def test_merge_refuses_failed_or_wrong_evidence(self):
        evidence = {'runId': 'c' * 64, 'branch': 'feature', 'base': 'main', 'headSha': 'a' * 40}
        with mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence), \
                mock.patch('tools.council_host_jobs.run_gh', return_value=subprocess.CompletedProcess([], 0, stdout=json.dumps({
            'number': 83, 'headRefName': 'feature', 'baseRefName': 'main',
            'statusCheckRollup': [{'conclusion': 'FAILURE', 'status': 'COMPLETED'}],
        }))):
            status, result = self.request({'action': 'pr-merge', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40})
        self.assertEqual(status, 202)
        self.assertEqual(self.wait_for_job(result['jobId'])['status'], 'failed')
        with mock.patch('tools.council_host_jobs.implementation_evidence', return_value=evidence), \
                mock.patch('tools.council_host_jobs.run_gh', return_value=subprocess.CompletedProcess([], 0, stdout=json.dumps({
            'number': 83, 'headRefName': 'other', 'baseRefName': 'main', 'statusCheckRollup': [],
        }))):
            status, result = self.request({'action': 'pr-merge', 'runId': 'c' * 64, 'number': 83, 'head': 'feature', 'base': 'main', 'headSha': 'a' * 40})
        self.assertEqual(status, 202)
        self.assertEqual(self.wait_for_job(result['jobId'])['status'], 'failed')

    def test_app_ready_gh_uses_only_per_process_operation_credential(self):
        self.root.joinpath('.ai/council/project.json').write_text(json.dumps({'delivery': {
            'repository': 'owner/repo', 'authStatus': 'app-ready',
            'app': {'appId': '12345', 'installationId': 777},
        }}))
        completed = subprocess.CompletedProcess(['gh'], 0, stdout='{}', stderr='')
        with mock.patch('tools.council_host_jobs.council_github_app.issue_credential', return_value={'value': 'ghs_host_job'}) as issue, \
                mock.patch('tools.council_host_jobs.subprocess.run', return_value=completed) as run:
            result = council_host_jobs.run_gh(['gh', 'pr', 'view', '83'], root=self.root, operation='pr-read')
        self.assertEqual(result.stdout, '{}')
        issue.assert_called_once_with('owner/repo', 'pr-read', expected_app='12345', expected_installation=777)
        environment = run.call_args.kwargs['env']
        self.assertEqual(environment['GH_TOKEN'], 'ghs_host_job')
        self.assertEqual(environment['GH_PROMPT_DISABLED'], '1')
        self.assertEqual(environment['GIT_TERMINAL_PROMPT'], '0')
        self.assertEqual(environment['GIT_TRACE'], '0')
        self.assertNotIn('GH_DEBUG', environment)
        self.assertNotIn('ghs_host_job', str(run.call_args.args[0]))
        self.assertNotIn('ghs_host_job', result.stdout + result.stderr)

    def test_pending_app_and_invalid_ruleset_metadata_fail_closed(self):
        self.root.joinpath('.ai/council/project.json').write_text(json.dumps({'delivery': {
            'repository': 'owner/repo', 'authStatus': 'pending-app',
        }}))
        with mock.patch('tools.council_host_jobs.council_github_app.issue_credential') as issue:
            with self.assertRaises(HostJobError):
                council_host_jobs.run_gh(['gh', 'pr', 'view', '83'], root=self.root, operation='pr-read')
            issue.assert_not_called()
        self.root.joinpath('.ai/council/project.json').write_text(json.dumps({'delivery': {
            'repository': 'owner/repo', 'authStatus': 'app-ready',
            'app': {'appId': '12345', 'installationId': 777},
        }}))
        with mock.patch('tools.council_host_jobs.json_gh', return_value={}):
            with self.assertRaises(HostJobError):
                council_host_jobs.required_check_contexts(self.root, 'main')

    def test_app_ready_required_checks_use_exact_ruleset(self):
        self.root.joinpath('.ai/council/project.json').write_text(json.dumps({'delivery': {
            'repository': 'owner/repo', 'authStatus': 'app-ready',
            'app': {'appId': '12345', 'installationId': 777},
        }}))
        calls = []
        def response(arguments, **kwargs):
            calls.append(arguments)
            if 'repos/owner/repo/rulesets' in arguments:
                return [{'id': 10, 'name': 'Protect main', 'enforcement': 'active'}]
            if arguments[-1] == 'repos/owner/repo/rulesets/10':
                return {
                    'enforcement': 'active',
                    'conditions': {'ref_name': {'include': ['refs/heads/main'], 'exclude': []}},
                    'rules': [{'type': 'required_status_checks', 'parameters': {
                        'required_status_checks': [{'context': 'quality-gate', 'integration_id': 42}],
                    }}],
                }
            raise AssertionError(arguments)
        with mock.patch('tools.council_host_jobs.json_gh', side_effect=response):
            contexts = council_host_jobs.required_check_contexts(self.root, 'main')
        self.assertEqual(contexts, [{'context': 'quality-gate', 'integrationId': 42}])
        self.assertFalse(any('branches/main/protection' in call[-1] for call in calls))
        self.assertTrue(all(call[1] == 'api' for call in calls))


    def test_ruleset_checks_paginate_and_apply_exclusions(self):
        self.root.joinpath('.ai/council/project.json').write_text(json.dumps({'delivery': {
            'repository': 'owner/repo', 'authStatus': 'app-ready', 'baseBranch': 'main',
            'app': {'appId': '12345', 'installationId': 777},
        }}))
        pages = []
        def response(arguments, **kwargs):
            if 'repos/owner/repo/rulesets' in arguments:
                page = int(arguments[-1].split('=')[1])
                pages.append(page)
                if page == 1:
                    return [{'id': index + 1} for index in range(100)]
                return []
            identifier = int(arguments[-1].rsplit('/', 1)[1])
            if identifier < 100:
                return {'enforcement': 'inactive', 'conditions': {'ref_name': {'include': ['~ALL'], 'exclude': []}}, 'rules': []}
            return {
                'enforcement': 'active',
                'conditions': {'ref_name': {'include': ['~DEFAULT_BRANCH'], 'exclude': ['refs/heads/other']}},
                'rules': [{'type': 'required_status_checks', 'parameters': {
                    'required_status_checks': [{'context': 'quality-gate', 'integration_id': 42}],
                }}],
            }
        with mock.patch('tools.council_host_jobs.json_gh', side_effect=response):
            result = council_host_jobs.required_check_contexts(self.root, 'main')
        self.assertEqual(result, [{'context': 'quality-gate', 'integrationId': 42}])
        self.assertEqual(pages, [1, 2])

    def test_required_check_integration_identity_cannot_be_substituted(self):
        current = {
            'number': 83, 'headRefName': 'feature', 'baseRefName': 'main', 'headRefOid': 'a' * 40,
            'statusCheckRollup': [{'name': 'quality-gate', 'conclusion': 'SUCCESS', 'app': {'id': 999}}],
            'state': 'OPEN', 'url': 'https://github.com/owner/repo/pull/83',
        }
        with mock.patch('tools.council_host_jobs.pr_view', return_value=current), \
                mock.patch('tools.council_host_jobs.required_check_contexts', return_value=[{'context': 'quality-gate', 'integrationId': 42}]):
            with self.assertRaises(HostJobError):
                council_host_jobs.check_green(self.root, 83, 'a' * 40)
            current['statusCheckRollup'][0]['app']['id'] = 42
            self.assertEqual(council_host_jobs.check_green(self.root, 83, 'a' * 40), current)


if __name__ == '__main__':
    unittest.main()
